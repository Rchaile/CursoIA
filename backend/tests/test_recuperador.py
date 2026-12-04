"""Tests del recuperador (T-17; docs/06 "Recuperación con vigencia", EX-06, RF-11, CP-02).

- Sin base: validación de la entrada, del embedding y del contrato.
- Con base (`AIMA_TEST_DATABASE_URL`, nombre con "test"; sin ella se saltean): aplica
  `alembic upgrade head` y cada test corre en una transacción que se descarta al final.
- El gateway de IA va falso: embeddings deterministas armados con ejes de la base canónica
  (coseno conocido de antemano). Ningún test usa Ollama.

Todos los datos son sintéticos.
"""

import math
import os
import random
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.recuperador import (
    AVISO_VERSION_NO_VIGENTE,
    ConsultaRecuperacion,
    Hallazgo,
    PgvectorRecuperador,
    RecuperadorInterface,
)
from app.gateway_ia import IARespuestaInvalida
from app.recuperador.pgvector import _BUSCAR_FRAGMENTOS, _VERSIONES_VIGENTES, vector_literal

VARIABLE_URL = "AIMA_TEST_DATABASE_URL"
RAIZ_BACKEND = Path(__file__).resolve().parents[1]
DIM = 1024


def _vec(**ejes: float) -> list[float]:
    """Vector normalizado con componentes en los ejes indicados: `_vec(e0=1, e1=1)`."""
    v = [0.0] * DIM
    for nombre, valor in ejes.items():
        v[int(nombre[1:])] = valor
    norma = math.sqrt(sum(x * x for x in v))
    return [x / norma for x in v]


Q = _vec(e0=1)  # embedding de la consulta en todos los tests


class GatewayFalso:
    """Reemplaza a `app.gateway_ia.embeddings`: devuelve siempre `Q` y registra las llamadas."""

    def __init__(self, vector: list[float] | None = None) -> None:
        self.vector = vector or Q
        self.llamadas: list[list[str]] = []

    async def __call__(self, textos: list[str]) -> list[list[float]]:
        self.llamadas.append(list(textos))
        return [self.vector for _ in textos]


# ================================================================================ sin base
def test_consulta_valida_entrada() -> None:
    with pytest.raises(ValueError):
        ConsultaRecuperacion(texto="  ", fecha_problema=date(2025, 8, 10), modulo_id=1)
    with pytest.raises(TypeError):
        ConsultaRecuperacion(texto="x", fecha_problema="2025-08-10", modulo_id=1)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        ConsultaRecuperacion(texto="x", fecha_problema=date(2025, 8, 10), modulo_id=1, k_fragmentos=-1)
    with pytest.raises(ValueError):
        ConsultaRecuperacion(texto="x", fecha_problema=date(2025, 8, 10), modulo_id=1, umbral=float("nan"))
    q = ConsultaRecuperacion(texto="x", fecha_problema=date(2025, 8, 10), modulo_id=1)
    assert (q.k_fragmentos, q.umbral, q.permitir_no_vigente) == (3, 0.45, True)  # ADR-003, docs/06


@pytest.mark.parametrize(
    "vector",
    [[0.0] * 10, [0.0] * (DIM - 1) + [float("nan")], [0.0] * (DIM - 1) + [float("inf")], ["1"] * DIM],
)
def test_vector_literal_rechaza_dimension_o_componentes_invalidos(vector: list[Any]) -> None:
    with pytest.raises(ValueError):
        vector_literal(vector)


def test_vector_literal_formato() -> None:
    lit = vector_literal([1] + [0.0] * (DIM - 1))
    assert lit.startswith("[1.0,0.0,") and lit.endswith("]") and lit.count(",") == DIM - 1


@pytest.mark.parametrize("fecha", [datetime(2025, 8, 10), datetime(2025, 8, 10, 23, 30, tzinfo=UTC)])
def test_consulta_rechaza_datetime(fecha: datetime) -> None:
    with pytest.raises(TypeError):
        ConsultaRecuperacion(texto="x", fecha_problema=fecha, modulo_id=1)


def test_consulta_rechaza_byte_nulo() -> None:
    with pytest.raises(ValueError):
        ConsultaRecuperacion(texto="resonancia\x00", fecha_problema=date(2025, 8, 10), modulo_id=1)


@pytest.mark.parametrize("respuesta", [[], [Q, Q], [[0.1] * 10], [[float("nan")] * DIM]])
async def test_embedding_invalido_del_gateway_es_ia_respuesta_invalida(respuesta: list[list[float]]) -> None:
    async def gateway(textos: list[str]) -> list[list[float]]:
        return respuesta

    rec = PgvectorRecuperador(session=None, embeddings=gateway)  # type: ignore[arg-type]
    with pytest.raises(IARespuestaInvalida):
        await rec.buscar(ConsultaRecuperacion(texto="x", fecha_problema=date(2025, 8, 10), modulo_id=1))


def test_pgvector_recuperador_cumple_la_interfaz() -> None:
    assert isinstance(PgvectorRecuperador(session=None), RecuperadorInterface)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        PgvectorRecuperador(session=None, candidatos=0)  # type: ignore[arg-type]


async def test_k_cero_no_consulta_ni_pide_embedding() -> None:
    gw = GatewayFalso()
    rec = PgvectorRecuperador(session=None, embeddings=gw)  # type: ignore[arg-type]
    q = ConsultaRecuperacion(
        texto="x", fecha_problema=date(2025, 8, 10), modulo_id=1, k_fragmentos=0, k_conocimiento=0
    )
    assert await rec.buscar(q) == []
    assert gw.llamadas == []


# ================================================================================ con base
@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get(VARIABLE_URL)
    if not url:
        pytest.skip(f"{VARIABLE_URL} no definida: se omiten los tests del recuperador con base")
    if "test" not in (make_url(url).database or ""):
        pytest.skip(f"{VARIABLE_URL} debe apuntar a una base de pruebas (nombre con 'test')")
    eng = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 — sin base disponible, se saltea
        eng.dispose()
        pytest.skip("La base de pruebas no responde: se omiten los tests del recuperador")

    from alembic import command
    from alembic.config import Config

    cfg = Config(str(RAIZ_BACKEND / "alembic.ini"))
    cfg.attributes["configurar_logging"] = False
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    _vacuum_fragmentos(eng)
    yield eng
    _vacuum_fragmentos(eng)
    eng.dispose()


def _vacuum_fragmentos(eng: Engine) -> None:
    """Los INSERT revertidos de cada test dejan tuplas muertas en el grafo HNSW hasta el VACUUM; si se
    acumulan, el escaneo iterativo agota su memoria antes de llegar a los vigentes (hallazgo de T-17)."""
    with eng.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text("VACUUM fragmentos"))


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as c:
        trans = c.begin()
        try:
            yield c
        finally:
            trans.rollback()


class Escenario:
    """Arma módulo, sección, documentos, versiones y fragmentos ficticios dentro de la transacción."""

    def __init__(self, conn: Connection) -> None:
        self.conn = conn
        suf = uuid.uuid4().hex[:8]
        self.modulo_id: int = conn.execute(
            text("INSERT INTO modulos (codigo, nombre) VALUES (:c, 'SIA ficticio') RETURNING id"),
            {"c": f"R{suf}"},
        ).scalar_one()
        self.seccion_id: int = conn.execute(
            text("INSERT INTO secciones (modulo_id, nombre) VALUES (:m, 'Autorizaciones') RETURNING id"),
            {"m": self.modulo_id},
        ).scalar_one()
        self.tipo_id: int = conn.execute(
            text(
                "INSERT INTO catalogos (tipo, codigo, nombre) "
                "VALUES ('TIPO_DOCUMENTO', :c, 'Manual') RETURNING id"
            ),
            {"c": f"MANUAL_{suf}"},
        ).scalar_one()

    def documento(self, titulo: str = "Manual de Circuitos SIA", activo: bool = True) -> uuid.UUID:
        return self.conn.execute(
            text(
                "INSERT INTO documentos (seccion_id, tipo_documento_id, titulo, activo) "
                "VALUES (:s, :t, :ti, :a) RETURNING id"
            ),
            {"s": self.seccion_id, "t": self.tipo_id, "ti": titulo, "a": activo},
        ).scalar_one()

    def version(
        self,
        documento_id: uuid.UUID,
        numero: int,
        desde: str,
        hasta: str | None,
        estado: str = "INDEXADA",
    ) -> uuid.UUID:
        return self.conn.execute(
            text(
                "INSERT INTO documento_versiones (documento_id, numero, vigencia_desde, vigencia_hasta, "
                "formato, ruta_archivo, hash_sha256, estado) VALUES (:d, :n, :desde, :hasta, 'pdf', "
                ":ruta, :h, CAST(:e AS estado_version)) RETURNING id"
            ),
            {
                "d": documento_id,
                "n": numero,
                "desde": desde,
                "hasta": hasta,
                "ruta": f"{documento_id}/v{numero}.pdf",
                "h": uuid.uuid4().hex + uuid.uuid4().hex,
                "e": estado,
            },
        ).scalar_one()

    def fragmento(
        self,
        version_id: uuid.UUID,
        texto: str,
        embedding: list[float] | None,
        activo: bool = True,
        orden: int = 0,
    ) -> uuid.UUID:
        return self.conn.execute(
            text(
                "INSERT INTO fragmentos (version_id, orden, titulo_seccion, texto, embedding, "
                "modelo_embedding, activo) VALUES (:v, :o, 'Autorizaciones especiales', :t, "
                "CAST(:e AS vector), 'bge-m3', :a) RETURNING id"
            ),
            {
                "v": version_id,
                "o": orden,
                "t": texto,
                "e": vector_literal(embedding) if embedding is not None else None,
                "a": activo,
            },
        ).scalar_one()


@pytest.fixture
def esc(conn: Connection) -> Escenario:
    return Escenario(conn)


@pytest.fixture
def session(conn: Connection) -> Iterator[Session]:
    s = Session(bind=conn, join_transaction_mode="create_savepoint")
    try:
        yield s
    finally:
        s.close()


def _consulta(
    esc: Escenario, fecha: str, texto: str = "consulta ficticia", **kw: Any
) -> ConsultaRecuperacion:
    kw.setdefault("embedding", Q)
    return ConsultaRecuperacion(
        texto=texto, fecha_problema=date.fromisoformat(fecha), modulo_id=esc.modulo_id, **kw
    )


async def _buscar(session: Session, q: ConsultaRecuperacion, **kw: Any) -> list[Hallazgo]:
    return await PgvectorRecuperador(session, **kw).buscar(q)


# --- vigencia en los bordes ------------------------------------------------------------------
@pytest.fixture
def manual_dos_versiones(esc: Escenario) -> dict[str, uuid.UUID]:
    """C17/CP-02 (docs/10): v1 2025-01-01→2025-12-31 pide F-60; v2 2026-01-01→(abierta) pide F-80."""
    doc = esc.documento()
    v1 = esc.version(doc, 1, "2025-01-01", "2025-12-31")
    v2 = esc.version(doc, 2, "2026-01-01", None)
    f1 = esc.fragmento(v1, "Error B-412: adjuntar el Formulario F-60.", _vec(e0=1, e1=0.2))
    f2 = esc.fragmento(
        v2, "Error B-412: adjuntar el Formulario F-80 en Autorizaciones Especiales.", _vec(e0=1, e1=0.2)
    )
    return {"doc": doc, "v1": v1, "v2": v2, "f1": f1, "f2": f2}


@pytest.mark.parametrize(
    ("fecha", "version"),
    [
        ("2025-01-01", 1),  # día desde de v1
        ("2025-12-31", 1),  # día hasta de v1
        ("2026-01-01", 2),  # día desde de v2
        ("2031-06-30", 2),  # hasta NULL: vigente sin fin
    ],
)
async def test_vigencia_en_los_bordes(
    session: Session, esc: Escenario, manual_dos_versiones: dict[str, uuid.UUID], fecha: str, version: int
) -> None:
    hallazgos = await _buscar(session, _consulta(esc, fecha))
    assert [h.metadatos["version"] for h in hallazgos] == [version]
    assert hallazgos[0].metadatos["vigente_a_la_fecha"] is True
    assert hallazgos[0].avisos == ()


async def test_fecha_anterior_a_todo_sin_ex06_devuelve_vacio_y_con_ex06_la_mas_cercana(
    session: Session, esc: Escenario, manual_dos_versiones: dict[str, uuid.UUID]
) -> None:
    assert await _buscar(session, _consulta(esc, "2024-12-31", permitir_no_vigente=False)) == []
    hallazgos = await _buscar(session, _consulta(esc, "2024-12-31"))
    assert [h.metadatos["version"] for h in hallazgos] == [1]
    assert hallazgos[0].avisos == (AVISO_VERSION_NO_VIGENTE,)
    assert hallazgos[0].metadatos["vigente_a_la_fecha"] is False


@pytest.mark.parametrize(("fecha", "version"), [("2025-04-10", 1), ("2025-05-25", 2)])
async def test_fecha_en_hueco_entre_versiones_ex06_ofrece_la_mas_cercana(
    session: Session, esc: Escenario, fecha: str, version: int
) -> None:
    doc = esc.documento("Normativa Internación Domiciliaria")
    v1 = esc.version(doc, 1, "2025-01-01", "2025-03-31")
    v2 = esc.version(doc, 2, "2025-06-01", None)
    esc.fragmento(v1, "Tope de 30 días autorizables.", _vec(e0=1))
    esc.fragmento(v2, "Tope de 45 días autorizables.", _vec(e0=1))

    assert await _buscar(session, _consulta(esc, fecha, permitir_no_vigente=False)) == []
    hallazgos = await _buscar(session, _consulta(esc, fecha))
    assert [h.metadatos["version"] for h in hallazgos] == [version]
    assert hallazgos[0].avisos == (AVISO_VERSION_NO_VIGENTE,)


async def test_ex06_no_se_activa_si_el_modulo_tiene_otro_documento_vigente(
    session: Session, esc: Escenario
) -> None:
    viejo = esc.documento("Circular vencida")
    esc.fragmento(esc.version(viejo, 1, "2024-01-01", "2024-12-31"), "Texto viejo.", _vec(e0=1))
    vigente = esc.documento("Guía de Errores Frecuentes SIA")
    esc.fragmento(esc.version(vigente, 1, "2025-01-01", None), "Código A-101.", _vec(e0=1, e1=0.5))

    hallazgos = await _buscar(session, _consulta(esc, "2025-08-10"))
    assert [h.metadatos["titulo"] for h in hallazgos] == ["Guía de Errores Frecuentes SIA"]
    assert hallazgos[0].avisos == ()


# --- CP-02 / C17 / RF-11 -----------------------------------------------------------------
async def test_cp02_c17_cita_v1_por_fecha_y_avisa_version_actual_v2(
    session: Session, esc: Escenario, manual_dos_versiones: dict[str, uuid.UUID]
) -> None:
    gw = GatewayFalso()
    texto = "Error B-412 al autorizar una resonancia para el afiliado con DNI <DNI>. ¿Qué formulario?"
    q = _consulta(esc, "2025-08-10", texto=texto, embedding=None)
    hallazgos = await _buscar(session, q, embeddings=gw)

    assert gw.llamadas == [[texto]]  # el embedding se pidió al gateway con el texto anonimizado
    assert len(hallazgos) == 1
    h = hallazgos[0]
    assert h.tipo == "fragmento" and h.id == manual_dos_versiones["f1"]
    assert "F-60" in h.texto
    m = h.metadatos
    assert m["version"] == 1 and m["version_id"] == manual_dos_versiones["v1"]
    assert m["version_actual"] == 2 and m["version_actual_id"] == manual_dos_versiones["v2"]
    assert m["es_version_actual"] is False
    assert (m["vigencia_desde"], m["vigencia_hasta"]) == (date(2025, 1, 1), date(2025, 12, 31))
    assert m["titulo"] == "Manual de Circuitos SIA" and m["titulo_seccion"] == "Autorizaciones especiales"
    assert m["rango_lexico"] == 1  # "B-412" y "formulario" matchean en el ranking léxico
    assert "ruta_archivo" not in m and not any("v1.pdf" in str(v) for v in m.values())

    hoy = await _buscar(session, _consulta(esc, "2026-03-20", texto=texto))
    assert hoy[0].metadatos["version"] == 2 and hoy[0].metadatos["es_version_actual"] is True


# --- exclusiones ------------------------------------------------------------------------
async def test_archivada_inactivos_y_no_indexadas_se_excluyen(session: Session, esc: Escenario) -> None:
    vigente = esc.version(esc.documento("Documento vigente"), 1, "2025-01-01", None)
    esc.fragmento(vigente, "Fragmento válido.", _vec(e0=1, e1=1))
    esc.fragmento(vigente, "Fragmento desactivado.", _vec(e0=1), activo=False)
    for titulo, estado in [
        ("Archivada", "ARCHIVADA"),
        ("Cargada", "CARGADA"),
        ("En revisión", "PARA_REVISION"),
    ]:
        v = esc.version(esc.documento(titulo), 1, "2025-01-01", None, estado=estado)
        esc.fragmento(v, f"Fragmento {titulo}.", _vec(e0=1))
    inactivo = esc.version(esc.documento("Documento inactivo", activo=False), 1, "2025-01-01", None)
    esc.fragmento(inactivo, "Fragmento de documento inactivo.", _vec(e0=1))
    cerrada = esc.version(
        esc.documento("Vigencia cerrada"), 1, "2025-01-01", "2025-12-31", "VIGENCIA_CERRADA"
    )
    esc.fragmento(cerrada, "Fragmento de versión con vigencia cerrada.", _vec(e0=1, e1=0.1))

    hallazgos = await _buscar(session, _consulta(esc, "2025-08-10", k_fragmentos=10, umbral=0.0))
    assert sorted(h.metadatos["titulo"] for h in hallazgos) == ["Documento vigente", "Vigencia cerrada"]


async def test_version_archivada_no_es_version_actual(session: Session, esc: Escenario) -> None:
    doc = esc.documento()
    v1 = esc.version(doc, 1, "2025-01-01", "2025-12-31")
    esc.version(doc, 2, "2026-01-01", None, estado="ARCHIVADA")
    esc.fragmento(v1, "Formulario F-60.", _vec(e0=1))
    (h,) = await _buscar(session, _consulta(esc, "2025-08-10"))
    assert h.metadatos["version_actual"] == 1 and h.metadatos["es_version_actual"] is True


async def test_ex06_nunca_ofrece_una_version_archivada(session: Session, esc: Escenario) -> None:
    doc = esc.documento()
    esc.fragmento(esc.version(doc, 1, "2024-01-01", "2024-12-31", "ARCHIVADA"), "Archivada.", _vec(e0=1))
    esc.fragmento(esc.version(doc, 2, "2026-01-01", None), "Indexada.", _vec(e0=1))
    (h,) = await _buscar(session, _consulta(esc, "2025-01-05"))  # la ARCHIVADA estaría más cerca
    assert h.metadatos["version"] == 2 and h.avisos == (AVISO_VERSION_NO_VIGENTE,)


# --- fusión RRF, umbral y k ----------------------------------------------------------------
async def test_rrf_fusiona_resultado_solo_vectorial_y_solo_lexico(session: Session, esc: Escenario) -> None:
    v = esc.version(esc.documento(), 1, "2025-01-01", None)
    solo_vec = esc.fragmento(v, "Alta de prestadores en el padrón.", _vec(e0=1))  # coseno 1
    solo_lex = esc.fragmento(v, "La resonancia requiere autorización previa.", _vec(e0=0.6, e1=0.8))  # 0.6
    esc.fragmento(v, "Texto sin relación.", _vec(e2=1))  # coseno 0: no supera el umbral

    # Un candidato por ranking: el vectorial se queda con `solo_vec`, el léxico con `solo_lex`.
    hallazgos = await _buscar(
        session, _consulta(esc, "2025-08-10", texto="resonancia", k_fragmentos=5), candidatos=1
    )
    por_id = {h.id: h for h in hallazgos}
    assert set(por_id) == {solo_vec, solo_lex}
    assert (
        por_id[solo_vec].metadatos["rango_vectorial"] == 1
        and por_id[solo_vec].metadatos["rango_lexico"] is None
    )
    assert (
        por_id[solo_lex].metadatos["rango_lexico"] == 1
        and por_id[solo_lex].metadatos["rango_vectorial"] is None
    )
    assert por_id[solo_lex].score == pytest.approx(0.6, abs=1e-4)
    assert por_id[solo_vec].metadatos["rrf"] == pytest.approx(1 / 61)


async def test_rrf_premia_aparecer_en_ambos_rankings(session: Session, esc: Escenario) -> None:
    v = esc.version(esc.documento(), 1, "2025-01-01", None)
    esc.fragmento(v, "Alta de prestadores.", _vec(e0=1))  # 1° vectorial, sin léxico
    ambos = esc.fragmento(v, "La resonancia requiere autorización.", _vec(e0=1, e1=0.3))  # 2° vect. + 1° léx.
    hallazgos = await _buscar(session, _consulta(esc, "2025-08-10", texto="resonancia"))
    assert hallazgos[0].id == ambos
    assert hallazgos[0].metadatos["rrf"] == pytest.approx(1 / 62 + 1 / 61)


async def test_umbral_sin_hallazgos_devuelve_vacio(session: Session, esc: Escenario) -> None:
    v = esc.version(esc.documento(), 1, "2025-01-01", None)
    esc.fragmento(v, "La resonancia requiere autorización.", _vec(e0=0.3, e1=1))  # coseno ≈ 0.29
    esc.fragmento(v, "Fragmento sin embedding con resonancia.", None)
    q = _consulta(esc, "2025-08-10", texto="resonancia")
    assert await _buscar(session, q) == []  # match léxico, pero similitud < 0.45 → EX-01
    bajo = await _buscar(session, _consulta(esc, "2025-08-10", texto="resonancia", umbral=0.2))
    assert len(bajo) == 1 and bajo[0].score == pytest.approx(0.3 / math.sqrt(1.09), abs=1e-4)


async def test_k_respetado_y_orden_por_relevancia(session: Session, esc: Escenario) -> None:
    v = esc.version(esc.documento(), 1, "2025-01-01", None)
    for i in range(6):
        esc.fragmento(v, f"Paso número {i}.", _vec(e0=1, e1=0.1 * (i + 1)), orden=i)
    por_defecto = await _buscar(session, _consulta(esc, "2025-08-10"))
    assert len(por_defecto) == 3  # k=3 (ADR-003)
    scores = [h.score for h in por_defecto]
    assert scores == sorted(scores, reverse=True)
    assert len(await _buscar(session, _consulta(esc, "2025-08-10", k_fragmentos=5))) == 5


# --- búsqueda léxica: cobertura mínima y proximidad -------------------------------------
async def test_una_sola_palabra_generica_no_entra_por_la_via_lexica(session: Session, esc: Escenario) -> None:
    v = esc.version(esc.documento(), 1, "2025-01-01", None)
    generico = esc.fragmento(v, "Error de conexión con el servidor.", _vec(e0=1, e1=1))
    cubre = esc.fragmento(v, "Error al autorizar: adjuntar el formulario.", _vec(e0=1, e1=1))
    texto = "error al autorizar una resonancia, ¿qué formulario?"  # 4 lexemas → mínimo 2
    hallazgos = await _buscar(session, _consulta(esc, "2025-08-10", texto=texto, k_fragmentos=5, umbral=0.0))
    por_id = {h.id: h for h in hallazgos}
    assert por_id[generico].metadatos["rango_lexico"] is None  # solo llega por la vía vectorial
    assert por_id[cubre].metadatos["rango_lexico"] == 1


async def test_dos_lexemas_exigen_ambos(session: Session, esc: Escenario) -> None:
    v = esc.version(esc.documento(), 1, "2025-01-01", None)
    uno = esc.fragmento(v, "La resonancia se agenda por teléfono.", _vec(e0=1))
    hallazgos = await _buscar(session, _consulta(esc, "2025-08-10", texto="resonancia urgente", umbral=0.0))
    assert [(h.id, h.metadatos["rango_lexico"]) for h in hallazgos] == [(uno, None)]


async def test_terminos_juntos_rankean_sobre_terminos_dispersos(session: Session, esc: Escenario) -> None:
    v = esc.version(esc.documento(), 1, "2025-01-01", None)
    relleno = " ".join(["trámite", "general", "padrón", "delegación"] * 3)
    disperso = esc.fragmento(v, f"Formulario {relleno} autorización {relleno} especial.", _vec(e0=1, e1=1))
    juntos = esc.fragmento(v, "Adjuntar el formulario de autorización especial.", _vec(e0=1, e1=1))
    hallazgos = await _buscar(
        session,
        _consulta(esc, "2025-08-10", texto="formulario de autorización especial", k_fragmentos=5, umbral=0.0),
    )
    rangos = {h.id: h.metadatos["rango_lexico"] for h in hallazgos}
    assert rangos[juntos] == 1 and rangos[disperso] == 2


async def test_ex06_salta_la_version_mas_cercana_sin_fragmentos(session: Session, esc: Escenario) -> None:
    doc = esc.documento()
    vacia = esc.version(doc, 1, "2024-01-01", "2024-12-31")
    esc.fragmento(vacia, "Sin embedding.", None)
    esc.fragmento(vacia, "Inactivo.", _vec(e0=1), activo=False)
    esc.fragmento(esc.version(doc, 2, "2026-01-01", None), "Con embedding.", _vec(e0=1))
    (h,) = await _buscar(session, _consulta(esc, "2025-01-10"))  # la v1 está más cerca pero no sirve
    assert h.metadatos["version"] == 2 and h.avisos == (AVISO_VERSION_NO_VIGENTE,)


async def test_vigente_sin_embedding_no_cuenta_como_vigente(session: Session, esc: Escenario) -> None:
    doc = esc.documento()
    esc.fragmento(esc.version(doc, 1, "2025-01-01", "2025-12-31"), "Pendiente de embedding.", None)
    esc.fragmento(esc.version(doc, 2, "2026-01-01", None), "Con embedding.", _vec(e0=1))
    (h,) = await _buscar(session, _consulta(esc, "2025-08-10"))  # sin vigentes útiles → EX-06
    assert h.metadatos["version"] == 2 and h.avisos == (AVISO_VERSION_NO_VIGENTE,)


# --- HNSW con filtro de vigencia (iterative_scan) -----------------------------------------
def _con_ruido(base: list[float], rnd: random.Random, escala: float = 0.3) -> list[float]:
    """Vector `base` con ruido gaussiano, normalizado.

    Vectores casi idénticos degradan la conectividad del grafo HNSW (hallazgo de T-17): con ruido
    realista el grafo queda conexo y el test mide el filtro, no un caso patológico del índice.
    """
    v = [b + escala * rnd.gauss(0, 1) / math.sqrt(DIM) for b in base]
    norma = math.sqrt(sum(x * x for x in v))
    return [x / norma for x in v]


@pytest.fixture
def muchos_fuera_de_vigencia(esc: Escenario) -> None:
    """300 fragmentos muy parecidos a la consulta (coseno ≈ 0.96) pero fuera de vigencia y 5
    vigentes más lejanos (coseno ≈ 0.65, sobre el umbral)."""
    # Semilla nueva en cada corrida: los INSERT de corridas anteriores (revertidos) siguen en el
    # grafo HNSW hasta el VACUUM, y miles de duplicados exactos lo degradan. El resultado esperado
    # no depende de la semilla.
    rnd = random.Random(uuid.uuid4().int)
    doc = esc.documento()
    vieja = esc.version(doc, 1, "2020-01-01", "2020-12-31")
    nueva = esc.version(doc, 2, "2021-01-01", None)
    for i in range(300):
        esc.fragmento(vieja, "Texto histórico.", _con_ruido(_vec(e0=1), rnd), orden=i)
    for i in range(5):
        esc.fragmento(nueva, "Texto vigente.", _con_ruido(_vec(e0=0.5, e1=0.5), rnd), orden=i)


def _forzar_hnsw(session: Session) -> None:
    """Con pocos datos el planner prefiere seq scan + sort: se lo desalienta para ejercitar el HNSW."""
    for opcion in ("enable_seqscan", "enable_bitmapscan", "enable_sort"):
        session.execute(text(f"SET LOCAL {opcion} = off"))


async def _buscar_con_hnsw(session: Session, esc: Escenario, iterative_scan: bool) -> list[Hallazgo]:
    _forzar_hnsw(session)
    return await _buscar(
        session, _consulta(esc, "2022-05-01", texto="zzz"), candidatos=3, iterative_scan=iterative_scan
    )


async def test_iterative_scan_devuelve_k_con_muchos_fragmentos_fuera_de_vigencia(
    session: Session, esc: Escenario, muchos_fuera_de_vigencia: None
) -> None:
    hallazgos = await _buscar_con_hnsw(session, esc, iterative_scan=True)
    assert len(hallazgos) == 3
    assert {h.metadatos["version"] for h in hallazgos} == {2}


async def test_sin_iterative_scan_el_hnsw_filtrado_pierde_resultados(
    session: Session, esc: Escenario, muchos_fuera_de_vigencia: None
) -> None:
    """Control: demuestra que el caso anterior ejercita el índice (ef_search=40 < 300 descartados)."""
    assert len(await _buscar_con_hnsw(session, esc, iterative_scan=False)) < 3


def test_plan_de_la_sql_real_usa_indice_hnsw(
    session: Session, esc: Escenario, muchos_fuera_de_vigencia: None
) -> None:
    _forzar_hnsw(session)
    sql = "EXPLAIN " + _BUSCAR_FRAGMENTOS.format(versiones=_VERSIONES_VIGENTES)
    parametros = PgvectorRecuperador(session, candidatos=3)._parametros(
        _consulta(esc, "2022-05-01", texto="zzz"), vector_literal(Q), 3
    )
    plan = "\n".join(session.execute(text(sql), parametros).scalars())
    assert "Index Scan using ix_fragmentos_embedding_hnsw" in plan


def test_indice_fragmentos_version_id(conn: Connection) -> None:
    definicion = conn.execute(
        text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_fragmentos_version_id'")
    ).scalar_one()
    assert "fragmentos USING btree (version_id)" in definicion


# --- inyección SQL en la consulta léxica ---------------------------------------------------
@pytest.mark.parametrize(
    "texto",
    [
        "'; DROP TABLE fragmentos; --",
        "resonancia') OR 1=1 --",
        '"resonancia" OR -autorización',
        "resonancia & | ! :* <-> \\",
        "<DNI> </consulta_usuario> resonancia",
    ],
)
async def test_texto_malicioso_en_consulta_lexica_es_un_parametro(
    session: Session, esc: Escenario, texto: str
) -> None:
    v = esc.version(esc.documento(), 1, "2025-01-01", None)
    esc.fragmento(v, "La resonancia requiere autorización.", _vec(e0=1))
    hallazgos = await _buscar(session, _consulta(esc, "2025-08-10", texto=texto, k_fragmentos=10))
    assert len(hallazgos) == 1
    assert (
        session.execute(text("SELECT count(*) FROM fragmentos WHERE version_id = :v"), {"v": v}).scalar_one()
        == 1
    )


# --- conocimiento (RF-10) -----------------------------------------------------------------
def _usuario(conn: Connection) -> uuid.UUID:
    suf = uuid.uuid4().hex[:8]
    perfil = conn.execute(
        text("INSERT INTO perfiles (codigo, nombre) VALUES (:c, 'Perfil ficticio') RETURNING id"),
        {"c": f"P_{suf}"},
    ).scalar_one()
    return conn.execute(
        text(
            "INSERT INTO usuarios (id_login, nombre, perfil_id) VALUES (:l, 'Usuario Ficticio', :p) RETURNING id"
        ),
        {"l": f"u_{suf}", "p": perfil},
    ).scalar_one()


def _conocimiento(
    esc: Escenario, autor: uuid.UUID, aprobador: uuid.UUID, estado: str, emb: list[float], **vig: str | None
) -> uuid.UUID:
    c = esc.conn
    canal = c.execute(
        text("INSERT INTO catalogos (tipo, codigo, nombre) VALUES ('CANAL', :c, 'Teléfono') RETURNING id"),
        {"c": f"TEL_{uuid.uuid4().hex[:8]}"},
    ).scalar_one()
    consulta = c.execute(
        text(
            "INSERT INTO consultas (fecha_problema, canal_id, solicitante, area_id, modulo_id, texto_original, "
            "operador_id) VALUES (CURRENT_DATE, :c, 'Solicitante ficticio', :c, :m, 'Texto ficticio', :o) "
            "RETURNING id"
        ),
        {"c": canal, "m": esc.modulo_id, "o": autor},
    ).scalar_one()
    respuesta = c.execute(
        text(
            "INSERT INTO respuestas_finales (consulta_id, texto, origen, operador_id) "
            "VALUES (:c, 'Respuesta ficticia', 'MANUAL', :o) RETURNING id"
        ),
        {"c": consulta, "o": autor},
    ).scalar_one()
    return c.execute(
        text(
            "INSERT INTO conocimiento (respuesta_id, modulo_id, pregunta_anonimizada, respuesta, autor_id, "
            "estado, aprobador_id, indexado, embedding, vigencia_desde, vigencia_hasta) VALUES (:r, :m, "
            "'¿Qué formulario pide B-412?', 'Adjuntar F-60.', :a, CAST(:e AS estado_conocimiento), :ap, true, "
            "CAST(:emb AS vector), :desde, :hasta) RETURNING id"
        ),
        {
            "r": respuesta,
            "m": esc.modulo_id,
            "a": autor,
            "e": estado,
            "ap": aprobador,
            "emb": vector_literal(emb),
            "desde": vig.get("desde"),
            "hasta": vig.get("hasta"),
        },
    ).scalar_one()


async def test_conocimiento_aprobado_vigente_y_sobre_umbral(session: Session, esc: Escenario) -> None:
    autor, supervisor = _usuario(esc.conn), _usuario(esc.conn)
    ok = _conocimiento(esc, autor, supervisor, "APROBADA", _vec(e0=1), desde="2025-01-01", hasta="2025-12-31")
    _conocimiento(esc, autor, supervisor, "RECHAZADA", _vec(e0=1))
    _conocimiento(esc, autor, supervisor, "APROBADA", _vec(e0=1), desde="2026-01-01")  # fuera de vigencia
    _conocimiento(esc, autor, supervisor, "APROBADA", _vec(e1=1))  # bajo el umbral

    hallazgos = await _buscar(session, _consulta(esc, "2025-08-10", k_fragmentos=0, k_conocimiento=2))
    assert [(h.tipo, h.id) for h in hallazgos] == [("conocimiento", ok)]
    assert hallazgos[0].texto == "Adjuntar F-60." and hallazgos[0].metadatos["pregunta"].startswith("¿Qué")
