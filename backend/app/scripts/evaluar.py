"""Evaluación del RAG con el set `data/sinteticos/eval.jsonl` (T-26, docs/10 y docs/06).

    python -m app.scripts.evaluar [--eval RUTA] [--k 3] [--umbral 0.45] [--con-llm N] [--salida-json RUTA]

Usa el recuperador y el gateway reales de la app (`crear_recuperador`, `generar_texto`, prompt y
validación de citas del módulo `asistente`); no duplica su lógica. **Solo lectura** sobre la base: la
sesión se abre en una transacción `READ ONLY` y siempre se revierte. Solo datos sintéticos; no imprime
texto de documentos, de respuestas ni datos personales (solo ids de pregunta, métricas y nombres de
documento del set).

Cómo se calcula: cada pregunta se recupera **una vez** con umbral -1 y k grande (todo el pool de
candidatos con su similitud coseno). Como el umbral se aplica después de fusionar por RRF
(`pgvector.py`, `WHERE sim >= :umbral ... LIMIT :k`), filtrar y recortar ese pool reproduce lo que
devolvería el recuperador con cualquier umbral y k. El barrido reutiliza esas similitudes.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
import unicodedata
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

UMBRAL_DEFECTO = 0.45
K_DEFECTO = 3
POOL_K = 100  # k del pool de calibración: más que los candidatos de ambos rankings (2 x 20)
UMBRALES_BARRIDO = tuple(round(0.30 + 0.05 * i, 2) for i in range(9))  # 0.30 .. 0.70
KS_BARRIDO = (1, 2, 3, 4, 5, 6)
RUTA_EVAL = Path(__file__).resolve().parents[3] / "data" / "sinteticos" / "eval.jsonl"
TIPOS = ("vigencia", "unica", "sin_respuesta_cercano", "sin_respuesta_lejano")


# ---------------------------------------------------------------------------- set de evaluación
@dataclass(frozen=True)
class Pregunta:
    id: str
    modulo: str
    tipo: str
    pregunta: str
    fecha_problema: date
    fuente_documento: str | None
    fuente_version: int | None
    palabras_clave: tuple[str, ...]

    @property
    def sin_respuesta(self) -> bool:
        return self.fuente_documento is None


class SetInvalido(ValueError):
    pass


def cargar_set(ruta: Path) -> list[Pregunta]:
    """Lee y valida `eval.jsonl` (una pregunta por línea). Falla con un mensaje claro si algo no cumple."""
    preguntas: list[Pregunta] = []
    ids: set[str] = set()
    for n, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), start=1):
        if not linea.strip():
            continue
        try:
            d = json.loads(linea)
            preguntas.append(_pregunta(d))
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
            raise SetInvalido(f"Línea {n} inválida en {ruta.name}: {e}") from e
        if preguntas[-1].id in ids:
            raise SetInvalido(f"Línea {n}: id repetido {preguntas[-1].id}.")
        ids.add(preguntas[-1].id)
    if not preguntas:
        raise SetInvalido("El set de evaluación está vacío.")
    return preguntas


def _pregunta(d: dict[str, Any]) -> Pregunta:
    if d["tipo"] not in TIPOS:
        raise ValueError(f"tipo desconocido {d['tipo']!r}")
    texto = d["pregunta"]
    if not isinstance(texto, str) or not texto.strip():
        raise ValueError("pregunta vacía")
    fuente = d["fuente_esperada"]
    doc: str | None = None
    ver: int | None = None
    if fuente is not None:
        doc, ver = str(fuente["documento"]), int(fuente["version"])
    if (doc is None) != d["tipo"].startswith("sin_respuesta"):
        raise ValueError("fuente_esperada nula solo en las preguntas sin_respuesta_*")
    claves = d["palabras_clave_respuesta"]
    if not isinstance(claves, list) or any(not isinstance(c, str) for c in claves):
        raise ValueError("palabras_clave_respuesta debe ser una lista de textos")
    if (doc is None) == bool(claves):
        raise ValueError("palabras_clave_respuesta: vacía solo si no hay fuente esperada")
    return Pregunta(
        id=str(d["id"]),
        modulo=str(d["modulo"]),
        tipo=d["tipo"],
        pregunta=texto,
        fecha_problema=date.fromisoformat(d["fecha_problema"]),
        fuente_documento=doc,
        fuente_version=ver,
        palabras_clave=tuple(claves),
    )


# ---------------------------------------------------------------------------- resultados y métricas
@dataclass(frozen=True)
class Hit:
    documento: str
    version: int
    score: float
    vigente_a_la_fecha: bool  # lo informa el recuperador (SQL)
    vigencia_desde: date | None = None
    vigencia_hasta: date | None = None


@dataclass
class ResultadoPregunta:
    pregunta: Pregunta
    hits: list[Hit]  # pool completo (umbral -1), en el orden RRF del recuperador
    ms_recuperacion: int = 0

    @property
    def sim_max(self) -> float | None:
        return max((h.score for h in self.hits), default=None)

    def seleccion(self, umbral: float, k: int) -> list[Hit]:
        """Lo que devolvería el recuperador con (umbral, k): filtro por similitud y los k primeros por RRF."""
        return [h for h in self.hits if h.score >= umbral][:k]

    def es_fuente(self, h: Hit) -> bool:
        return h.documento == self.pregunta.fuente_documento and h.version == self.pregunta.fuente_version


def _pct(parte: int, total: int) -> float | None:
    return None if total == 0 else round(100.0 * parte / total, 1)


def vigencia_correcta(r: ResultadoPregunta) -> bool:
    """La versión de cada hallazgo estaba en vigor a la fecha del problema (si se conoce el rango) y,
    si hay fuente esperada, ningún hallazgo del documento esperado es de otra versión."""
    f = r.pregunta.fecha_problema
    for h in r.hits:
        if not h.vigente_a_la_fecha:
            return False
        if h.vigencia_desde is not None and f < h.vigencia_desde:
            return False
        if h.vigencia_hasta is not None and f > h.vigencia_hasta:
            return False
        if (
            r.pregunta.fuente_documento == h.documento
            and r.pregunta.fuente_version is not None
            and h.version != r.pregunta.fuente_version
        ):
            return False
    return True


def calcular_metricas(resultados: Sequence[ResultadoPregunta], k: int, umbral: float) -> dict[str, Any]:
    """Métricas con un umbral y un k dados. Definiciones:

    - `fuente_en_topk`: la fuente esperada (documento + versión) está entre los k hallazgos.
    - `fuente_primero`: es el primer hallazgo.
    - `ex01_correctos`: preguntas sin respuesta en el corpus que quedan sin hallazgos (EX-01).
    - `sin_sustento`: preguntas sin respuesta que igual traen hallazgos (el sistema respondería sin base).
    - `ex01_falsos`: preguntas con fuente que quedan sin hallazgos (se calla algo que sí está).
    - `fuente_perdida`: preguntas con fuente cuya fuente esperada no está en el top-k (incluye ex01_falsos).
    """
    con = [r for r in resultados if not r.pregunta.sin_respuesta]
    sin = [r for r in resultados if r.pregunta.sin_respuesta]
    en_topk = sum(1 for r in con if any(r.es_fuente(h) for h in r.seleccion(umbral, k)))
    primero = sum(1 for r in con if (s := r.seleccion(umbral, k)) and r.es_fuente(s[0]))
    ex01_ok = sum(1 for r in sin if not r.seleccion(umbral, k))
    ex01_falsos = sum(1 for r in con if not r.seleccion(umbral, k))
    vig = sum(1 for r in resultados if vigencia_correcta(r))
    return {
        "k": k,
        "umbral": umbral,
        "preguntas": len(resultados),
        "con_fuente": len(con),
        "sin_respuesta": len(sin),
        "fuente_en_topk": en_topk,
        "fuente_en_topk_pct": _pct(en_topk, len(con)),
        "fuente_primero": primero,
        "fuente_primero_pct": _pct(primero, len(con)),
        "version_vigente_ok": vig,
        "version_vigente_pct": _pct(vig, len(resultados)),
        "ex01_correctos": ex01_ok,
        "ex01_correctos_pct": _pct(ex01_ok, len(sin)),
        "sin_sustento": len(sin) - ex01_ok,
        "ex01_falsos": ex01_falsos,
        "fuente_perdida": len(con) - en_topk,
    }


def barrido_umbrales(
    resultados: Sequence[ResultadoPregunta], k: int, umbrales: Sequence[float] = UMBRALES_BARRIDO
) -> list[dict[str, Any]]:
    """Una fila por umbral, reutilizando las similitudes ya calculadas (sin volver a recuperar)."""
    return [calcular_metricas(resultados, k, u) for u in umbrales]


def barrido_k(
    resultados: Sequence[ResultadoPregunta], umbral: float, ks: Sequence[int] = KS_BARRIDO
) -> list[dict[str, Any]]:
    return [calcular_metricas(resultados, k, umbral) for k in ks]


def similitudes(resultados: Sequence[ResultadoPregunta]) -> list[dict[str, Any]]:
    """Por pregunta: similitud máxima y la de la fuente esperada (si apareció)."""
    filas = []
    for r in resultados:
        esperada = [h.score for h in r.hits if r.es_fuente(h)]
        filas.append(
            {
                "id": r.pregunta.id,
                "tipo": r.pregunta.tipo,
                "sim_max": None if r.sim_max is None else round(r.sim_max, 3),
                "sim_fuente_esperada": round(max(esperada), 3) if esperada else None,
                "rango_fuente_esperada": next((i + 1 for i, h in enumerate(r.hits) if r.es_fuente(h)), None),
                "primero": f"{r.hits[0].documento} v{r.hits[0].version}" if r.hits else None,
            }
        )
    return filas


def sugerir_umbral(filas: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    """Mayor umbral del barrido que no pierde ninguna fuente y deja el máximo de EX-01 correctos.

    Prioriza no responder sin sustento (principio 5) sin perder fuentes correctas: entre los umbrales
    con `fuente_perdida` mínima elige el de menos `sin_sustento` (y, en empate, el más bajo, que es el
    más holgado para fuentes reales)."""
    if not filas:
        return None
    min_perdidas = min(f["fuente_perdida"] for f in filas)
    candidatos = [f for f in filas if f["fuente_perdida"] == min_perdidas]
    mejor = min(f["sin_sustento"] for f in candidatos)
    return min((f for f in candidatos if f["sin_sustento"] == mejor), key=lambda f: f["umbral"])


# ---------------------------------------------------------------------------- generación (opcional)
def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.casefold())
    return "".join(c for c in s if not unicodedata.combining(c))


def palabras_clave_presentes(texto: str, claves: Sequence[str]) -> bool:
    """Cada elemento de `claves` debe aparecer (sin tildes ni mayúsculas); `a|b` admite alternativas."""
    t = _norm(texto)
    return all(any(_norm(alt.strip()) in t for alt in clave.split("|")) for clave in claves)


def percentil(valores: Sequence[float], p: float) -> float | None:
    if not valores:
        return None
    orden = sorted(valores)
    return orden[min(len(orden) - 1, max(0, math.ceil(p / 100 * len(orden)) - 1))]


@dataclass
class ResultadoLLM:
    id: str
    sin_informacion: bool
    citas_validas: int
    citas_invalidas: int
    palabras_clave_ok: bool | None
    ms: int
    esperaba_respuesta: bool
    confianza: float | None = None
    avisos: tuple[str, ...] = ()
    documentos_citados: tuple[str, ...] = ()
    texto: str | None = None  # solo con --guardar-textos
    respondio_sin_citas: bool = False  # el modelo respondió algo, pero sin ninguna cita válida


def resumen_llm(filas: Sequence[ResultadoLLM]) -> dict[str, Any]:
    con = [f for f in filas if f.esperaba_respuesta]
    sin = [f for f in filas if not f.esperaba_respuesta]
    ms = [float(f.ms) for f in filas]
    entregadas = [f for f in con if not f.sin_informacion]
    con_cita_valida = sum(
        1 for f in con if not f.sin_informacion and f.citas_validas > 0 and f.citas_invalidas == 0
    )
    return {
        "generadas": len(filas),
        "con_fuente": len(con),
        "citas_validas_pct": _pct(con_cita_valida, len(con)),
        "citas_invalidas_total": sum(f.citas_invalidas for f in filas),
        "entregadas": len(entregadas),
        "palabras_clave_pct": _pct(sum(1 for f in con if f.palabras_clave_ok), len(con)),
        "palabras_clave_en_entregadas_pct": _pct(
            sum(1 for f in entregadas if f.palabras_clave_ok), len(entregadas)
        ),
        "respondio_sin_citas": sum(1 for f in con if f.respondio_sin_citas),
        "respondio_sin_citas_con_palabras_clave": sum(
            1 for f in con if f.respondio_sin_citas and f.palabras_clave_ok
        ),
        "sin_respuesta_entregadas": sum(1 for f in sin if not f.sin_informacion),
        "sin_informacion_en_preguntas_con_fuente": sum(1 for f in con if f.sin_informacion),
        "sin_informacion_correctos": sum(1 for f in sin if f.sin_informacion),
        "sin_respuesta_generadas": len(sin),
        "latencia_p50_ms": percentil(ms, 50),
        "latencia_p90_ms": percentil(ms, 90),
    }


def elegir_para_llm(preguntas: Sequence[Pregunta], n: int) -> list[Pregunta]:
    """N preguntas repartidas parejo por el set (determinístico)."""
    if n <= 0:
        return []
    if n >= len(preguntas):
        return list(preguntas)
    return [preguntas[(i * len(preguntas)) // n] for i in range(n)]


# ---------------------------------------------------------------------------- ejecución real
def _hit(h: Any) -> Hit:
    md = h.metadatos
    return Hit(
        documento=str(md.get("titulo") or ""),
        version=int(md.get("version") or 0),
        score=float(h.score),
        vigente_a_la_fecha=bool(md.get("vigente_a_la_fecha")),
        vigencia_desde=md.get("vigencia_desde"),
        vigencia_hasta=md.get("vigencia_hasta"),
    )


async def recuperar_set(
    session: Any, preguntas: Sequence[Pregunta]
) -> tuple[list[ResultadoPregunta], dict[str, list[Any]]]:
    from app.modules.anonimizacion.service import anonimizar
    from app.modules.asistente import prompt as P
    from app.modules.asistente.service import crear_recuperador
    from app.modules.documentacion.service import listar_modulos_activos
    from app.recuperador import ConsultaRecuperacion

    modulos = {codigo: mid for mid, codigo, _ in listar_modulos_activos(session)}
    recuperador = crear_recuperador(session)
    resultados: list[ResultadoPregunta] = []
    crudos: dict[str, list[Any]] = {}
    for p in preguntas:
        if p.modulo not in modulos:
            raise SetInvalido(f"{p.id}: el módulo {p.modulo} no existe en la base.")
        anon = anonimizar(p.pregunta, "entrada")  # mismo paso que el flujo real: solo texto anonimizado
        if not anon.completo:
            raise SetInvalido(f"{p.id}: la pregunta no se pudo anonimizar por completo.")
        t0 = time.monotonic()
        hallazgos = await recuperador.buscar(
            ConsultaRecuperacion(
                texto=P.truncar_consulta(anon.texto),
                fecha_problema=p.fecha_problema,
                modulo_id=modulos[p.modulo],
                k_fragmentos=POOL_K,
                k_conocimiento=0,
                umbral=-1.0,
            )
        )
        ms = int((time.monotonic() - t0) * 1000)
        resultados.append(ResultadoPregunta(p, [_hit(h) for h in hallazgos], ms))
        crudos[p.id] = list(hallazgos)
    return resultados, crudos


async def evaluar_llm(
    session: Any,
    resultados: Sequence[ResultadoPregunta],
    crudos: dict[str, list[Any]],
    n: int,
    k: int,
    umbral: float,
    guardar_textos: bool = False,
) -> list[ResultadoLLM]:
    from app.modules.anonimizacion.service import anonimizar
    from app.modules.asistente import prompt as P
    from app.modules.asistente.service import _avisos, _fuentes, generar_texto, leer_parametros

    umbral_confianza = leer_parametros(session).umbral_confianza
    salida: list[ResultadoLLM] = []
    for p in elegir_para_llm([r.pregunta for r in resultados], n):
        hallazgos = [h for h in crudos[p.id] if h.score >= umbral][:k]
        if not hallazgos:  # EX-01 sin llamar al modelo (flujo real)
            salida.append(
                ResultadoLLM(p.id, True, 0, 0, None if p.sin_respuesta else False, 0, not p.sin_respuesta)
            )
            continue
        fuentes = _fuentes(hallazgos)
        anon = anonimizar(p.pregunta, "entrada")
        mensajes = P.armar_mensajes(
            p.modulo, p.fecha_problema, [f.prompt for f in fuentes], P.truncar_consulta(anon.texto)
        )
        t0 = time.monotonic()
        try:
            g = await generar_texto(mensajes)
        except Exception as e:  # noqa: BLE001 - IA caída/lenta: se informa y se sigue
            print(f"  {p.id}: la generación falló ({type(e).__name__})", file=sys.stderr)
            continue
        ms = int((time.monotonic() - t0) * 1000)
        citas = P.validar_citas(g.texto, [f.ref for f in fuentes])
        ok = None if p.sin_respuesta else palabras_clave_presentes(citas.texto, p.palabras_clave)
        confianza = avisos = None
        docs: tuple[str, ...] = ()
        texto = None
        if not citas.sin_informacion:
            sim_max = max(f.hallazgo.score for f in fuentes)
            confianza = P.calcular_confianza(
                sim_max, P.cobertura_citas(citas.texto), citas.invalidas, citas.total
            )
            avisos = tuple(_avisos(fuentes, citas.validas, confianza, umbral_confianza))
            docs = tuple(
                sorted(
                    {
                        f"{f.hallazgo.metadatos.get('titulo')} v{f.hallazgo.metadatos.get('version')}"
                        for f in fuentes
                        if f.ref in citas.validas
                    }
                )
            )
            if guardar_textos:
                texto = anonimizar(citas.texto, "salida", texto_original=p.pregunta).texto
        salida.append(
            ResultadoLLM(
                p.id,
                citas.sin_informacion,
                len(citas.validas),
                citas.invalidas,
                ok,
                ms,
                not p.sin_respuesta,
                None if confianza is None else round(confianza, 3),
                avisos or (),
                docs,
                texto,
                citas.sin_informacion and g.texto.strip().rstrip(".").upper() != P.RESPUESTA_SIN_INFORMACION,
            )
        )
    return salida


# ---------------------------------------------------------------------------- informe
def _f(v: float | None, ancho: int = 5) -> str:
    return "-".rjust(ancho) if v is None else f"{v:.1f}".rjust(ancho)


def informe_texto(rep: dict[str, Any]) -> str:
    m = rep["metricas"]
    L: list[str] = []
    L.append(
        f"Set: {m['preguntas']} preguntas ({m['con_fuente']} con fuente, {m['sin_respuesta']} sin respuesta). k={m['k']}, umbral={m['umbral']}"
    )
    L.append(
        f"Fuente correcta en top-{m['k']}:  {m['fuente_en_topk']}/{m['con_fuente']} ({_f(m['fuente_en_topk_pct'], 0).strip()} %)"
    )
    L.append(
        f"Fuente correcta en 1.er puesto: {m['fuente_primero']}/{m['con_fuente']} ({_f(m['fuente_primero_pct'], 0).strip()} %)"
    )
    L.append(
        f"Versión vigente correcta (SQL): {m['version_vigente_ok']}/{m['preguntas']} ({_f(m['version_vigente_pct'], 0).strip()} %)"
    )
    L.append(
        f"EX-01 correctos: {m['ex01_correctos']}/{m['sin_respuesta']}; sin sustento (responderia sin base): {m['sin_sustento']}; EX-01 falsos (con fuente): {m['ex01_falsos']}"
    )
    L.append("")
    L.append(
        "Similitud por pregunta (sim_max = mayor coseno del pool; fuente = coseno de la fuente esperada, rango RRF)"
    )
    for s in rep["similitudes"]:
        L.append(
            f"  {s['id']:6} {s['tipo']:22} sim_max={_f(s['sim_max'], 5) if s['sim_max'] is None else format(s['sim_max'], '.3f')}  fuente={'-' if s['sim_fuente_esperada'] is None else format(s['sim_fuente_esperada'], '.3f')}  rango={s['rango_fuente_esperada'] or '-'}  1.o={s['primero'] or '-'}"
        )
    L.append("")
    L.append(
        f"Barrido de umbral (k={m['k']}): fuente_topk  primero  EX01_ok  sin_sustento  EX01_falsos  fuente_perdida"
    )
    for f in rep["barrido_umbral"]:
        L.append(
            f"  {f['umbral']:.2f}   {f['fuente_en_topk']:>3}/{f['con_fuente']}  {f['fuente_primero']:>5}  {f['ex01_correctos']:>5}/{f['sin_respuesta']}  {f['sin_sustento']:>9}  {f['ex01_falsos']:>10}  {f['fuente_perdida']:>13}"
        )
    L.append("")
    L.append(f"Barrido de k (umbral={m['umbral']}): fuente_topk  primero")
    for f in rep["barrido_k"]:
        L.append(f"  k={f['k']}   {f['fuente_en_topk']:>3}/{f['con_fuente']}  {f['fuente_primero']:>5}")
    s = rep.get("umbral_sugerido")
    if s:
        L.append("")
        L.append(
            f"Umbral sugerido por el barrido (k={m['k']}): {s['umbral']:.2f} (fuentes perdidas {s['fuente_perdida']}, sin sustento {s['sin_sustento']})"
        )
    if rep.get("llm"):
        ll = rep["llm"]
        L.append("")
        L.append(
            f"Con LLM ({ll['generadas']} generadas): citas válidas {ll['citas_validas_pct']} %, palabras clave {ll['palabras_clave_pct']} %, SIN_INFORMACION en preguntas con fuente {ll['sin_informacion_en_preguntas_con_fuente']}, p50 {ll['latencia_p50_ms']} ms, p90 {ll['latencia_p90_ms']} ms"
        )
    return "\n".join(L)


async def ejecutar(args: argparse.Namespace) -> dict[str, Any]:
    from app.core.db import get_sessionmaker
    from app.gateway_ia import cerrar_gateway

    preguntas = cargar_set(Path(args.eval))
    sesiones = get_sessionmaker()
    session = sesiones()
    try:
        session.connection().exec_driver_sql("SET TRANSACTION READ ONLY")  # solo lectura sobre la base
        resultados, crudos = await recuperar_set(session, preguntas)
        llm: list[ResultadoLLM] = []
        if args.con_llm > 0:
            llm = await evaluar_llm(
                session, resultados, crudos, args.con_llm, args.k, args.umbral, args.guardar_textos
            )
    finally:
        session.rollback()
        session.close()
        await cerrar_gateway()
    pool = barrido_umbrales(resultados, args.k)
    return {
        "metricas": calcular_metricas(resultados, args.k, args.umbral),
        "similitudes": similitudes(resultados),
        "barrido_umbral": pool,
        "barrido_k": barrido_k(resultados, args.umbral),
        "umbral_sugerido": sugerir_umbral(pool),
        "latencia_recuperacion_ms": {
            "p50": percentil([float(r.ms_recuperacion) for r in resultados], 50),
            "p90": percentil([float(r.ms_recuperacion) for r in resultados], 90),
        },
        "llm": resumen_llm(llm) if llm else None,
        "llm_detalle": [asdict(x) for x in llm],
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Evalúa el RAG con data/sinteticos/eval.jsonl (solo lectura).")
    ap.add_argument("--eval", default=str(RUTA_EVAL), help="ruta del eval.jsonl")
    ap.add_argument("--k", type=int, default=K_DEFECTO)
    ap.add_argument("--umbral", type=float, default=UMBRAL_DEFECTO)
    ap.add_argument("--con-llm", type=int, default=0, metavar="N", help="genera la respuesta de N preguntas")
    ap.add_argument(
        "--guardar-textos",
        action="store_true",
        help="con --salida-json, incluye el texto generado (sintético)",
    )
    ap.add_argument("--salida-json", default=None, metavar="RUTA", help="escribe el informe en JSON")
    args = ap.parse_args(argv)
    try:
        rep = asyncio.run(ejecutar(args))
    except SetInvalido as e:
        print(f"Set de evaluación inválido: {e}", file=sys.stderr)
        return 2
    print(informe_texto(rep))
    if args.salida_json:
        Path(args.salida_json).write_text(
            json.dumps(rep, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
