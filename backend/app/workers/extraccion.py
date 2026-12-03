"""Extracción de texto por formato y validación EX-09 (docs/06, pasos 3 y 4).

- PDF: `pypdf`, página por página. Las páginas con menos de `MIN_CARACTERES_PAGINA` caracteres se
  registran en `paginas_sin_texto`: docs/06 pide render + Tesseract para ellas, pero el OCR todavía no
  está implementado (decisión pendiente, ver reporte de T-13), así que esas páginas quedan sin texto.
- JPG/PNG: sin OCR no hay texto → `requiere_ocr=True` y la versión va a `PARA_REVISION` (EX-09).
- CSV: cada fila como "col: valor; …", escapando celdas que empiezan con `= + - @` (docs/06, CP-13)
  y también tab / retorno de carro (OWASP CSV injection).
- En el worker el PDF se extrae con `extraer_con_tope`: proceso aparte con tiempo máximo y tope de
  páginas, fuera del event loop.
- TXT: directo. CSV/TXT se decodifican como UTF-8 o, si no, cp1252 (igual que la carga, T-12).

Nunca se loguea texto extraído ni nombres de archivo.
"""

import asyncio
import csv
import io
import multiprocessing
import re
from dataclasses import dataclass, field
from multiprocessing.connection import Connection
from pathlib import Path

MIN_CARACTERES_PAGINA = 30
MIN_CARACTERES_TOTAL = 200
MAX_PROPORCION_NO_ALFABETICA = 0.40
_PREFIJOS_FORMULA = ("=", "+", "-", "@", "\t", "\r")
MAX_PAGINAS_PDF = 500
TIMEOUT_EXTRACCION_PDF_S = 60.0
_DELIMITADORES = (",", ";", "\t")  # en empate gana la coma
_CONTROLES = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\x7f]")
_ESPACIOS = re.compile(r"[ \t\f\v ]+")


class ArchivoNoDisponible(Exception):
    """El archivo de la versión no existe o no se puede leer del disco."""


class ExtraccionFallida(Exception):
    """El archivo existe pero no se puede interpretar (dañado, cifrado, codificación inválida)."""


class ExtraccionExcedida(ExtraccionFallida):
    """La extracción del PDF superó el tiempo máximo (PDF patológico): se trata como ilegible."""


class DemasiadasPaginas(ExtraccionFallida):
    """El PDF supera `MAX_PAGINAS_PDF`."""


@dataclass(frozen=True)
class Pagina:
    numero: int | None  # 1..n en PDF; None en formatos sin páginas
    texto: str


@dataclass(frozen=True)
class TextoExtraido:
    paginas: list[Pagina]
    paginas_sin_texto: list[int] = field(default_factory=list)
    requiere_ocr: bool = False

    @property
    def texto_total(self) -> str:
        return "\n".join(p.texto for p in self.paginas)

    def metadatos(self) -> dict[str, object] | None:
        """Para `documento_versiones.metadatos_ocr`: solo si hubo páginas o imágenes que pedían OCR."""
        if not self.requiere_ocr and not self.paginas_sin_texto:
            return None
        return {"ocr_aplicado": False, "paginas_sin_texto": list(self.paginas_sin_texto)}


def limpiar(texto: str) -> str:
    """Normaliza saltos de línea, quita caracteres de control y colapsa espacios dentro de cada línea."""
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    texto = _CONTROLES.sub("", texto)
    return "\n".join(_ESPACIOS.sub(" ", linea).strip() for linea in texto.split("\n")).strip()


def _decodificar(datos: bytes) -> str:
    for codificacion in ("utf-8-sig", "cp1252"):
        try:
            return datos.decode(codificacion)
        except UnicodeDecodeError:
            continue
    raise ExtraccionFallida("Codificación de texto no soportada.")


def escapar_celda(valor: str) -> str:
    """Neutraliza fórmulas de planilla (CSV injection): antepone `'` si la celda (ignorando espacios
    iniciales) empieza con `= + - @`, tab o retorno de carro. Después se recortan los blancos."""
    if valor.lstrip(" ").startswith(_PREFIJOS_FORMULA):
        return "'" + valor.strip()
    return valor.strip()


def _extraer_pdf(datos: bytes, max_paginas: int | None = None) -> TextoExtraido:
    from pypdf import PdfReader  # import local: solo el worker lo necesita

    tope = MAX_PAGINAS_PDF if max_paginas is None else max_paginas
    try:
        lector = PdfReader(io.BytesIO(datos))
        # Cifrado: sin `cryptography`, un PDF con AES tampoco se puede abrir → "cifrado" (PARA_REVISION).
        if lector.is_encrypted and not lector.decrypt(""):
            raise ExtraccionFallida("PDF cifrado.")
        if len(lector.pages) > tope:
            raise DemasiadasPaginas("PDF con demasiadas páginas.")
        paginas: list[Pagina] = []
        sin_texto: list[int] = []
        for numero, pagina in enumerate(lector.pages, start=1):
            texto = limpiar(pagina.extract_text() or "")
            if len(texto) < MIN_CARACTERES_PAGINA:
                sin_texto.append(numero)
            paginas.append(Pagina(numero, texto))
    except ExtraccionFallida:
        raise
    except Exception as exc:  # noqa: BLE001 — pypdf lanza tipos variados ante PDFs dañados
        raise ExtraccionFallida("PDF ilegible.") from exc
    return TextoExtraido(paginas=paginas, paginas_sin_texto=sin_texto)


def _extraer_csv(datos: bytes) -> TextoExtraido:
    texto = _decodificar(datos)
    # Delimitador: el más frecuente en el encabezado (csv.Sniffer falla con filas de largo distinto).
    encabezado_crudo = texto.split("\n", 1)[0]
    delimitador = max(_DELIMITADORES, key=encabezado_crudo.count)
    try:
        filas = [
            f for f in csv.reader(io.StringIO(texto), delimiter=delimitador) if any(c.strip() for c in f)
        ]
    except csv.Error as exc:
        raise ExtraccionFallida("CSV mal formado.") from exc
    if not filas:
        return TextoExtraido(paginas=[])
    encabezado = [escapar_celda(c) or f"columna_{i}" for i, c in enumerate(filas[0], start=1)]
    lineas = []
    for fila in filas[1:]:
        columnas = encabezado + [f"columna_{i}" for i in range(len(encabezado) + 1, len(fila) + 1)]
        lineas.append("; ".join(f"{columnas[i]}: {escapar_celda(v)}" for i, v in enumerate(fila)))
    return TextoExtraido(paginas=[Pagina(None, limpiar("\n".join(lineas)))])


def _hijo_extraer_pdf(datos: bytes, max_paginas: int, conexion: Connection) -> None:
    """Proceso hijo: extrae el PDF y manda el resultado (o el tipo de falla) por la conexión."""
    try:
        conexion.send(("ok", _extraer_pdf(datos, max_paginas)))
    except DemasiadasPaginas:
        conexion.send(("paginas", None))
    except ExtraccionFallida:
        conexion.send(("fallida", None))
    finally:
        conexion.close()


def _extraer_pdf_aislado(datos: bytes, timeout_s: float, max_paginas: int) -> TextoExtraido:
    """Corre `_extraer_pdf` en un proceso aparte (spawn) y lo mata si supera `timeout_s`.

    Un hilo no se puede cancelar: un PDF patológico dejaría a pypdf girando para siempre. Con un proceso
    se termina limpio. Bloqueante: llamarlo desde un hilo (`asyncio.to_thread`).
    """
    contexto = multiprocessing.get_context("spawn")
    receptor, emisor = contexto.Pipe(duplex=False)
    proceso = contexto.Process(target=_hijo_extraer_pdf, args=(datos, max_paginas, emisor), daemon=True)
    proceso.start()
    emisor.close()
    try:
        if not receptor.poll(timeout_s):
            raise ExtraccionExcedida("La extracción del PDF superó el tiempo máximo.")
        try:
            resultado, valor = receptor.recv()
        except EOFError as exc:  # el hijo murió sin responder (memoria, señal)
            raise ExtraccionFallida("PDF ilegible.") from exc
    finally:
        receptor.close()
        if proceso.is_alive():
            proceso.terminate()
        proceso.join(5)
    if resultado == "ok":
        return valor
    if resultado == "paginas":
        raise DemasiadasPaginas("PDF con demasiadas páginas.")
    raise ExtraccionFallida("PDF ilegible.")


async def extraer_con_tope(
    ruta: Path,
    formato: str,
    *,
    timeout_s: float = TIMEOUT_EXTRACCION_PDF_S,
    max_paginas: int = MAX_PAGINAS_PDF,
) -> TextoExtraido:
    """Como `extraer`, pero sin bloquear el event loop: el PDF se procesa en un proceso aparte con
    tiempo máximo y tope de páginas; CSV/TXT/imágenes (lineales y livianos) en un hilo."""
    if formato != "pdf":
        return await asyncio.to_thread(extraer, ruta, formato)
    try:
        datos = await asyncio.to_thread(ruta.read_bytes)
    except OSError as exc:
        raise ArchivoNoDisponible("No se pudo leer el archivo de la versión.") from exc
    return await asyncio.to_thread(_extraer_pdf_aislado, datos, timeout_s, max_paginas)


def extraer(ruta: Path, formato: str) -> TextoExtraido:
    """Extrae el texto del archivo según `formato` (docs/04: pdf, jpg, png, csv, txt)."""
    try:
        datos = ruta.read_bytes()
    except OSError as exc:
        raise ArchivoNoDisponible("No se pudo leer el archivo de la versión.") from exc
    if formato == "pdf":
        return _extraer_pdf(datos)
    if formato in ("jpg", "png"):
        return TextoExtraido(paginas=[], requiere_ocr=True)
    if formato == "csv":
        return _extraer_csv(datos)
    if formato == "txt":
        return TextoExtraido(paginas=[Pagina(None, limpiar(_decodificar(datos)))])
    raise ExtraccionFallida("Formato no soportado.")


def proporcion_no_alfabetica(texto: str) -> float:
    """Proporción de caracteres no alfabéticos sobre los no blancos (mismo criterio que el generador
    de datos sintéticos)."""
    chars = [c for c in texto if not c.isspace()]
    return sum(1 for c in chars if not c.isalpha()) / max(len(chars), 1)


MOTIVOS_EX09: dict[str, str] = {
    "REQUIERE_OCR": (
        "La imagen solo es legible con OCR, que todavía no está disponible. "
        "Revisar el documento o cargarlo en un formato con texto."
    ),
    "TEXTO_INSUFICIENTE": (
        f"El documento tiene menos de {MIN_CARACTERES_TOTAL} caracteres de texto extraíble "
        "(puede ser un escaneo o estar vacío)."
    ),
    "TEXTO_ILEGIBLE": "El texto extraído parece ilegible: más del 40 % de los caracteres no son letras.",
}


def codigo_ex09(extraido: TextoExtraido) -> str | None:
    """Código de motivo EX-09 (docs/06 paso 4, clave de `MOTIVOS_EX09`), o `None` si es indexable."""
    if extraido.requiere_ocr:
        return "REQUIERE_OCR"
    texto = extraido.texto_total
    if len(texto) < MIN_CARACTERES_TOTAL:
        return "TEXTO_INSUFICIENTE"
    if proporcion_no_alfabetica(texto) > MAX_PROPORCION_NO_ALFABETICA:
        return "TEXTO_ILEGIBLE"
    return None


def motivo_ex09(extraido: TextoExtraido) -> str | None:
    """Motivo (texto para la pantalla) de `PARA_REVISION` según EX-09, o `None` si es indexable."""
    codigo = codigo_ex09(extraido)
    return None if codigo is None else MOTIVOS_EX09[codigo]
