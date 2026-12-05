"""Anonimizador de doble pasada (docs/07, docs/05 contrato interno; T-15, CP-11, HU-16).

`anonimizar(texto, modo)` reemplaza datos personales por marcadores (`<DNI>`, `<CUIL>`...) con reglas
propias (regex + disparadores de contexto), sin LLM ni NER. Es determinístico e idempotente.

Orden obligatorio (docs/07): EMAIL -> CUIL -> AFILIADO -> MATRICULA -> TELEFONO -> DNI -> NOMBRE ->
DOMICILIO -> DATO_SALUD. Los patrones más específicos van primero para que un CUIL no termine como
`<DNI>` más un resto.

Falla cerrada: `completo=False` (EX-08 en salida; en la ingesta de documentos solo bloquea
`TEXTO_EXCEDIDO`, ADR-018: el llamador decide) cuando, después de
reemplazar, quedan patrones sospechosos: números de 7+ dígitos (fuera de fechas, montos y códigos
`[A-Z]-\\d{3}`), algo con forma de email, un disparador ("DNI", "afiliado", "tel."...) seguido de un
número sin marcar, un CUIL con dígito verificador inválido, el texto excede el máximo o, en salida,
reaparece literal una entidad del texto original. Se informa en los dos modos (nota de docs/07).

Privacidad: el resultado lleva solo tipos y cantidades, nunca los valores. Los valores detectados
viven solo en variables locales durante la llamada (no hay mapeo reversible: docs/07 no lo pide y
los marcadores no llevan índice). Los logs llevan solo códigos de motivo.

Rendimiento: todas las regex son lineales (cuantificadores acotados, sin cuantificadores anidados
ambiguos, arranque anclado con lookbehind). Se prueban con entradas adversariales de
`MAX_CARACTERES` en `tests/test_anonimizacion.py`.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

log = logging.getLogger("aima.anonimizacion")

Modo = Literal["entrada", "salida"]
MODOS: frozenset[str] = frozenset({"entrada", "salida"})

# Tope de longitud: por encima no se procesa y se devuelve texto vacío con completo=False.
MAX_CARACTERES = 100_000

# Tipos de entidad en el orden obligatorio de docs/07.
TIPOS: tuple[str, ...] = (
    "EMAIL",
    "CUIL",
    "AFILIADO",
    "MATRICULA",
    "TELEFONO",
    "DNI",
    "NOMBRE",
    "DOMICILIO",
    "DATO_SALUD",
)

# Motivos de completo=False (códigos estables, aptos para logs y auditoría).
MOTIVO_TEXTO_EXCEDIDO = "TEXTO_EXCEDIDO"
MOTIVO_NUMERO_RESIDUAL = "NUMERO_RESIDUAL"
MOTIVO_EMAIL_RESIDUAL = "EMAIL_RESIDUAL"
MOTIVO_CONTEXTO_SIN_MARCAR = "CONTEXTO_SIN_MARCAR"
MOTIVO_CUIL_DV_INVALIDO = "CUIL_DV_INVALIDO"
MOTIVO_REAPARECE_ORIGINAL = "REAPARECE_ORIGINAL"

# Lista sintética y configurable de términos clínicos (docs/07): se reemplazan tras un disparador
# ("diagnóstico", "patología", "dx", "padece"...). Con "diagnóstico:" se reemplaza la cláusula entera.
TERMINOS_SALUD: tuple[str, ...] = (
    "insuficiencia cardíaca",
    "insuficiencia renal",
    "insuficiencia respiratoria",
    "diabetes",
    "hipertensión",
    "cáncer",
    "tumor",
    "leucemia",
    "VIH",
    "HIV",
    "sida",
    "hepatitis",
    "tuberculosis",
    "EPOC",
    "asma",
    "depresión",
    "esquizofrenia",
    "trastorno bipolar",
    "epilepsia",
    "demencia",
    "alzheimer",
    "parkinson",
    "esclerosis múltiple",
    "ACV",
    "infarto",
    "artritis",
    "obesidad",
    "embarazo",
    "adicción",
)


def marcador(tipo: str) -> str:
    return f"<{tipo}>"


@dataclass(frozen=True)
class ResultadoAnonimizacion:
    """Contrato de docs/05: `ResultadoAnon(texto, entidades: list[str], completo: bool)`.

    - `entidades`: tipos detectados, sin repetir, en el orden de docs/07 (p. ej. `["CUIL", "DNI"]`).
    - `cantidades`: tipo -> cantidad de reemplazos. Nunca valores.
    - `motivos`: códigos de por qué `completo` es False (vacío si es True).
    """

    texto: str
    entidades: list[str]
    completo: bool
    cantidades: dict[str, int] = field(default_factory=dict)
    motivos: tuple[str, ...] = ()


ResultadoAnon = ResultadoAnonimizacion  # nombre usado en docs/05


# ---------------------------------------------------------------------------------- normalización
# Espacios Unicode -> espacio; guiones Unicode -> "-"; invisibles -> se eliminan. Así un NBSP o un
# guion largo no evaden las reglas. La normalización es idempotente.
_TRADUCCION = str.maketrans(
    {
        **{c: " " for c in "             "},
        **{c: " " for c in "  　"},
        **{c: "-" for c in "‐‑‒–—―−﹘﹣－"},
        **{c: None for c in "­᠎​‌‍⁠﻿"},
        "＠": "@",  # @ de ancho completo
        "．": ".",
        "․": ".",
        "／": "/",
    }
)


def normalizar(texto: str) -> str:
    return texto.translate(_TRADUCCION)


# ---------------------------------------------------------------------------------- reglas
_MAY = "A-ZÁÉÍÓÚÜÑÀÈÌÒÙÇ"
_MIN = "a-záéíóúüñàèìòùç"
_NRO = r"(?:(?i:n(?:ro|[°º])\.?|n[uú]mero|num\.)[ \t]*)?"  # "N°", "nro.", "número"

_EMAIL = re.compile(r"(?<![\w.%+-])[\w.%+-]{1,64}@(?:[\w-]{1,63}\.){1,8}[^\W\d_]{2,24}(?![\w-])")

_CUIL = re.compile(r"(?<!\d)(?:20|23|24|27|30|33|34)[ ./-]?\d{2}\.?\d{3}\.?\d{3}[ ./-]?\d(?!\d)")

_AFILIADO_FORMATO = re.compile(r"(?<![\d/])\d{6,10}/\d{2}(?![\d/])")
_AFILIADO_CONTEXTO = re.compile(
    rf"(?<!\w)(?i:afiliad[oa]|credencial)[ \t]*{_NRO}[:#]?[ \t]*(\d[\d./ -]{{3,16}}\d)(?!\d)"
)

_MATRICULA = re.compile(
    r"(?<!\w)(?:"
    r"(?i:matr[ií]cula(?:[ \t]+(?:profesional|provincial|nacional))?(?:[ \t]+M\.?[ \t]?[PN]\.?)?)"
    r"|(?i:M\.?[ \t]?[PN]\.?)|(?i:mat\.)"
    rf")[ \t]*{_NRO}:?[ \t]*\d{{3,6}}(?!\d)"
)

_TELEFONO_CONTEXTO = re.compile(
    rf"(?<!\w)(?i:tel[eé]fono|tel|cel(?:ular)?|whats?app|wsp|m[oó]vil)\.?[ \t]*{_NRO}[:.]?[ \t]*"
    r"(\+?\(?\d[\d \t().-]{4,18}\d)(?!\d)"
)
_TELEFONO_FORMATO = re.compile(
    r"(?<![\w+-])(?:\+?54[ \t-]?(?:9[ \t-]?)?)?\(?0?\d{2,4}\)?[ \t-]?(?:15[ \t-]?)?\d{3,4}[ \t-]?\d{4}"
    r"(?![\w]|-[^\W\d_])"
)

_DNI_CONTEXTO = re.compile(
    r"(?<!\w)(?:DNI|(?i:d\.n\.i\.?|dni|documento(?:[ \t]+nacional)?(?:[ \t]+de[ \t]+identidad)?|doc\.))"
    rf"[ \t]*{_NRO}[:#]?[ \t]*(\d{{1,2}}[ .-]?\d{{3}}[ .-]?\d{{3}})(?!\d)"
)
# Sin contexto: 7-8 dígitos aislados o con puntos/espacios. Se excluyen montos ($, ",dd") y códigos.
_DNI_PUNTOS = re.compile(r"(?<![\w.,$/-])(?<!\$ )\d{1,2}([. ])\d{3}\1\d{3}(?![\w/]|[.,]\d)")
_DNI_AISLADO = re.compile(r"(?<![\w.,$/-])(?<!\$ )\d{7,8}(?![\w/]|[.,]\d)")

_PALABRA = rf"(?:[{_MAY}]['’][{_MAY}][{_MIN}]+|[{_MAY}][{_MIN}]+(?:['’-][{_MAY}{_MIN}][{_MIN}]+)?)"
_PALABRA_MAYUS = rf"(?:[{_MAY}]['’][{_MAY}]{{2,}}|[{_MAY}]{{3,}})"
_NO_NOMBRE = (
    r"(?!(?:El|La|Los|Las|Lo|Un|Una|Unos|Unas|De|Del|Al|En|Con|Por|Para|Que|Se|Si|No|Es|Su|Sus|Este|"
    r"Esta|Ese|Esa|DNI|CUIL|CUIT|SIA|FAR|NOMBRE|DOMICILIO)\b)"
)
_NOMBRE_PAL = rf"{_NO_NOMBRE}(?:{_PALABRA}|{_PALABRA_MAYUS})"
_NOMBRE = re.compile(
    r"(?<!\w)(?P<disparador>(?i:afiliad[oa]s?|beneficiari[oa]s?|pacientes?|titular|se[ñn]or(?:it)?a?|"
    r"srt?a\.?|sr\.?|dra?\.?|lic\.?))"
    r"(?P<separador>[ \t]*[:,][ \t]*|[ \t]+|(?<=\.))"
    rf"(?P<nombre>{_NOMBRE_PAL}(?:(?:[ \t]+|,[ \t]*)(?:(?:de|del|la|las|los|y)[ \t]+){{0,2}}{_NOMBRE_PAL}){{0,4}})"
)

_DOMICILIO = re.compile(
    r"(?<!\w)(?i:calle|avenida|av\.|avda\.?|pasaje|pje\.|boulevard|bulevar|bv\.|diagonal|barrio|b[°º])"
    r"[ \t]+(?:[\w'.]+[ \t]+){1,4}?(?i:n[°º]\.?[ \t]*|nro\.?[ \t]*)?\d{1,5}(?!\d)"
)
_DOMICILIO_EN = re.compile(
    r"(?<!\w)(?i:domicilio|domiciliad[oa]|vive|reside|residente)[ \t]+(?i:en)[ \t]+"
    r"((?:[\w'.]+[ \t]+){1,4}?(?i:n[°º]\.?[ \t]*|nro\.?[ \t]*)?\d{1,5})(?!\d)"
)
_DOMICILIO_CLAUSULA = re.compile(r"(?<!\w)(?i:domicilio|direcci[oó]n)[ \t]*:[ \t]*([^.;\n<>()]{1,80})")


def _flexible(termino: str) -> str:
    """Regex de un término tolerando acentos y espacios variables."""
    equivalentes = {"a": "[aá]", "e": "[eé]", "i": "[ií]", "o": "[oó]", "u": "[uúü]"}
    partes = []
    for c in termino.lower():
        base = {"á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u", "ü": "u"}.get(c, c)
        if base in equivalentes:
            partes.append(equivalentes[base])
        elif c.isspace():
            partes.append(r"[ \t]+")
        else:
            partes.append(re.escape(c))
    return "".join(partes)


_DISPARADOR_SALUD = r"(?i:diagn[oó]stico|patolog[ií]a|dx|afecci[oó]n|enfermedad)"
_SALUD_CLAUSULA = re.compile(
    rf"(?<!\w){_DISPARADOR_SALUD}(?:[ \t]+(?i:presuntivo|principal|de[ \t]+base))?[ \t]*[:=][ \t]*"
    r"([^.;\n<>()]{1,80})"
)
_SALUD_TERMINO = re.compile(
    r"(?<!\w)(?i:diagn[oó]stico|patolog[ií]a|dx|padece|sufre|cuadro|afecci[oó]n|enfermedad)"
    r"(?:[ \t]+(?i:de|del|por|con))?[ \t]+"
    rf"(?i:({'|'.join(_flexible(t) for t in sorted(TERMINOS_SALUD, key=len, reverse=True))}))(?!\w)"
)

# Residuales (se buscan después de reemplazar).
# Lo que NO es sospechoso se tapa en una copia de igual longitud antes de buscar números largos.
_NO_SOSPECHOSOS = re.compile(
    "|".join(
        (
            r"(?<!\d)(?:\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}[/.-]\d{1,2}[/.-]\d{1,2})(?!\d)",  # fechas
            r"(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?!\d)",  # horas
            r"\$[ \t]?\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?(?![\d.,])",  # $ 1.234.567,89
            r"(?<![\d.])\d{1,3}(?:\.\d{3})*,\d{2}(?!\d)",  # 1.234.567,89
            r"(?i:\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b)",  # UUID
            r"\bEX-\d{4}-\d{1,10}-[A-Z][A-Z0-9#]*(?:-[A-Z0-9#]+)*",  # expediente GDE
            # Normas y expedientes "N/AAAA": Expte., Res., Resolución, Disposición, Decreto.
            r"(?<!\w)(?i:expte?\.|expediente|res\.|resoluci[oó]n|disp\.|disposici[oó]n|dec\.|decreto)"
            r"[ \t]*(?:(?i:n(?:ro|[°º])\.?)[ \t]*)?\d{1,10}/\d{2,4}(?!\d)",
            r"(?<!\w)(?i:v|ver\.|versi[oó]n)[ \t]?\d{1,4}(?:\.\d{1,10}){1,4}(?![\d.])",  # versiones
        )
    )
)
# Cualquier separador no alfanumérico corto (incluido "\n", "_", ",", "·", "'") entre dígitos.
_NUMERO_LARGO = re.compile(r"\d(?:(?:[^\w<>]|_){0,2}\d){6,}")
_EMAIL_RESIDUAL = re.compile(r"[\w.%+-]{1,64}@[\w-]{1,63}")
# Disparador seguido de cualquier dígito sin marcar (o de O/o/З usada como cero) -> sospecha.
_CONTEXTO_RESIDUAL = re.compile(
    r"(?<!\w)(?i:dni|d\.n\.i\.?|cuil|cuit|documento|afiliad[oa]|tel[eé]fono|tel|celular|cel|matr[ií]cula)"
    r"(?!\w)(?:[^\w<>]|_){0,3}(?:(?i:n(?:ro|[°º])\.?)(?:[^\w<>]|_){0,3})?"
    r"(?:\d|[OoЗз](?=[\dOoЗз]))"
)


def _cuil_valido(digitos: str) -> bool:
    if len(digitos) != 11:
        return False
    pesos = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
    resto = sum(int(d) * p for d, p in zip(digitos[:10], pesos, strict=True)) % 11
    verificador = 0 if resto == 0 else 11 - resto
    return verificador != 10 and verificador == int(digitos[10])


@dataclass
class _Estado:
    """Acumulador local de una llamada (los valores no salen de `anonimizar`)."""

    cantidades: Counter[str] = field(default_factory=Counter)
    valores: list[tuple[str, str]] = field(default_factory=list)
    motivos: set[str] = field(default_factory=set)


Regla = Callable[[str, _Estado], str]


def _reemplazar(patron: re.Pattern[str], tipo: str, grupo: int | str = 0) -> Regla:
    """Regla que reemplaza el grupo indicado de cada coincidencia por el marcador del tipo."""

    def aplicar(texto: str, estado: _Estado) -> str:
        def sub(m: re.Match[str]) -> str:
            ini, fin = m.span(grupo)
            valor = m.group(grupo).rstrip()
            if not valor:
                return m.group(0)
            fin = ini + len(valor)
            estado.cantidades[tipo] += 1
            estado.valores.append((tipo, valor))
            base = m.start(0)
            completo = m.group(0)
            return completo[: ini - base] + marcador(tipo) + completo[fin - base :]

        return patron.sub(sub, texto)

    return aplicar


def _regla_cuil(texto: str, estado: _Estado) -> str:
    def sub(m: re.Match[str]) -> str:
        digitos = "".join(c for c in m.group(0) if c.isdigit())
        if not _cuil_valido(digitos):
            # Falla cerrada: con forma de CUIL pero DV inválido se reemplaza igual (no se deja que DNI
            # se coma los 8 centrales) y se marca para revisión.
            estado.motivos.add(MOTIVO_CUIL_DV_INVALIDO)
        estado.cantidades["CUIL"] += 1
        estado.valores.append(("CUIL", m.group(0)))
        return marcador("CUIL")

    return _CUIL.sub(sub, texto)


def _regla_nombre(texto: str, estado: _Estado) -> str:
    def sub(m: re.Match[str]) -> str:
        nombre = m.group("nombre")
        # Título en mayúsculas ("AFILIADOS TITULARES"): disparador en plural, sin ":" y todo en
        # mayúsculas. "AFILIADO: GOMEZ MARIA" sí es un nombre.
        disparador = m.group("disparador")
        if (
            disparador.isupper()
            and disparador.endswith("S")
            and ":" not in m.group("separador")
            and nombre.isupper()
        ):
            return m.group(0)
        estado.cantidades["NOMBRE"] += 1
        estado.valores.append(("NOMBRE", nombre))
        ini = m.start("nombre") - m.start(0)
        return m.group(0)[:ini] + marcador("NOMBRE")

    return _NOMBRE.sub(sub, texto)


# Orden obligatorio de docs/07.
_REGLAS: tuple[Regla, ...] = (
    _reemplazar(_EMAIL, "EMAIL"),
    _regla_cuil,
    _reemplazar(_AFILIADO_FORMATO, "AFILIADO"),
    _reemplazar(_AFILIADO_CONTEXTO, "AFILIADO", 1),
    _reemplazar(_MATRICULA, "MATRICULA"),
    _reemplazar(_TELEFONO_CONTEXTO, "TELEFONO", 1),
    _reemplazar(_TELEFONO_FORMATO, "TELEFONO"),
    _reemplazar(_DNI_CONTEXTO, "DNI", 1),
    _reemplazar(_DNI_PUNTOS, "DNI"),
    _reemplazar(_DNI_AISLADO, "DNI"),
    _regla_nombre,
    _reemplazar(_DOMICILIO_CLAUSULA, "DOMICILIO", 1),
    _reemplazar(_DOMICILIO, "DOMICILIO"),
    _reemplazar(_DOMICILIO_EN, "DOMICILIO", 1),
    _reemplazar(_SALUD_CLAUSULA, "DATO_SALUD", 1),
    _reemplazar(_SALUD_TERMINO, "DATO_SALUD", 1),
)


def _sombra(texto: str) -> str:
    """Copia de igual longitud con fechas, horas, montos, UUID, expedientes y normas tapados.

    Se tapa con "x" (no con espacios) para que dos números vecinos no se unan a través del hueco.
    """

    def tapar(m: re.Match[str]) -> str:
        return "x" * len(m.group(0))

    return _NO_SOSPECHOSOS.sub(tapar, texto)


def _sospechosos(texto: str) -> list[tuple[int, int, str]]:
    """Tramos que quedaron sin marcar y parecen datos personales: (inicio, fin, motivo)."""
    sombra = _sombra(texto)
    tramos = [(m.start(), m.end(), MOTIVO_NUMERO_RESIDUAL) for m in _NUMERO_LARGO.finditer(sombra)]
    tramos += [(m.start(), m.end(), MOTIVO_EMAIL_RESIDUAL) for m in _EMAIL_RESIDUAL.finditer(texto)]
    tramos += [(m.start(), m.end(), MOTIVO_CONTEXTO_SIN_MARCAR) for m in _CONTEXTO_RESIDUAL.finditer(texto)]
    return sorted(tramos)


def _procesar(texto: str) -> tuple[str, _Estado]:
    estado = _Estado()
    for regla in _REGLAS:
        texto = regla(texto, estado)
    return texto, estado


_CONECTORES = frozenset({"de", "del", "la", "las", "los", "y"})
_PREFIJO_CALLE = re.compile(
    r"^(?i:calle|avenida|av\.|avda\.?|pasaje|pje\.|boulevard|bulevar|bv\.|diagonal|barrio|b[°º])[ \t]+"
)
_SIN_ACENTO = str.maketrans("áéíóúüàèìòù", "aeiouuaeiou")
MAX_ENTIDADES_ORIGINAL = 200  # tope de valores buscados en la salida (acota el costo)


def _clave(valor: str) -> str:
    return " ".join(valor.lower().translate(_SIN_ACENTO).split())


def _reaparecen(texto: str, original: str, estado: _Estado) -> str:
    """Salida: si una entidad del texto original reaparece (sin importar acentos, mayúsculas ni
    espacios), se reemplaza y se marca. Una sola alternación ordenada por largo: O(largo)."""
    _, del_original = _procesar(normalizar(original))
    tipos: dict[str, str] = {}
    for tipo, valor in del_original.valores:
        valor = valor.strip(" \t,")
        candidatos = [valor]
        if tipo == "NOMBRE":  # cada palabra por separado ("la Sra. Gómez" -> "Gómez")
            candidatos += [p.strip(",") for p in valor.split() if p.lower() not in _CONECTORES]
        elif tipo == "DOMICILIO":  # "calle Falsa 123" reaparece como "Falsa 123"
            candidatos.append(_PREFIJO_CALLE.sub("", valor))
        for c in candidatos:
            if len(c) >= 3:
                tipos.setdefault(_clave(c), tipo)
    if not tipos:
        return texto
    claves = sorted(tipos, key=len, reverse=True)[:MAX_ENTIDADES_ORIGINAL]
    patron = re.compile(rf"(?<!\w)(?:{'|'.join(_flexible(c) for c in claves)})(?!\w)", re.IGNORECASE)

    def sub(m: re.Match[str]) -> str:
        tipo = tipos.get(_clave(m.group(0)), "NOMBRE")
        estado.cantidades[tipo] += 1
        estado.motivos.add(MOTIVO_REAPARECE_ORIGINAL)
        return marcador(tipo)

    return patron.sub(sub, texto)


def anonimizar(texto: str, modo: Modo, *, texto_original: str | None = None) -> ResultadoAnonimizacion:
    """Reemplaza datos personales por marcadores (docs/07). Determinístico, sin LLM.

    - `modo`: `"entrada"` (consulta, fragmentos y títulos antes de embeddings/prompt) o `"salida"`
      (sugerencia del modelo antes de mostrarla).
    - `texto_original` (opcional, solo salida): texto sin anonimizar de la consulta; si alguna de sus
      entidades reaparece literal en la salida se reemplaza y `completo=False` (docs/07).
    """
    if modo not in MODOS:
        raise ValueError("modo debe ser 'entrada' o 'salida'")
    if not isinstance(texto, str):
        raise TypeError("texto debe ser str")
    if len(texto) > MAX_CARACTERES:
        return _resultado(modo, "", _Estado(motivos={MOTIVO_TEXTO_EXCEDIDO}))

    salida, estado = _procesar(normalizar(texto))
    if modo == "salida" and texto_original:
        salida = _reaparecen(salida, texto_original[:MAX_CARACTERES], estado)
    estado.motivos.update(motivo for _, _, motivo in _sospechosos(salida))
    return _resultado(modo, salida, estado)


def _resultado(modo: str, texto: str, estado: _Estado) -> ResultadoAnonimizacion:
    cantidades = {t: estado.cantidades[t] for t in TIPOS if estado.cantidades[t]}
    motivos = tuple(sorted(estado.motivos))
    if motivos:
        # Solo códigos: nunca el texto ni los valores.
        log.info(
            "anonimización incompleta (modo=%s, motivos=%s)",
            modo,
            ",".join(motivos),
            extra={
                "evento": "anonimizacion.incompleta",
                "componente": "anonimizacion",
                "resultado": "incompleto",
            },
        )
    return ResultadoAnonimizacion(
        texto=texto,
        entidades=list(cantidades),
        completo=not motivos,
        cantidades=cantidades,
        motivos=motivos,
    )


def marcar_sospechosos(texto: str) -> str:
    """Envuelve en `⟦…⟧` los tramos sospechosos que quedaron sin marcar (revisión EX-08, docs/05).

    Recibe `r.texto` de `anonimizar` (ya normalizado: espacios y guiones Unicode unificados, sin
    invisibles); los tramos se calculan sobre ese texto. Pensado para mostrarle al operador qué
    revisar; el resultado no se libera automáticamente.
    """
    tramos = _sospechosos(texto)
    partes: list[str] = []
    cursor = 0
    for ini, fin, _ in tramos:
        if ini < cursor:  # solapado con el anterior
            if fin > cursor:
                partes[-1] = partes[-1][:-1] + texto[cursor:fin] + "⟧"
                cursor = fin
            continue
        partes.append(texto[cursor:ini])
        partes.append("⟦" + texto[ini:fin] + "⟧")
        cursor = fin
    partes.append(texto[cursor:])
    return "".join(partes)
