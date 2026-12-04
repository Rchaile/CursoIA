"""`PgvectorRecuperador`: búsqueda híbrida con vigencia sobre PostgreSQL + pgvector (docs/06, Etapa 1).

Pipeline (todo determinístico, en SQL):
1. **Versiones elegibles**: `estado IN ('INDEXADA','VIGENCIA_CERRADA')` (una `ARCHIVADA` nunca se
   recupera), documento activo, sección del módulo y vigencia a `fecha_problema`:
   `fecha >= vigencia_desde AND (vigencia_hasta IS NULL OR fecha <= vigencia_hasta)`.
   El filtro va en el `WHERE` de cada ranking, **antes** del `ORDER BY` por similitud.
2. **Ranking vectorial**: distancia coseno (`<=>`, índice HNSW) sobre fragmentos activos de esas
   versiones, `LIMIT candidatos` (20 por defecto; cada ranking aporta como mucho ese número). Con un
   filtro selectivo el HNSW puede devolver menos filas de las pedidas: se activa `hnsw.iterative_scan = relaxed_order` (pgvector >= 0.8) con
   `SET LOCAL`, y el resultado se reordena por distancia exacta (requisito de `relaxed_order`).
3. **Ranking léxico** (misma vigencia), en tres pasos:
   - *Candidatos por OR* de los lexemas de `to_tsvector('spanish', :texto)` (sin stopwords, con
     stemming), armado en el servidor con `websearch_to_tsquery('simple', '"lex1" or "lex2" ...')`.
     `websearch_to_tsquery('spanish', texto)` exige TODOS los términos (AND) y una pregunta en
     lenguaje natural casi nunca matchea.
   - *Cobertura mínima*: el fragmento debe contener al menos `ceil(n/2)` de los `n` lexemas de la
     consulta (mínimo 2 si `n >= 2`; 1 si `n == 1`). Una sola palabra genérica en común no alcanza.
   - *Puntaje*: `ts_rank_cd` (cover density) + `PESO_PROXIMIDAD` por cada par de lexemas
     consecutivos de la consulta que aparece a 1-3 posiciones en el fragmento
     (`tsquery_phrase(a, b, 1..3)`, armado con `plainto_tsquery`, sin concatenar texto de tsquery).
   El texto viaja siempre como parámetro enlazado; ninguna de estas funciones falla por sintaxis.
4. **RRF**: `1/(K_RRF + rango_vectorial) + 1/(K_RRF + rango_lexico)`; se descarta todo hallazgo con
   similitud coseno < umbral y se devuelven los `k` mejores.
5. **EX-06**: si el módulo no tiene ningún fragmento vigente a la fecha, se repite tomando de cada
   documento la versión de vigencia más cercana que tenga fragmentos activos con embedding, y se
   marca `VERSION_NO_VIGENTE_A_LA_FECHA`.
6. **RF-11 / CP-02**: cada fragmento informa `version_actual` (mayor `numero` indexado del documento).

Lee `fragmentos`, `documento_versiones`, `documentos`, `secciones` y `conocimiento`: es la capa de
búsqueda que define CLAUDE.md (`app/recuperador/`). Solo lectura.

Notas para el llamador (T-18):
- Los `SET LOCAL` (`hnsw.ef_search`, `hnsw.iterative_scan`, `hnsw.scan_mem_multiplier`) quedan
  vigentes hasta el fin de la transacción del llamador (commit/rollback); solo afectan a escaneos HNSW.
- `buscar` es `async` (puede esperar el embedding del gateway), pero las consultas SQL usan la
  `Session` sincrónica del llamador y bloquean el event loop mientras corren (~10-15 ms medidos).
"""

import math
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.gateway_ia.errores import IARespuestaInvalida
from app.recuperador.interface import (
    AVISO_VERSION_NO_VIGENTE,
    CANDIDATOS_POR_RANKING,
    K_RRF,
    ConsultaRecuperacion,
    Hallazgo,
)

DIMENSION_EMBEDDING = 1024
EF_SEARCH_MINIMO = 40  # default de pgvector
# El escaneo iterativo corta al llegar a `scan_mem_multiplier * work_mem` (o a `hnsw.max_scan_tuples`,
# 20000). Con vectores de 1024 dimensiones, 4 MB de work_mem alcanzan para ~1000 tuplas visitadas, y
# los fragmentos inactivos o fuera de vigencia (y las tuplas muertas hasta el VACUUM) también cuentan.
HNSW_SCAN_MEM_MULTIPLIER = 4
# Bonus léxico por par de términos consecutivos de la consulta que aparecen cerca en el fragmento.
# ts_rank_cd suma ~0.1 por ocurrencia (peso D): un par cercano vale como dos ocurrencias más.
PESO_PROXIMIDAD = 0.2

FuncionEmbeddings = Callable[[list[str]], Awaitable[list[list[float]]]]

# --- Versiones elegibles -------------------------------------------------------------------
# Ambas variantes devuelven ids de `documento_versiones`; se insertan como CTE `versiones`.
_BASE_VERSIONES = """
    FROM documento_versiones v
    JOIN documentos d ON d.id = v.documento_id AND d.activo
    JOIN secciones s ON s.id = d.seccion_id
    WHERE v.estado IN ('INDEXADA', 'VIGENCIA_CERRADA')
      AND s.modulo_id = :modulo_id
"""

# Vigentes a la fecha del problema (principio 2 de CLAUDE.md).
_VERSIONES_VIGENTES = (
    "SELECT v.id"
    + _BASE_VERSIONES
    + """
      AND CAST(:fecha AS date) >= v.vigencia_desde
      AND (v.vigencia_hasta IS NULL OR CAST(:fecha AS date) <= v.vigencia_hasta)
"""
)

# EX-06: por documento, la versión cuya vigencia queda más cerca de la fecha (en días) entre las que
# tienen fragmentos recuperables (si la más cercana no tiene, se usa la siguiente). Empate (fecha a
# igual distancia de dos versiones) → la más antigua, la última que estuvo en vigor.
_VERSIONES_MAS_CERCANAS = (
    "SELECT DISTINCT ON (v.documento_id) v.id"
    + _BASE_VERSIONES
    + """
      AND EXISTS (SELECT 1 FROM fragmentos fv
                  WHERE fv.version_id = v.id AND fv.activo AND fv.embedding IS NOT NULL)
    ORDER BY v.documento_id,
             CASE WHEN CAST(:fecha AS date) < v.vigencia_desde
                    THEN v.vigencia_desde - CAST(:fecha AS date)
                  WHEN v.vigencia_hasta IS NOT NULL AND CAST(:fecha AS date) > v.vigencia_hasta
                    THEN CAST(:fecha AS date) - v.vigencia_hasta
                  ELSE 0 END,
             v.vigencia_desde
"""
)

_HAY_FRAGMENTOS_VIGENTES = f"""
WITH versiones AS ({_VERSIONES_VIGENTES})
SELECT EXISTS (
    SELECT 1 FROM fragmentos f
    WHERE f.activo AND f.embedding IS NOT NULL AND f.version_id IN (SELECT id FROM versiones)
)
"""

_BUSCAR_FRAGMENTOS = """
WITH versiones AS ({versiones}),
sem_candidatos AS MATERIALIZED (
    SELECT f.id, f.embedding <=> CAST(:emb AS vector) AS distancia
    FROM fragmentos f
    WHERE f.activo AND f.embedding IS NOT NULL
      AND f.version_id IN (SELECT id FROM versiones)
    ORDER BY f.embedding <=> CAST(:emb AS vector)
    LIMIT :candidatos
),
sem AS (
    SELECT id, row_number() OVER (ORDER BY distancia, id) AS r FROM sem_candidatos
),
lexemas_consulta AS (
    SELECT t.lexeme AS lexema, t.positions[1] AS pos
    FROM unnest(to_tsvector('spanish', :texto)) AS t
),
consulta_lexica AS (
    SELECT array_agg(lexema) AS lexemas,
           CASE WHEN count(*) <= 1 THEN count(*)
                ELSE GREATEST(2, ceil(count(*) / 2.0)) END AS minimo,
           websearch_to_tsquery('simple', string_agg('"' || lexema || '"', ' or ')) AS consulta
    FROM lexemas_consulta
),
pares AS (
    SELECT tsquery_phrase(plainto_tsquery('simple', lexema), plainto_tsquery('simple', siguiente), 1)
        || tsquery_phrase(plainto_tsquery('simple', lexema), plainto_tsquery('simple', siguiente), 2)
        || tsquery_phrase(plainto_tsquery('simple', lexema), plainto_tsquery('simple', siguiente), 3)
           AS par
    FROM (
        SELECT lexema, lead(lexema) OVER (ORDER BY pos, lexema) AS siguiente FROM lexemas_consulta
    ) lc
    WHERE siguiente IS NOT NULL
),
lex AS (
    SELECT id, row_number() OVER (ORDER BY puntaje DESC, id) AS r
    FROM (
        SELECT f.id,
               ts_rank_cd(f.texto_tsv, q.consulta)
                 + :peso_proximidad * (SELECT count(*) FROM pares p WHERE f.texto_tsv @@ p.par) AS puntaje
        FROM fragmentos f, consulta_lexica q
        WHERE f.activo AND f.texto_tsv @@ q.consulta
          AND f.version_id IN (SELECT id FROM versiones)
          AND (SELECT count(*) FROM unnest(q.lexemas) AS l(lexema)
               WHERE l.lexema = ANY (tsvector_to_array(f.texto_tsv))) >= q.minimo
        ORDER BY puntaje DESC, f.id
        LIMIT :candidatos
    ) lx
),
fusion AS (
    SELECT COALESCE(sem.id, lex.id) AS id, sem.r AS r_sem, lex.r AS r_lex,
           COALESCE(1.0 / (:k_rrf + sem.r), 0) + COALESCE(1.0 / (:k_rrf + lex.r), 0) AS rrf
    FROM sem FULL OUTER JOIN lex ON lex.id = sem.id
),
puntuados AS (
    SELECT fu.id, fu.r_sem, fu.r_lex, fu.rrf,
           1 - (f.embedding <=> CAST(:emb AS vector)) AS sim
    FROM fusion fu JOIN fragmentos f ON f.id = fu.id
)
SELECT f.id, f.texto, f.titulo_seccion, f.pagina,
       v.id AS version_id, v.numero, v.vigencia_desde, v.vigencia_hasta,
       d.id AS documento_id, d.titulo, s.nombre AS seccion,
       p.sim, p.rrf, p.r_sem, p.r_lex,
       act.id AS version_actual_id, act.numero AS version_actual
FROM puntuados p
JOIN fragmentos f ON f.id = p.id
JOIN documento_versiones v ON v.id = f.version_id
JOIN documentos d ON d.id = v.documento_id
JOIN secciones s ON s.id = d.seccion_id
LEFT JOIN LATERAL (
    SELECT va.id, va.numero FROM documento_versiones va
    WHERE va.documento_id = d.id AND va.estado IN ('INDEXADA', 'VIGENCIA_CERRADA')
    ORDER BY va.numero DESC LIMIT 1
) act ON true
WHERE p.sim >= :umbral
ORDER BY p.rrf DESC, p.sim DESC, f.id
LIMIT :k
"""

# Casos resueltos aprobados (RF-10): solo vectorial (la tabla no tiene tsvector); vigencia heredada
# del documento fuente si existe (docs/06 "Conocimiento").
_BUSCAR_CONOCIMIENTO = """
WITH candidatos AS MATERIALIZED (
    SELECT c.id, c.embedding <=> CAST(:emb AS vector) AS distancia
    FROM conocimiento c
    WHERE c.estado = 'APROBADA' AND c.indexado AND c.embedding IS NOT NULL
      AND c.modulo_id = :modulo_id
      AND (c.vigencia_desde IS NULL OR CAST(:fecha AS date) >= c.vigencia_desde)
      AND (c.vigencia_hasta IS NULL OR CAST(:fecha AS date) <= c.vigencia_hasta)
    ORDER BY c.embedding <=> CAST(:emb AS vector)
    LIMIT :candidatos
)
SELECT c.id, c.pregunta_anonimizada, c.respuesta, c.vigencia_desde, c.vigencia_hasta,
       1 - ca.distancia AS sim
FROM candidatos ca JOIN conocimiento c ON c.id = ca.id
WHERE 1 - ca.distancia >= :umbral
ORDER BY ca.distancia, c.id
LIMIT :k
"""


def vector_literal(embedding: Sequence[float]) -> str:
    """Valida dimensión y finitud y arma el literal `[x,y,...]` que se enlaza como parámetro."""
    if isinstance(embedding, str | bytes) or len(embedding) != DIMENSION_EMBEDDING:
        raise ValueError(f"El embedding de la consulta debe tener dimensión {DIMENSION_EMBEDDING}.")
    valores: list[str] = []
    for x in embedding:
        if isinstance(x, bool) or not isinstance(x, int | float) or not math.isfinite(x):
            raise ValueError("El embedding de la consulta tiene componentes no numéricos o no finitos.")
        valores.append(repr(float(x)))
    return "[" + ",".join(valores) + "]"


async def _embeddings_gateway(textos: list[str]) -> list[list[float]]:
    from app.gateway_ia import embeddings  # import diferido: el gateway arma su cliente perezosamente

    return await embeddings(textos)


class PgvectorRecuperador:
    """Implementación Etapa 1 de `RecuperadorInterface` sobre la sesión SQLAlchemy del llamador."""

    def __init__(
        self,
        session: Session,
        *,
        embeddings: FuncionEmbeddings | None = None,
        candidatos: int = CANDIDATOS_POR_RANKING,
        k_rrf: int = K_RRF,
        iterative_scan: bool = True,
    ) -> None:
        if candidatos < 1 or k_rrf < 1:
            raise ValueError("candidatos y k_rrf deben ser positivos.")
        self._session = session
        self._embeddings = embeddings or _embeddings_gateway
        self._candidatos = candidatos
        self._k_rrf = k_rrf
        self._iterative_scan = iterative_scan

    async def buscar(self, q: ConsultaRecuperacion) -> list[Hallazgo]:
        if q.k_fragmentos == 0 and q.k_conocimiento == 0:
            return []
        emb = await self._embedding(q)
        self._configurar_hnsw(max(q.k_fragmentos, q.k_conocimiento))
        hallazgos = self._buscar_fragmentos(q, emb) if q.k_fragmentos else []
        if q.k_conocimiento:
            hallazgos += self._buscar_conocimiento(q, emb)
        return hallazgos

    # ------------------------------------------------------------------------------ internos
    async def _embedding(self, q: ConsultaRecuperacion) -> str:
        if q.embedding is not None:
            return vector_literal(q.embedding)
        vectores = await self._embeddings([q.texto])
        if len(vectores) != 1:
            raise IARespuestaInvalida("El servicio de IA no devolvió un único embedding para la consulta.")
        try:
            return vector_literal(vectores[0])
        except ValueError as e:
            raise IARespuestaInvalida(
                f"El servicio de IA no devolvió un embedding válido de dimensión {DIMENSION_EMBEDDING}."
            ) from e

    def _configurar_hnsw(self, k: int) -> None:
        """`SET LOCAL` de los parámetros HNSW (valores enlazados vía `set_config(..., true)`)."""
        ef_search = max(EF_SEARCH_MINIMO, self._candidatos, k)
        modo = "relaxed_order" if self._iterative_scan else "off"
        self._session.execute(
            text(
                "SELECT set_config('hnsw.ef_search', :ef, true), "
                "set_config('hnsw.iterative_scan', :modo, true), "
                "set_config('hnsw.scan_mem_multiplier', :mem, true)"
            ),
            {"ef": str(ef_search), "modo": modo, "mem": str(HNSW_SCAN_MEM_MULTIPLIER)},
        )

    def _parametros(self, q: ConsultaRecuperacion, emb: str, k: int) -> dict[str, Any]:
        return {
            "modulo_id": q.modulo_id,
            "fecha": q.fecha_problema,
            "emb": emb,
            "texto": q.texto,
            "candidatos": self._candidatos,
            "k_rrf": self._k_rrf,
            "peso_proximidad": PESO_PROXIMIDAD,
            "umbral": q.umbral,
            "k": k,
        }

    def _hay_fragmentos_vigentes(self, q: ConsultaRecuperacion) -> bool:
        fila = self._session.execute(
            text(_HAY_FRAGMENTOS_VIGENTES), {"modulo_id": q.modulo_id, "fecha": q.fecha_problema}
        ).scalar_one()
        return bool(fila)

    def _buscar_fragmentos(self, q: ConsultaRecuperacion, emb: str) -> list[Hallazgo]:
        vigentes = self._hay_fragmentos_vigentes(q)
        if not vigentes and not q.permitir_no_vigente:
            return []
        sql = _BUSCAR_FRAGMENTOS.format(
            versiones=_VERSIONES_VIGENTES if vigentes else _VERSIONES_MAS_CERCANAS
        )
        filas = self._session.execute(text(sql), self._parametros(q, emb, q.k_fragmentos)).mappings()
        avisos = () if vigentes else (AVISO_VERSION_NO_VIGENTE,)
        return [_hallazgo_fragmento(f, vigentes, avisos) for f in filas]

    def _buscar_conocimiento(self, q: ConsultaRecuperacion, emb: str) -> list[Hallazgo]:
        filas = self._session.execute(
            text(_BUSCAR_CONOCIMIENTO), self._parametros(q, emb, q.k_conocimiento)
        ).mappings()
        return [
            Hallazgo(
                tipo="conocimiento",
                id=f["id"],
                texto=f["respuesta"],
                score=float(f["sim"]),
                metadatos={
                    "pregunta": f["pregunta_anonimizada"],
                    "vigencia_desde": f["vigencia_desde"],
                    "vigencia_hasta": f["vigencia_hasta"],
                },
            )
            for f in filas
        ]


def _hallazgo_fragmento(f: Any, vigente: bool, avisos: tuple[str, ...]) -> Hallazgo:
    version_actual = f["version_actual"]
    metadatos: dict[str, Any] = {
        "documento_id": f["documento_id"],
        "titulo": f["titulo"],
        "seccion": f["seccion"],
        "version_id": f["version_id"],
        "version": f["numero"],
        "titulo_seccion": f["titulo_seccion"],
        "pagina": f["pagina"],
        "vigencia_desde": f["vigencia_desde"],
        "vigencia_hasta": f["vigencia_hasta"],
        "vigente_a_la_fecha": vigente,
        "version_actual": version_actual,
        "version_actual_id": f["version_actual_id"],
        "es_version_actual": version_actual == f["numero"],
        "rrf": float(f["rrf"]),
        "rango_vectorial": f["r_sem"],
        "rango_lexico": f["r_lex"],
    }
    return Hallazgo(
        tipo="fragmento",
        id=f["id"],
        texto=f["texto"],
        score=float(f["sim"]),
        metadatos=metadatos,
        avisos=avisos,
    )
