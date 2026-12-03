"""Tests de la cola `trabajos` (T-13, ADR-005): encolado transaccional, `FOR UPDATE SKIP LOCKED`,
reintentos con backoff, devolución sin consumir intento y recuperación de trabajos colgados.

Los de base requieren `AIMA_TEST_DATABASE_URL` (nombre de base con "test"); sin ella se saltean.
Trabajan con datos confirmados (la cola se usa desde varias conexiones) y vacían `trabajos` antes y
después de cada test: usar solo contra una base de pruebas.
"""

import os
import uuid
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.workers import cola

VARIABLE_URL = "AIMA_TEST_DATABASE_URL"
RAIZ_BACKEND = Path(__file__).resolve().parents[1]
TIPO = "INGESTA_DOCUMENTO"


# ---------------------------------------------------------------------------- sin base
def test_backoff_exponencial() -> None:
    assert [cola.backoff_s(i) for i in (1, 2, 3)] == [60, 120, 240]
    assert cola.backoff_s(0) == 60


def test_max_intentos_es_3() -> None:
    assert cola.MAX_INTENTOS == 3


def test_encolar_rechaza_tipo_desconocido() -> None:
    with pytest.raises(ValueError):
        cola.encolar(None, "OTRO", uuid.uuid4())  # type: ignore[arg-type]


# ---------------------------------------------------------------------------- fixtures de base
@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get(VARIABLE_URL)
    if not url:
        pytest.skip(f"{VARIABLE_URL} no definida: se omiten los tests de cola con base")
    if "test" not in (make_url(url).database or ""):
        pytest.skip(f"{VARIABLE_URL} debe apuntar a una base de pruebas (nombre con 'test')")
    eng = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 — sin base disponible, se saltea
        eng.dispose()
        pytest.skip("La base de pruebas no responde: se omiten los tests de cola con base")

    from alembic import command
    from alembic.config import Config

    cfg = Config(str(RAIZ_BACKEND / "alembic.ini"))
    cfg.attributes["configurar_logging"] = False
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


@pytest.fixture
def sesiones(engine: Engine) -> Iterator[sessionmaker[Session]]:
    with engine.begin() as c:
        c.execute(text("DELETE FROM trabajos"))
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with engine.begin() as c:
        c.execute(text("DELETE FROM trabajos"))


def _insertar(engine: Engine, n: int = 1, tipo: str = TIPO, **valores: object) -> list[int]:
    ids = []
    with engine.begin() as c:
        for _ in range(n):
            columnas = {"tipo": tipo, "ref_id": uuid.uuid4(), **valores}
            nombres = ", ".join(columnas)
            parametros = ", ".join(f":{k}" for k in columnas)
            ids.append(
                c.scalar(
                    text(f"INSERT INTO trabajos ({nombres}) VALUES ({parametros}) RETURNING id"), columnas
                )
            )
    return ids


def _fila(engine: Engine, trabajo_id: int):
    with engine.connect() as c:
        return c.execute(
            text(
                "SELECT estado, intentos, ultimo_error, "
                "EXTRACT(EPOCH FROM (disponible_desde - now())) AS espera_s "
                "FROM trabajos WHERE id = :id"
            ),
            {"id": trabajo_id},
        ).one()


# ---------------------------------------------------------------------------- encolar
def test_encolar_sin_commit_queda_en_la_transaccion_del_llamador(engine, sesiones) -> None:
    ref = uuid.uuid4()
    with sesiones() as s:
        trabajo_id = cola.encolar(s, TIPO, ref)
        assert s.scalar(text("SELECT estado FROM trabajos WHERE id = :id"), {"id": trabajo_id}) == "PENDIENTE"
        s.rollback()
    with engine.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM trabajos WHERE ref_id = :r"), {"r": ref}) == 0


def test_encolar_es_idempotente_mientras_esta_pendiente(engine, sesiones) -> None:
    ref = uuid.uuid4()
    with sesiones.begin() as s:
        primero = cola.encolar(s, TIPO, ref)
        assert cola.encolar(s, TIPO, ref) == primero
    with sesiones.begin() as s:
        assert cola.encolar(s, TIPO, ref) == primero
        s.execute(text("UPDATE trabajos SET estado = 'OK' WHERE id = :id"), {"id": primero})
        assert cola.encolar(s, TIPO, ref) != primero  # terminado: se puede volver a encolar


# ---------------------------------------------------------------------------- tomar_siguiente
def test_skip_locked_dos_workers_no_toman_el_mismo_trabajo(engine, sesiones) -> None:
    ids = _insertar(engine, 2)
    s1, s2, s3 = sesiones(), sesiones(), sesiones()
    try:
        t1 = cola.tomar_siguiente(s1)  # lock sin confirmar
        t2 = cola.tomar_siguiente(s2)  # no espera: saltea la fila bloqueada
        t3 = cola.tomar_siguiente(s3)
        assert t1 is not None and t2 is not None
        assert {t1.id, t2.id} == set(ids)
        assert t3 is None
        assert t1.estado == "EN_PROCESO" and t1.intentos == 1
        s1.commit()
        s2.commit()
    finally:
        for s in (s1, s2, s3):
            s.rollback()
            s.close()
    assert {_fila(engine, i).estado for i in ids} == {"EN_PROCESO"}


def test_skip_locked_si_el_worker_aborta_el_trabajo_vuelve_a_estar_disponible(engine, sesiones) -> None:
    (trabajo_id,) = _insertar(engine)
    with sesiones() as s1:
        assert cola.tomar_siguiente(s1).id == trabajo_id
        s1.rollback()
    with sesiones.begin() as s2:
        assert cola.tomar_siguiente(s2).id == trabajo_id


def test_tomar_respeta_disponible_desde_tipos_y_orden(engine, sesiones) -> None:
    (futuro,) = _insertar(engine)
    with engine.begin() as c:
        c.execute(
            text("UPDATE trabajos SET disponible_desde = now() + interval '1 hour' WHERE id = :id"),
            {"id": futuro},
        )
        viejo = c.scalar(
            text(
                "INSERT INTO trabajos (tipo, ref_id, disponible_desde) "
                "VALUES ('INGESTA_DOCUMENTO', gen_random_uuid(), now() - interval '1 minute') RETURNING id"
            )
        )
        nuevo = c.scalar(
            text(
                "INSERT INTO trabajos (tipo, ref_id) VALUES ('INGESTA_DOCUMENTO', gen_random_uuid()) RETURNING id"
            )
        )
        otro_tipo = c.scalar(
            text(
                "INSERT INTO trabajos (tipo, ref_id, disponible_desde) "
                "VALUES ('DEPURACION', gen_random_uuid(), now() - interval '2 minute') RETURNING id"
            )
        )
    with sesiones.begin() as s:
        assert cola.tomar_siguiente(s, ()) is None
        assert cola.tomar_siguiente(s, (TIPO,)).id == viejo
        assert cola.tomar_siguiente(s, (TIPO,)).id == nuevo
        assert cola.tomar_siguiente(s, (TIPO,)) is None  # el futuro todavía no está disponible
        assert cola.tomar_siguiente(s).id == otro_tipo


# ---------------------------------------------------------------------------- reintentos y backoff
def _tomar(sesiones: sessionmaker[Session]) -> int:
    with sesiones.begin() as s:
        return cola.tomar_siguiente(s).id


def _disponible_ya(engine: Engine, trabajo_id: int) -> None:
    with engine.begin() as c:
        c.execute(text("UPDATE trabajos SET disponible_desde = now() WHERE id = :id"), {"id": trabajo_id})


def test_reintentos_con_backoff_hasta_error(engine, sesiones) -> None:
    (trabajo_id,) = _insertar(engine)
    esperas = []
    for intento in (1, 2):
        assert _tomar(sesiones) == trabajo_id
        with sesiones.begin() as s:
            assert cola.marcar_error(s, trabajo_id, "IA: IATimeout") is True
        fila = _fila(engine, trabajo_id)
        assert (fila.estado, fila.intentos, fila.ultimo_error) == ("PENDIENTE", intento, "IA: IATimeout")
        esperas.append(fila.espera_s)
        with sesiones.begin() as s:
            assert cola.tomar_siguiente(s) is None  # backoff: todavía no disponible
        _disponible_ya(engine, trabajo_id)
    assert 55 < esperas[0] <= 60 and 115 < esperas[1] <= 120
    assert _tomar(sesiones) == trabajo_id
    with sesiones.begin() as s:
        assert cola.marcar_error(s, trabajo_id, "IA: IATimeout") is False
    fila = _fila(engine, trabajo_id)
    assert (fila.estado, fila.intentos) == ("ERROR", 3)


def test_error_no_reintentable_va_directo_a_error_y_el_mensaje_se_recorta(engine, sesiones) -> None:
    (trabajo_id,) = _insertar(engine)
    _tomar(sesiones)
    with sesiones.begin() as s:
        assert cola.marcar_error(s, trabajo_id, "x" * 1000, reintentable=False) is False
    fila = _fila(engine, trabajo_id)
    assert fila.estado == "ERROR" and len(fila.ultimo_error) == cola.LARGO_MAX_ERROR


def test_marcar_error_de_trabajo_inexistente_falla(sesiones) -> None:
    with sesiones.begin() as s, pytest.raises(ValueError):
        cola.marcar_error(s, -1, "x")


def test_marcar_ok_limpia_el_error(engine, sesiones) -> None:
    (trabajo_id,) = _insertar(engine, ultimo_error="previo")
    _tomar(sesiones)
    with sesiones.begin() as s:
        cola.marcar_ok(s, trabajo_id)
    fila = _fila(engine, trabajo_id)
    assert (fila.estado, fila.ultimo_error) == ("OK", None)


def test_devolver_no_consume_intento(engine, sesiones) -> None:
    (trabajo_id,) = _insertar(engine)
    _tomar(sesiones)
    with sesiones.begin() as s:
        cola.devolver(s, trabajo_id, 60, "Servicio de IA suspendido.")
    fila = _fila(engine, trabajo_id)
    assert (fila.estado, fila.intentos) == ("PENDIENTE", 0)
    assert 55 < fila.espera_s <= 60


# ---------------------------------------------------------------------------- colgados
def test_recuperar_colgados_reencola_solo_los_vencidos(engine, sesiones) -> None:
    viejo, reciente = _insertar(engine, 2)
    _tomar(sesiones)
    _tomar(sesiones)
    with engine.begin() as c:
        c.execute(
            text("UPDATE trabajos SET modificado_en = now() - interval '1 hour' WHERE id = :id"),
            {"id": viejo},
        )
    with sesiones.begin() as s:
        assert cola.recuperar_colgados(s, timedelta(minutes=15)) == [viejo]
    assert (_fila(engine, viejo).estado, _fila(engine, viejo).intentos) == ("PENDIENTE", 1)
    assert _fila(engine, viejo).ultimo_error == cola.MENSAJE_RECUPERADO
    assert _fila(engine, reciente).estado == "EN_PROCESO"
    assert _tomar(sesiones) == viejo  # vuelve a tomarse y consume otro intento
    assert _fila(engine, viejo).intentos == 2


# ---------------------------------------------------------------------------- dueño del trabajo (lease)
def test_solo_el_duenio_puede_cerrar_el_trabajo(engine, sesiones) -> None:
    (trabajo_id,) = _insertar(engine)
    with sesiones.begin() as s:
        intentos = cola.tomar_siguiente(s).intentos
    with sesiones.begin() as s:
        assert cola.es_duenio(s, trabajo_id, intentos) is True
        assert cola.es_duenio(s, trabajo_id, intentos + 1) is False
        assert cola.latido(s, trabajo_id, intentos) is True
        assert cola.latido(s, trabajo_id, intentos + 1) is False
    for cerrar in (
        lambda s: cola.marcar_ok(s, trabajo_id, intentos=intentos + 1),
        lambda s: cola.marcar_error(s, trabajo_id, "x", intentos=intentos + 1),
        lambda s: cola.devolver(s, trabajo_id, 1, "x", intentos=intentos + 1),
    ):
        with sesiones.begin() as s, pytest.raises(cola.TrabajoAjeno):
            cerrar(s)
    assert _fila(engine, trabajo_id).estado == "EN_PROCESO"
    with sesiones.begin() as s:
        cola.marcar_ok(s, trabajo_id, intentos=intentos)
    assert _fila(engine, trabajo_id).estado == "OK"
    with sesiones.begin() as s, pytest.raises(cola.TrabajoAjeno):  # ya no está EN_PROCESO
        cola.marcar_ok(s, trabajo_id, intentos=intentos)


def test_lease_vencido_y_retomado_deja_sin_duenio_al_worker_anterior(engine, sesiones) -> None:
    (trabajo_id,) = _insertar(engine)
    with sesiones.begin() as s:
        intentos_a = cola.tomar_siguiente(s).intentos
    with engine.begin() as c:
        c.execute(
            text("UPDATE trabajos SET modificado_en = now() - interval '1 hour' WHERE id = :id"),
            {"id": trabajo_id},
        )
    with sesiones.begin() as s:
        cola.recuperar_colgados(s)
        intentos_b = cola.tomar_siguiente(s).intentos
    with sesiones.begin() as s:
        assert cola.es_duenio(s, trabajo_id, intentos_a) is False
        assert cola.es_duenio(s, trabajo_id, intentos_b) is True
