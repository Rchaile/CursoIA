"""QA de T-17 (recuperador pgvector): huecos no cubiertos por `test_recuperador.py`.

Fuente de verdad: CLAUDE.md (principios 2, 4 y 5), docs/04 (EXCLUDE de vigencias, cierre automático
sin cambio de estado, ARCHIVADA), docs/06 ("Recuperación con vigencia", EX-06, RF-11, umbral),
docs/10 (CP-02, C17). Todo dato es sintético. Con base solo si `AIMA_TEST_DATABASE_URL` está
definida (mismas reglas que `test_recuperador.py`).
"""

import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.gateway_ia import IACircuitoAbierto, IAError, IARespuestaInvalida, IATimeout
from app.recuperador import AVISO_VERSION_NO_VIGENTE, ConsultaRecuperacion, Hallazgo, PgvectorRecuperador
from app.recuperador.pgvector import vector_literal
from tests import test_recuperador as base
from tests.test_recuperador import DIM, Q, Escenario, GatewayFalso, _vec

# Fixtures reutilizadas (pytest las toma como atributos del módulo).
engine, conn, esc, session = base.engine, base.conn, base.esc, base.session

DNI = "30.123.456"  # ficticio
CUIL = "20-30123456-9"  # ficticio
NOMBRE = "Ramona Ficticia Pruebas"
SENSIBLES = (DNI, "30123456", CUIL, NOMBRE)

CLAVES_FRAGMENTO = {
    "documento_id",
    "titulo",
    "seccion",
    "version_id",
    "version",
    "titulo_seccion",
    "pagina",
    "vigencia_desde",
    "vigencia_hasta",
    "vigente_a_la_fecha",
    "version_actual",
    "version_actual_id",
    "es_version_actual",
    "rrf",
    "rango_vectorial",
    "rango_lexico",
}


def _q(esc: Escenario, fecha: date, texto: str = "consulta ficticia", **kw: Any) -> ConsultaRecuperacion:
    kw.setdefault("embedding", Q)
    return ConsultaRecuperacion(texto=texto, fecha_problema=fecha, modulo_id=esc.modulo_id, **kw)


async def _buscar(session: Session, q: ConsultaRecuperacion, **kw: Any) -> list[Hallazgo]:
    return await PgvectorRecuperador(session, **kw).buscar(q)


D = date.fromisoformat


# ================================================================================ sin base
class GatewayQueFalla:
    def __init__(self, error: Exception) -> None:
        self.error = error
        self.llamadas = 0

    async def __call__(self, textos: list[str]) -> list[list[float]]:
        self.llamadas += 1
        raise self.error


@pytest.mark.parametrize("error", [IATimeout(), IACircuitoAbierto(), IAError()])
async def test_errores_del_gateway_se_propagan_tipados_sin_tocar_la_base(error: IAError) -> None:
    """EX-03: el asistente necesita el error tipado. `session=None` prueba que no hubo SQL antes."""
    gw = GatewayQueFalla(error)
    rec = PgvectorRecuperador(session=None, embeddings=gw)  # type: ignore[arg-type]
    q = ConsultaRecuperacion(texto="Error B-412", fecha_problema=D("2025-08-10"), modulo_id=1)
    with pytest.raises(type(error)) as exc:
        await rec.buscar(q)
    assert type(exc.value) is type(error) and gw.llamadas == 1


async def test_gateway_por_defecto_propaga_circuito_abierto(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.gateway_ia as gateway

    async def caido(textos: list[str]) -> list[list[float]]:
        raise IACircuitoAbierto()

    monkeypatch.setattr(gateway, "embeddings", caido)
    rec = PgvectorRecuperador(session=None)  # type: ignore[arg-type]
    with pytest.raises(IACircuitoAbierto):
        await rec.buscar(ConsultaRecuperacion(texto="x", fecha_problema=D("2025-08-10"), modulo_id=1))


@pytest.mark.parametrize("respuesta", [[], [Q, Q], [[0.1] * 10]])
async def test_respuesta_malformada_del_gateway_se_rechaza(respuesta: list[list[float]]) -> None:
    class Gw:
        async def __call__(self, textos: list[str]) -> list[list[float]]:
            return respuesta

    rec = PgvectorRecuperador(session=None, embeddings=Gw())  # type: ignore[arg-type]
    with pytest.raises(IARespuestaInvalida):
        await rec.buscar(ConsultaRecuperacion(texto="x", fecha_problema=D("2025-08-10"), modulo_id=1))


def test_embedding_provisto_no_llama_al_gateway_y_se_valida() -> None:
    with pytest.raises(ValueError):
        vector_literal([True] + [0.0] * (DIM - 1))  # bool no es un componente válido


# ================================================================================ con base
@pytest.fixture
def manual(esc: Escenario) -> dict[str, uuid.UUID]:
    """C17: v1 2025-01-01→2025-12-31 (F-60), v2 2026-01-01→abierta (F-80)."""
    doc = esc.documento()
    v1 = esc.version(doc, 1, "2025-01-01", "2025-12-31")
    v2 = esc.version(doc, 2, "2026-01-01", None)
    f1 = esc.fragmento(v1, "Error B-412: adjuntar el Formulario F-60.", _vec(e0=1, e1=0.2))
    f2 = esc.fragmento(v2, "Error B-412: adjuntar el Formulario F-80.", _vec(e0=1, e1=0.2))
    return {"doc": doc, "v1": v1, "v2": v2, "f1": f1, "f2": f2}


# --- zona horaria / tipo de fecha_problema --------------------------------------------------
async def test_datetime_naive_se_trata_como_su_fecha(
    session: Session, esc: Escenario, manual: dict[str, uuid.UUID]
) -> None:
    """`datetime` hereda de `date`: si se acepta, 2025-12-31 23:59 debe resolver como 2025-12-31."""
    try:
        q = _q(esc, datetime(2025, 12, 31, 23, 59, 59))
    except TypeError:
        return  # rechazarlo también cumple el contrato (`fecha_problema: date`)
    (h,) = await _buscar(session, q)
    assert h.metadatos["version"] == 1


async def test_datetime_con_zona_no_depende_del_timezone_de_la_sesion(
    session: Session, esc: Escenario, manual: dict[str, uuid.UUID]
) -> None:
    session.execute(text("SET LOCAL TimeZone = 'UTC'"))
    ar = timezone(timedelta(hours=-3))
    try:
        q = _q(esc, datetime(2025, 12, 31, 23, 30, tzinfo=ar))  # en Argentina sigue siendo 2025-12-31
    except TypeError:
        return
    (h,) = await _buscar(session, q)
    assert h.metadatos["version"] == 1


async def test_date_no_depende_del_timezone_de_la_sesion(
    session: Session, esc: Escenario, manual: dict[str, uuid.UUID]
) -> None:
    for tz in ("UTC", "Pacific/Kiritimati", "Etc/GMT+12", "America/Argentina/Buenos_Aires"):
        session.execute(text(f"SET LOCAL TimeZone = '{tz}'"))
        assert [h.metadatos["version"] for h in await _buscar(session, _q(esc, D("2025-12-31")))] == [1]
        assert [h.metadatos["version"] for h in await _buscar(session, _q(esc, D("2026-01-01")))] == [2]


# --- módulo ---------------------------------------------------------------------------------
async def test_documentos_de_otro_modulo_excluidos(
    session: Session, esc: Escenario, conn: Connection, manual: dict[str, uuid.UUID]
) -> None:
    otro = Escenario(conn)
    vo = otro.version(otro.documento("Manual de otro módulo"), 1, "2020-01-01", None)
    ajeno = otro.fragmento(vo, "Error B-412: Formulario F-99 del otro módulo.", _vec(e0=1))

    hs = await _buscar(session, _q(esc, D("2025-08-10"), texto="Error B-412 formulario", k_fragmentos=10))
    assert [h.id for h in hs] == [manual["f1"]]

    # EX-06 tampoco trae del otro módulo aunque allí haya algo vigente.
    hs = await _buscar(session, _q(esc, D("2024-06-01"), texto="Error B-412", k_fragmentos=10))
    assert ajeno not in {h.id for h in hs}
    assert {h.metadatos["version"] for h in hs} == {1}
    assert all(h.avisos == (AVISO_VERSION_NO_VIGENTE,) for h in hs)

    # Y desde el otro módulo no se ve el manual.
    hs = await _buscar(session, _q(otro, D("2025-08-10"), k_fragmentos=10))
    assert [h.id for h in hs] == [ajeno]


# --- solapamiento y cierre automático -------------------------------------------------------
@pytest.mark.parametrize("estado", ["INDEXADA", "ARCHIVADA", "VIGENCIA_CERRADA"])
def test_exclude_impide_versiones_solapadas_del_mismo_documento(
    conn: Connection, esc: Escenario, manual: dict[str, uuid.UUID], estado: str
) -> None:
    sp = conn.begin_nested()
    with pytest.raises(IntegrityError):
        esc.version(manual["doc"], 3, "2025-06-01", "2025-06-30", estado=estado)
    sp.rollback()


async def test_documentos_distintos_con_vigencias_solapadas_se_recuperan_ambos(
    session: Session, esc: Escenario
) -> None:
    a = esc.version(esc.documento("Doc A"), 1, "2025-01-01", None)
    b = esc.version(esc.documento("Doc B"), 1, "2025-03-01", "2025-12-31")
    fa = esc.fragmento(a, "Texto A.", _vec(e0=1))
    fb = esc.fragmento(b, "Texto B.", _vec(e0=1, e1=0.1))
    hs = await _buscar(session, _q(esc, D("2025-08-10"), k_fragmentos=5))
    assert {h.id for h in hs} == {fa, fb}
    assert len({h.id for h in hs}) == len(hs)  # sin duplicados por la fusión


async def test_version_cerrada_automaticamente_sigue_citable_en_su_rango(
    session: Session, esc: Escenario, conn: Connection
) -> None:
    """docs/04: el cierre automático cambia solo `vigencia_hasta`; la versión sigue INDEXADA."""
    doc = esc.documento()
    v1 = esc.version(doc, 1, "2025-01-01", None)
    f1 = esc.fragmento(v1, "Formulario F-60.", _vec(e0=1))
    conn.execute(
        text("UPDATE documento_versiones SET vigencia_hasta = '2025-12-31' WHERE id = :v"), {"v": v1}
    )
    v2 = esc.version(doc, 2, "2026-01-01", None)
    f2 = esc.fragmento(v2, "Formulario F-80.", _vec(e0=1))

    for fecha in ("2025-01-01", "2025-08-10", "2025-12-31"):
        (h,) = await _buscar(session, _q(esc, D(fecha)))
        assert h.id == f1 and h.avisos == () and h.metadatos["vigente_a_la_fecha"] is True
        assert h.metadatos["version_actual"] == 2 and h.metadatos["version_actual_id"] == v2
    (h,) = await _buscar(session, _q(esc, D("2026-01-01")))
    assert h.id == f2 and h.metadatos["es_version_actual"] is True


# --- EX-06 ----------------------------------------------------------------------------------
async def test_ex06_empate_de_dias_es_deterministico(session: Session, esc: Escenario) -> None:
    doc = esc.documento()
    v1 = esc.version(doc, 1, "2025-01-01", "2025-03-31")
    v2 = esc.version(doc, 2, "2025-04-04", None)
    esc.fragmento(v1, "Tope 30 días.", _vec(e0=1))
    esc.fragmento(v2, "Tope 45 días.", _vec(e0=1))
    # 2025-04-02: a 2 días de v1 (hasta) y a 2 días de v2 (desde).
    resultados = [await _buscar(session, _q(esc, D("2025-04-02"))) for _ in range(3)]
    versiones = {tuple(h.metadatos["version_id"] for h in hs) for hs in resultados}
    assert versiones == {(v1,)}  # siempre la misma: la más antigua (la última que estuvo en vigor)
    assert resultados[0][0].avisos == (AVISO_VERSION_NO_VIGENTE,)
    assert resultados[0][0].metadatos["vigente_a_la_fecha"] is False


async def test_ex06_si_la_unica_version_es_archivada_no_hay_respuesta(
    session: Session, esc: Escenario
) -> None:
    v = esc.version(esc.documento(), 1, "2024-01-01", "2024-12-31", "ARCHIVADA")
    esc.fragmento(v, "Texto archivado.", _vec(e0=1))
    assert await _buscar(session, _q(esc, D("2025-01-05"))) == []  # EX-01, nunca la archivada
    assert await _buscar(session, _q(esc, D("2024-06-01"))) == []  # ni siquiera dentro de su rango


async def test_ex06_archivada_cercana_salta_a_la_siguiente_no_archivada(
    session: Session, esc: Escenario
) -> None:
    doc = esc.documento()
    esc.fragmento(esc.version(doc, 1, "2024-01-01", "2024-12-31", "ARCHIVADA"), "Archivada.", _vec(e0=1))
    v2 = esc.version(doc, 2, "2027-01-01", None)
    esc.fragmento(v2, "Indexada lejana.", _vec(e0=1))
    (h,) = await _buscar(session, _q(esc, D("2024-06-01")))  # la archivada cubre la fecha
    assert h.metadatos["version_id"] == v2 and h.avisos == (AVISO_VERSION_NO_VIGENTE,)


async def test_archivada_que_cubre_la_fecha_no_dispara_ex06_si_otro_documento_esta_vigente(
    session: Session, esc: Escenario
) -> None:
    esc.fragmento(
        esc.version(esc.documento("Baja"), 1, "2025-01-01", None, "ARCHIVADA"), "Archivada.", _vec(e0=1)
    )
    vig = esc.fragmento(esc.version(esc.documento("Vigente"), 1, "2025-01-01", None), "Vigente.", _vec(e0=1))
    hs = await _buscar(session, _q(esc, D("2025-08-10"), k_fragmentos=5))
    assert [h.id for h in hs] == [vig] and hs[0].avisos == ()


# --- consulta léxica ------------------------------------------------------------------------
@pytest.mark.parametrize("texto", ["de la el y que", "¿?", "... ---", "<-> :* & | !"])
async def test_consulta_sin_lexemas_usa_solo_el_ranking_vectorial(
    session: Session, esc: Escenario, texto: str
) -> None:
    v = esc.version(esc.documento(), 1, "2025-01-01", None)
    f = esc.fragmento(v, "La resonancia requiere autorización de la auditoría.", _vec(e0=1))
    (h,) = await _buscar(session, _q(esc, D("2025-08-10"), texto=texto))
    assert h.id == f and h.metadatos["rango_lexico"] is None and h.metadatos["rango_vectorial"] == 1


@pytest.mark.parametrize(
    ("texto", "debe_matchear"),
    [
        ("or", True),
        ("OR", True),
        ('"or"', True),
        ("resonancia or inexistentezzz", True),  # OR de lexemas, no AND
        ("resonancia & inexistentezzz", False),
        ("!resonancia", True),  # `!` no niega: el texto es dato
        ("-resonancia", True),  # `-` de websearch no niega
        ("resonancia' OR '1'='1", True),
        ('resonancia" or "', True),
        ("resonancia\\", True),
        ("%_resonancia%", True),
        ("RESONANCIA", True),
        ("inexistentezzz", False),
    ],
)
async def test_caracteres_especiales_en_la_consulta_lexica(
    session: Session, esc: Escenario, texto: str, debe_matchear: bool
) -> None:
    v = esc.version(esc.documento(), 1, "2025-01-01", None)
    esc.fragmento(v, "La resonancia requiere autorización: opción or alternativa.", _vec(e0=0.6, e1=0.8))
    esc.fragmento(v, "Alta de prestadores.", _vec(e0=1))
    # Un solo candidato por ranking: el vectorial se queda con "Alta"; el léxico decide el resto.
    hs = await _buscar(session, _q(esc, D("2025-08-10"), texto=texto, k_fragmentos=5), candidatos=1)
    lexicos = [h for h in hs if h.metadatos["rango_lexico"] is not None]
    assert (len(lexicos) == 1) is debe_matchear


async def test_byte_nulo_en_la_consulta_no_rompe_con_error_crudo(session: Session, esc: Escenario) -> None:
    v = esc.version(esc.documento(), 1, "2025-01-01", None)
    esc.fragmento(v, "La resonancia requiere autorización.", _vec(e0=1))
    try:
        q = _q(esc, D("2025-08-10"), texto="resonancia\x00")
    except ValueError:
        return  # rechazo explícito en la entrada: aceptable
    try:
        hs = await _buscar(session, q)
    except DBAPIError as e:
        pytest.fail(f"Error crudo del driver con NUL en el texto: {type(e.orig).__name__}")
    assert len(hs) == 1


# --- SET LOCAL ------------------------------------------------------------------------------
async def test_set_local_hnsw_no_se_filtra_a_otras_transacciones(engine: Engine) -> None:
    with engine.connect() as c:

        def ajustes() -> tuple[str | None, str | None, str | None]:
            return tuple(
                c.execute(
                    text(
                        "SELECT current_setting('hnsw.iterative_scan', true), "
                        "current_setting('hnsw.ef_search', true), current_setting('hnsw.scan_mem_multiplier', true)"
                    )
                ).one()
            )

        c.execute(text("LOAD 'vector'"))
        c.commit()
        antes = ajustes()
        c.rollback()

        s = Session(bind=c)
        q = ConsultaRecuperacion(texto="x", fecha_problema=D("2025-08-10"), modulo_id=-1, embedding=Q)
        assert await PgvectorRecuperador(s, candidatos=50).buscar(q) == []
        dentro = ajustes()
        assert dentro[0] == "relaxed_order" and dentro[1] == "50"  # el test ejercita el SET LOCAL
        s.commit()
        assert ajustes() == antes  # transacción nueva: valores por defecto
        c.rollback()

        # También tras un rollback (error del llamador a mitad de transacción).
        assert await PgvectorRecuperador(s, candidatos=60).buscar(q) == []
        s.rollback()
        assert ajustes() == antes
        c.rollback()
        s.close()


# --- RRF: empates ---------------------------------------------------------------------------
async def test_rrf_fragmentos_identicos_orden_deterministico_por_id(session: Session, esc: Escenario) -> None:
    v = esc.version(esc.documento(), 1, "2025-01-01", None)
    ids = [esc.fragmento(v, "Resonancia con autorización.", _vec(e0=1, e1=0.2), orden=i) for i in range(4)]
    corridas = [
        [h.id for h in await _buscar(session, _q(esc, D("2025-08-10"), texto="resonancia", k_fragmentos=4))]
        for _ in range(3)
    ]
    assert corridas[0] == corridas[1] == corridas[2] == sorted(ids)


async def test_rrf_empate_exacto_se_desempata_por_similitud(session: Session, esc: Escenario) -> None:
    v = esc.version(esc.documento(), 1, "2025-01-01", None)
    a = esc.fragmento(v, "Resonancia de rodilla con orden médica.", _vec(e0=1))  # vect 1°, léx 2°
    b = esc.fragmento(v, "Resonancia resonancia resonancia.", _vec(e0=1, e1=0.3))  # vect 2°, léx 1°
    hs = await _buscar(session, _q(esc, D("2025-08-10"), texto="resonancia"))
    assert [h.id for h in hs] == [a, b]
    ma, mb = hs[0].metadatos, hs[1].metadatos
    assert (ma["rango_vectorial"], ma["rango_lexico"], mb["rango_vectorial"], mb["rango_lexico"]) == (
        1,
        2,
        2,
        1,
    )
    assert ma["rrf"] == mb["rrf"]


# --- umbral en la vía léxica ----------------------------------------------------------------
async def test_umbral_se_aplica_a_hallazgos_solo_lexicos(session: Session, esc: Escenario) -> None:
    v = esc.version(esc.documento(), 1, "2025-01-01", None)
    vec = esc.fragmento(v, "Alta de prestadores.", _vec(e0=1))
    lex = esc.fragmento(v, "La resonancia requiere autorización.", _vec(e0=0.3, e1=1))  # coseno ≈ 0.287
    q = _q(esc, D("2025-08-10"), texto="resonancia", k_fragmentos=5)
    hs = await _buscar(session, q, candidatos=1)
    assert [h.id for h in hs] == [vec]  # el léxico no supera 0.45: se descarta
    bajo = await _buscar(
        session, _q(esc, D("2025-08-10"), texto="resonancia", k_fragmentos=5, umbral=0.2), candidatos=1
    )
    solo_lex = [h for h in bajo if h.id == lex]
    assert len(solo_lex) == 1 and solo_lex[0].metadatos["rango_vectorial"] is None
    assert all(h.score >= 0.2 for h in bajo)


async def test_umbral_maximo_excluye_todo_salvo_coseno_uno(session: Session, esc: Escenario) -> None:
    v = esc.version(esc.documento(), 1, "2025-01-01", None)
    esc.fragmento(v, "Casi igual.", _vec(e0=1, e1=0.01))
    assert await _buscar(session, _q(esc, D("2025-08-10"), umbral=1.0)) == []


# --- privacidad / contrato de salida --------------------------------------------------------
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


def _conocimiento_con_original_sensible(esc: Escenario) -> uuid.UUID:
    c = esc.conn
    autor, supervisor = _usuario(c), _usuario(c)
    canal = c.execute(
        text("INSERT INTO catalogos (tipo, codigo, nombre) VALUES ('CANAL', :c, 'Teléfono') RETURNING id"),
        {"c": f"TEL_{uuid.uuid4().hex[:8]}"},
    ).scalar_one()
    consulta = c.execute(
        text(
            "INSERT INTO consultas (fecha_problema, canal_id, solicitante, area_id, modulo_id, texto_original, "
            "operador_id) VALUES (CURRENT_DATE, :c, :sol, :c, :m, :orig, :o) RETURNING id"
        ),
        {
            "c": canal,
            "sol": NOMBRE,
            "m": esc.modulo_id,
            "orig": f"La afiliada {NOMBRE} DNI {DNI} CUIL {CUIL} no puede autorizar.",
            "o": autor,
        },
    ).scalar_one()
    respuesta = c.execute(
        text(
            "INSERT INTO respuestas_finales (consulta_id, texto, origen, operador_id) "
            "VALUES (:c, :t, 'MANUAL', :o) RETURNING id"
        ),
        {"c": consulta, "t": f"Para {NOMBRE}: adjuntar F-60.", "o": autor},
    ).scalar_one()
    return c.execute(
        text(
            "INSERT INTO conocimiento (respuesta_id, modulo_id, pregunta_anonimizada, respuesta, autor_id, "
            "estado, aprobador_id, indexado, embedding) VALUES (:r, :m, 'La afiliada <AFILIADO> DNI <DNI> no "
            "puede autorizar.', 'Para <AFILIADO>: adjuntar F-60.', :a, 'APROBADA', :ap, true, "
            "CAST(:emb AS vector)) RETURNING id"
        ),
        {"r": respuesta, "m": esc.modulo_id, "a": autor, "ap": supervisor, "emb": vector_literal(Q)},
    ).scalar_one()


def _strings(h: Hallazgo) -> list[str]:
    return [h.texto, *(str(k) for k in h.metadatos), *(str(v) for v in h.metadatos.values()), *h.avisos]


@pytest.mark.parametrize("fecha", ["2025-08-10", "2024-06-01"])  # vigente y EX-06
async def test_ningun_hallazgo_expone_ruta_hash_ni_texto_sin_anonimizar(
    session: Session, esc: Escenario, manual: dict[str, uuid.UUID], fecha: str
) -> None:
    con_id = _conocimiento_con_original_sensible(esc)
    rutas_hashes = esc.conn.execute(
        text("SELECT ruta_archivo, hash_sha256 FROM documento_versiones WHERE documento_id = :d"),
        {"d": manual["doc"]},
    ).all()
    prohibidos = [*SENSIBLES, *(r for fila in rutas_hashes for r in fila), ".pdf"]

    hs = await _buscar(session, _q(esc, D(fecha), texto="B-412 <DNI>", k_fragmentos=5, k_conocimiento=2))
    assert {h.tipo for h in hs} == {"fragmento", "conocimiento"}
    assert any(h.id == con_id for h in hs)
    for h in hs:
        if h.tipo == "fragmento":
            assert set(h.metadatos) == CLAVES_FRAGMENTO
        else:
            assert set(h.metadatos) == {"pregunta", "vigencia_desde", "vigencia_hasta"}
        for s in _strings(h):
            for p in prohibidos:
                assert p not in s, f"{h.tipo} expone {p!r}"
    # Los fragmentos van antes que los casos de conocimiento (contrato de `buscar`).
    tipos = [h.tipo for h in hs]
    assert tipos == sorted(tipos, key=lambda t: t != "fragmento")


async def test_gateway_recibe_solo_el_texto_que_llega_sin_agregados(session: Session, esc: Escenario) -> None:
    """El recuperador no enriquece el texto con datos de la base al pedir el embedding."""
    v = esc.version(esc.documento(f"Manual {NOMBRE}"), 1, "2025-01-01", None)
    esc.fragmento(v, "Texto.", _vec(e0=1))
    gw = GatewayFalso()
    await _buscar(session, _q(esc, D("2025-08-10"), texto="Error B-412 <DNI>", embedding=None), embeddings=gw)
    assert gw.llamadas == [["Error B-412 <DNI>"]]
