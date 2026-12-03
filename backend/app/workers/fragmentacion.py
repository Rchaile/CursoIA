"""Fragmentación del texto extraído (docs/06, paso 5).

1. Secciones por títulos detectados: líneas en mayúscula o numeradas ("2.1 Autorizaciones").
2. Las secciones muy cortas (< `MIN_PALABRAS_SECCION`) se unen con la siguiente, para no indexar
   fragmentos que son solo un título.
3. Dentro de cada sección, ventanas de ~`VENTANA_TOKENS` tokens con `SOLAPAMIENTO_TOKENS` de
   solapamiento. Aproximación: 1 token = 1 palabra (no hay tokenizer de bge-m3 en el backend; en
   español bge-m3 usa ~1,3 tokens por palabra, muy por debajo de su límite de 8192).

Cada fragmento guarda `pagina` (página de su primera palabra) y `titulo_seccion`. Función pura y
determinística: el mismo texto produce siempre los mismos fragmentos (base de la idempotencia).
"""

import re
from dataclasses import dataclass

from app.workers.extraccion import Pagina

VENTANA_TOKENS = 350
SOLAPAMIENTO_TOKENS = 50
MIN_PALABRAS_SECCION = 30
LARGO_MAX_TITULO = 120
MAX_PALABRAS_TITULO = 14
# Al menos una palabra de 3+ letras: "PR-210 SI" o "F-80" no son títulos.
_PALABRA = re.compile(r"[^\W\d_]{3,}")
_NUMERADO = re.compile(r"^(\d{1,3}(\.\d{1,3})*[.)]?|[IVXLC]{1,6}[.)])\s+\S")


@dataclass(frozen=True)
class FragmentoTexto:
    orden: int
    pagina: int | None
    titulo_seccion: str | None
    texto: str


@dataclass(frozen=True)
class _Palabra:
    texto: str
    pagina: int | None
    fin_de_linea: bool


@dataclass
class _Seccion:
    titulo: str | None
    palabras: list[_Palabra]


def es_titulo(linea: str) -> bool:
    linea = linea.strip()
    if not 3 <= len(linea) <= LARGO_MAX_TITULO or len(linea.split()) > MAX_PALABRAS_TITULO:
        return False
    letras = [c for c in linea if c.isalpha()]
    if all(c.isupper() for c in letras) and _PALABRA.search(linea):
        return True
    return bool(_NUMERADO.match(linea)) and not linea.endswith((".", ",", ";", ":")) and len(letras) >= 3


def _palabras_de_linea(linea: str, pagina: int | None) -> list[_Palabra]:
    partes = linea.split()
    return [_Palabra(p, pagina, i == len(partes) - 1) for i, p in enumerate(partes)]


def _secciones(paginas: list[Pagina]) -> list[_Seccion]:
    secciones: list[_Seccion] = [_Seccion(None, [])]
    for pagina in paginas:
        for linea in pagina.texto.split("\n"):
            if not linea.strip():
                continue
            if es_titulo(linea):
                secciones.append(_Seccion(linea.strip(), []))
            secciones[-1].palabras.extend(_palabras_de_linea(linea, pagina.numero))
    return [s for s in secciones if s.palabras]


def _unir_cortas(secciones: list[_Seccion], minimo: int) -> list[_Seccion]:
    unidas: list[_Seccion] = []
    pendiente: _Seccion | None = None
    for s in secciones:
        if pendiente is not None:
            s = _Seccion(pendiente.titulo or s.titulo, pendiente.palabras + s.palabras)
            pendiente = None
        if len(s.palabras) < minimo:
            pendiente = s
        else:
            unidas.append(s)
    if pendiente is not None:
        if unidas:
            ultima = unidas[-1]
            unidas[-1] = _Seccion(ultima.titulo, ultima.palabras + pendiente.palabras)
        else:
            unidas.append(pendiente)
    return unidas


def _unir_palabras(palabras: list[_Palabra]) -> str:
    partes: list[str] = []
    for i, p in enumerate(palabras):
        partes.append(p.texto)
        if i < len(palabras) - 1:
            partes.append("\n" if p.fin_de_linea else " ")
    return "".join(partes)


def ventanas(n: int, ventana: int, solapamiento: int) -> list[tuple[int, int]]:
    """Rangos `[inicio, fin)` de ventanas deslizantes sobre `n` palabras."""
    if ventana <= 0 or not 0 <= solapamiento < ventana:
        raise ValueError("Parámetros de ventana inválidos.")
    rangos: list[tuple[int, int]] = []
    inicio = 0
    while inicio < n:
        fin = min(inicio + ventana, n)
        rangos.append((inicio, fin))
        if fin == n:
            break
        inicio = fin - solapamiento
    return rangos


def fragmentar(
    paginas: list[Pagina],
    *,
    ventana: int = VENTANA_TOKENS,
    solapamiento: int = SOLAPAMIENTO_TOKENS,
    min_palabras_seccion: int = MIN_PALABRAS_SECCION,
) -> list[FragmentoTexto]:
    fragmentos: list[FragmentoTexto] = []
    for seccion in _unir_cortas(_secciones(paginas), min_palabras_seccion):
        for inicio, fin in ventanas(len(seccion.palabras), ventana, solapamiento):
            trozo = seccion.palabras[inicio:fin]
            fragmentos.append(
                FragmentoTexto(
                    orden=len(fragmentos),
                    pagina=trozo[0].pagina,
                    titulo_seccion=seccion.titulo,
                    texto=_unir_palabras(trozo),
                )
            )
    return fragmentos
