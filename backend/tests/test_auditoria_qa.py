"""QA de T-09 (auditoría + cableado de core): casos adversariales escritos por qa-pruebas.

- Sin base: validación del detalle (intentos de burlar la regla "sin datos personales"),
  mensajes sin el valor rechazado, router montado con require_perfil (401 sin sesión), /salud con
  circuito real abierto y lifespan.
- Con base (`AIMA_TEST_DATABASE_URL`, nombre con "test"): misma transacción con una acción de
  negocio simulada (tabla TEMP), commit intermedio, bordes de `listar`.

Los tests marcados `xfail(strict=True)` documentan huecos detectados (ver veredicto de QA): cuando
se corrijan, el xfail pasa a XPASS y falla, obligando a quitar la marca.
Todos los datos son ficticios.
"""

import asyncio
import logging
import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import Connection, Engine, create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app import gateway_ia
from app.core import salud
from app.core.db import get_db
from app.core.errors import AppError, registrar_manejadores
from app.modules.auditoria import router as modulo_router
from app.modules.auditoria import service
from app.modules.auditoria.acciones import Accion
from app.modules.auditoria.models import Auditoria
from app.modules.auditoria.schemas import FiltrosAuditoria, Paginacion
from app.modules.auditoria.service import AuditoriaInvalida, registrar, validar_detalle

VARIABLE_URL = "AIMA_TEST_DATABASE_URL"
ART = timezone(timedelta(hours=-3))


# ============================================================================ validación (sin base)
@pytest.mark.parametrize(
    ("detalle", "valor"),
    [
        ({"motivo": "30.111.222"}, "30.111.222"),
        ({"motivo": "30 111 222"}, "30 111 222"),
        ({"motivo": "20-30111222-7"}, "20-30111222-7"),
        ({"motivo": "maria(at)ejemplo.test"}, "maria(at)ejemplo.test"),
        ({"motivo": "381-4556677"}, "381-4556677"),
        ({"motivo": "381-455-6677"}, "381-455-6677"),
        ({"motivo": "(381)4556677"}, "(381)4556677"),
        ({"motivo": "３０１１１２２２"}, "３０１１１２２２"),
        ({"motivo": "٣٠١١١٢٢٢"}, "٣٠١١١٢٢٢"),
        ({"motivo": "123456-01"}, "123456-01"),
        ({"motivo": "3011122.2"}, "3011122.2"),
        ({"motivo": "2026-12-0330111222"}, "30111222"),
        ({"motivo": "30111222" + "00000000-0000-0000-0000-000000000000"}, "30111222"),
        ({"motivo": {"x": "30111222"}}, "30111222"),
        ({"motivo": [["30111222"]]}, "30111222"),
        ({"motivo": [{"x": "30111222"}]}, "30111222"),
        ({"motivo": ["OK"] * 21}, "OK"),
        ({"motivo": {"30111222"}}, "30111222"),
        ({"motivo": b"30111222"}, "30111222"),
        ({"cantidad": -30111222}, "30111222"),
        ({"cantidad": "30111222"}, "30111222"),
        ({"cantidad": float("nan")}, "nan"),
        ({"cantidad": float("inf")}, "inf"),
        ({"nombre": "X"}, "nombre"),
        ({1: "X"}, "1"),
    ],
)
def test_detalle_adversarial_rechazado_sin_eco_del_valor(detalle, valor, caplog):
    caplog.set_level(logging.DEBUG)
    with pytest.raises(AuditoriaInvalida) as exc:
        validar_detalle(detalle)
    if valor not in ("OK", "nombre", "1", "nan", "inf"):
        assert valor not in str(exc.value)
        assert valor not in caplog.text


def test_detalle_valores_bool_y_float_chicos_se_aceptan():
    assert validar_detalle({"campo": True, "cantidad": 1.5}) == {"campo": True, "cantidad": 1.5}


def test_registrar_no_loguea_el_valor_rechazado(caplog):
    from unittest.mock import MagicMock

    caplog.set_level(logging.DEBUG)
    for detalle in ({"motivo": "30.111.222"}, {"motivo": "maria@ejemplo.test"}):
        with pytest.raises(AuditoriaInvalida) as exc:
            registrar(MagicMock(), accion=Accion.ACCESO_DENEGADO, detalle=detalle)
        assert detalle["motivo"] not in str(exc.value)
        assert detalle["motivo"] not in repr(exc.value)
    assert "30.111.222" not in caplog.text and "ejemplo.test" not in caplog.text


def test_entidad_id_float_o_bool_rechazado():
    from unittest.mock import MagicMock

    for valor in (True, 30111222.0):
        with pytest.raises(AuditoriaInvalida):
            registrar(MagicMock(), accion=Accion.ACCESO_DENEGADO, entidad="consulta", entidad_id=valor)


# ---- huecos detectados: deberían rechazarse y hoy pasan --------------------------------------
def test_float_con_valor_de_dni_rechazado():
    with pytest.raises(AuditoriaInvalida):
        validar_detalle({"cantidad": 30111222.0})


@pytest.mark.parametrize("valor", ["30/111/222", "30:111:222", "30_111_222", "20_301_11222_7"])
def test_dni_con_separadores_permitidos_del_alfabeto_rechazado(valor):
    with pytest.raises(AuditoriaInvalida):
        validar_detalle({"motivo": valor})


def test_string_de_codigo_con_salto_de_linea_rechazado():
    with pytest.raises(AuditoriaInvalida):
        validar_detalle({"motivo": "OK\n"})


def test_entidad_con_salto_de_linea_rechazada():
    from unittest.mock import MagicMock

    with pytest.raises(AuditoriaInvalida):
        registrar(MagicMock(), accion=Accion.ACCESO_DENEGADO, entidad="consulta\n")


# ============================================================================ router (sin base)
def _app_auditoria() -> FastAPI:
    app = FastAPI()
    registrar_manejadores(app)
    app.include_router(modulo_router.router, prefix="/api/v1")
    return app


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"usuario": str(uuid.uuid4())},
        {"accion": "ACCESO_DENEGADO"},
        {"tamano": 1000},
        {"accion": "INVENTADA"},
        {"desde": "2026-12-03", "hasta": "2026-01-01"},
    ],
)
def test_router_montado_sin_sesion_siempre_401(params):
    # La dependencia del router corre antes que la validación de query: nunca filtra un 422.
    with TestClient(_app_auditoria(), raise_server_exceptions=False) as c:
        r = c.get("/api/v1/auditoria", params=params)
        assert r.status_code == 401
        for metodo in ("post", "put", "delete"):
            assert getattr(c, metodo)("/api/v1/auditoria").status_code in (401, 405)


def test_main_expone_auditoria_protegida(client):
    # T-08: montada con require_perfil("AUDITOR").
    assert client.get("/api/v1/auditoria").status_code == 401
    # /api/openapi.json está apagado por defecto (T-25, API_DOCS_HABILITADA): se lee el esquema en memoria.
    assert "/api/v1/auditoria" in client.app.openapi()["paths"]


def _app_con_auditor(sesion: Session) -> FastAPI:
    app = _app_auditoria()

    def _db() -> Iterator[Session]:
        yield sesion

    app.dependency_overrides[modulo_router.requerir_auditor] = lambda: None
    app.dependency_overrides[get_db] = _db
    return app


@pytest.mark.parametrize(
    "params",
    [
        {"tamano": 0},
        {"tamano": 101},
        {"pagina": 0},
        {"pagina": -1},
        {"usuario": "no-uuid"},
        {"desde": "ayer"},
    ],
)
def test_router_parametros_invalidos_son_422(params):
    from unittest.mock import MagicMock

    with TestClient(_app_con_auditor(MagicMock()), raise_server_exceptions=False) as c:
        r = c.get("/api/v1/auditoria", params=params)
    assert r.status_code == 422
    assert "error" in r.json()


def test_paginacion_fuera_de_rango_en_el_servicio():
    for kw in ({"tamano": 0}, {"tamano": 101}, {"pagina": 0}):
        with pytest.raises(ValidationError):
            Paginacion(**kw)
    assert Paginacion(tamano=100).tamano == 100


# ============================================================================ /salud y lifespan
@pytest.fixture
def _gateway_limpio():
    gateway_ia.establecer_gateway(None)
    yield
    gateway_ia.establecer_gateway(None)


def test_salud_ia_caida_via_ping_es_200_degradado(client, monkeypatch, _gateway_limpio):
    async def ping_caido():
        return False

    async def db_ok():
        return True

    monkeypatch.setattr(gateway_ia, "ping", ping_caido)
    monkeypatch.setattr(salud, "verificar_db", db_ok)
    r = client.get("/api/v1/salud")
    assert r.status_code == 200
    assert r.json() == {"estado": "degradado", "db": "ok", "ia": "error", "circuito": "cerrado"}


def test_salud_ping_que_lanza_es_200_degradado(client, monkeypatch, _gateway_limpio):
    async def ping_explota():
        raise httpx.ConnectError("sin conexión")

    async def db_ok():
        return True

    monkeypatch.setattr(gateway_ia, "ping", ping_explota)
    monkeypatch.setattr(salud, "verificar_db", db_ok)
    r = client.get("/api/v1/salud")
    assert r.status_code == 200 and r.json()["ia"] == "error"
    assert "conexi" not in r.text


def test_salud_db_caida_real_es_503(client, monkeypatch, _gateway_limpio):
    # DATABASE_URL de conftest apunta a un puerto cerrado: ping_db real devuelve False.
    async def ping_ok():
        return True

    monkeypatch.setattr(gateway_ia, "ping", ping_ok)
    r = client.get("/api/v1/salud")
    assert r.status_code == 503
    assert r.json() == {"estado": "degradado", "db": "error", "ia": "ok", "circuito": "cerrado"}


def _abrir_circuito() -> gateway_ia.GatewayIA:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("caído", request=request)

    gw = gateway_ia.GatewayIA(transport=httpx.MockTransport(handler), cb_fallos=3, cb_abierto_s=60)
    gateway_ia.establecer_gateway(gw)

    async def fallar() -> None:
        for _ in range(3):
            with pytest.raises(gateway_ia.IAError):
                await gw.embeddings(["texto anonimizado"])
        await gw.cerrar()

    asyncio.run(fallar())
    return gw


def test_salud_refleja_circuito_abierto_real(client, monkeypatch, _gateway_limpio):
    async def db_ok():
        return True

    async def ping_caido():
        return False

    _abrir_circuito()
    assert gateway_ia.estado_circuito() == "abierto"
    monkeypatch.setattr(salud, "verificar_db", db_ok)
    monkeypatch.setattr(gateway_ia, "ping", ping_caido)
    r = client.get("/api/v1/salud")
    assert r.status_code == 200
    assert r.json() == {"estado": "degradado", "db": "ok", "ia": "error", "circuito": "abierto"}


def test_salud_circuito_abierto_con_ollama_vivo_es_degradado(client, monkeypatch, _gateway_limpio):
    """Con Ollama respondiendo /api/tags pero el circuito abierto (p. ej. timeouts de generación),
    las sugerencias van a PENDIENTE_SUGERENCIA: /salud informa `degradado` con 200 (T-09, punto 7).
    """

    async def db_ok():
        return True

    async def ping_ok():
        return True

    _abrir_circuito()
    monkeypatch.setattr(salud, "verificar_db", db_ok)
    monkeypatch.setattr(gateway_ia, "ping", ping_ok)
    r = client.get("/api/v1/salud")
    assert r.status_code == 200
    assert r.json() == {"estado": "degradado", "db": "ok", "ia": "ok", "circuito": "abierto"}


def test_lifespan_llama_cerrar_gateway_una_vez_y_cierra_el_cliente(monkeypatch, _gateway_limpio):
    import app.main as modulo_main

    llamadas: list[str] = []
    original = modulo_main.cerrar_gateway

    async def espia():
        llamadas.append("cerrar")
        await original()

    monkeypatch.setattr(modulo_main, "cerrar_gateway", espia)
    with TestClient(modulo_main.app) as c:
        gw = gateway_ia.obtener_gateway()
        assert llamadas == []
        c.get("/api/v1/salud")
    assert llamadas == ["cerrar"]
    assert gw._clientes == {} or len(gw._clientes) == 0
    # La instancia del proceso se descarta: un nuevo arranque construye un gateway limpio.
    assert gateway_ia.client._gateway is None


# ============================================================================ con base
@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get(VARIABLE_URL)
    if not url:
        pytest.skip(f"{VARIABLE_URL} no definida")
    if "test" not in (make_url(url).database or ""):
        pytest.skip(f"{VARIABLE_URL} debe apuntar a una base de pruebas")
    eng = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    try:
        with eng.connect() as c:
            c.execute(text("SELECT 1"))
            if c.scalar(text("SELECT to_regclass('auditoria')")) is None:
                pytest.skip("Esquema no migrado (correr test_auditoria.py antes)")
    except Exception:  # noqa: BLE001
        eng.dispose()
        pytest.skip("La base de pruebas no responde")
    yield eng
    eng.dispose()


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as c:
        trans = c.begin()
        c.execute(text("CREATE TEMP TABLE accion_negocio (id uuid PRIMARY KEY)"))
        try:
            yield c
        finally:
            trans.rollback()


@pytest.fixture
def sesion(conn: Connection) -> Iterator[Session]:
    s = Session(bind=conn, join_transaction_mode="create_savepoint", autoflush=False)
    try:
        yield s
    finally:
        s.close()


def _accion(sesion: Session, ident: uuid.UUID) -> None:
    sesion.execute(text("INSERT INTO accion_negocio (id) VALUES (:i)"), {"i": ident})


def _hay_accion(conn: Connection, ident: uuid.UUID) -> bool:
    return bool(conn.scalar(text("SELECT count(*) FROM accion_negocio WHERE id = :i"), {"i": ident}))


def _auditorias(conn: Connection, usuario: uuid.UUID) -> int:
    return conn.scalar(select(func.count()).select_from(Auditoria).where(Auditoria.usuario_id == usuario))


def _servicio_de_negocio(sesion: Session, ident: uuid.UUID, usuario: uuid.UUID, falla: bool) -> None:
    """Patrón esperado en los services: acción + auditoría + commit; excepción → rollback."""
    try:
        _accion(sesion, ident)
        registrar(
            sesion, accion=Accion.ACCESO_DENEGADO, usuario_id=usuario, entidad="consulta", entidad_id=ident
        )
        if falla:
            raise RuntimeError("falla posterior a la auditoría")
        sesion.commit()
    except Exception:
        sesion.rollback()
        raise


def test_excepcion_tras_registrar_revierte_accion_y_auditoria(conn, sesion):
    ident, usuario = uuid.uuid4(), uuid.uuid4()
    with pytest.raises(RuntimeError):
        _servicio_de_negocio(sesion, ident, usuario, falla=True)
    assert not _hay_accion(conn, ident)
    assert _auditorias(conn, usuario) == 0


def test_commit_deja_accion_y_auditoria(conn, sesion):
    ident, usuario = uuid.uuid4(), uuid.uuid4()
    _servicio_de_negocio(sesion, ident, usuario, falla=False)
    assert _hay_accion(conn, ident)
    assert _auditorias(conn, usuario) == 1


def test_detalle_invalido_despues_de_la_accion_obliga_rollback(conn, sesion):
    ident, usuario = uuid.uuid4(), uuid.uuid4()
    with pytest.raises(AuditoriaInvalida):
        try:
            _accion(sesion, ident)
            registrar(
                sesion, accion=Accion.ACCESO_DENEGADO, usuario_id=usuario, detalle={"motivo": "30.111.222"}
            )
            sesion.commit()
        except Exception:
            sesion.rollback()
            raise
    assert not _hay_accion(conn, ident)
    assert _auditorias(conn, usuario) == 0


def test_commit_intermedio_consolida_solo_lo_anterior(conn, sesion):
    """Documenta: un commit en el medio cierra la unidad; lo posterior se revierte por separado."""
    a1, a2, usuario = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    _accion(sesion, a1)
    registrar(sesion, accion=Accion.ACCESO_DENEGADO, usuario_id=usuario, entidad_id=a1)
    sesion.commit()
    _accion(sesion, a2)
    registrar(sesion, accion=Accion.ACCESO_DENEGADO, usuario_id=usuario, entidad_id=a2)
    sesion.rollback()
    assert _hay_accion(conn, a1) and not _hay_accion(conn, a2)
    ids = conn.scalars(select(Auditoria.entidad_id).where(Auditoria.usuario_id == usuario)).all()
    assert ids == [str(a1)]


def test_rollback_real_sin_transaccion_externa(engine):
    """Sin SAVEPOINT de por medio: Session normal, rollback real; otra conexión no ve nada."""
    usuario = uuid.uuid4()
    with Session(engine) as s:
        registrar(s, accion=Accion.LOGIN_SERVICIO_NO_DISPONIBLE, usuario_id=usuario)
        with engine.connect() as otra:
            assert _auditorias(otra, usuario) == 0  # aislamiento: sin commit no es visible afuera
        s.rollback()
    with engine.connect() as otra:
        assert _auditorias(otra, usuario) == 0


def test_listar_bordes_exactos_y_zona_horaria(sesion):
    usuario = uuid.uuid4()
    t = datetime(2026, 11, 10, 15, 0, 0, tzinfo=UTC)  # 12:00 en ART
    for delta in (-1, 0, 1):
        sesion.add(
            Auditoria(
                usuario_id=usuario,
                accion=Accion.ACCESO_DENEGADO.value,
                fecha_hora=t + timedelta(microseconds=delta),
            )
        )
    sesion.flush()

    def total(**kw) -> int:
        return service.listar(sesion, FiltrosAuditoria(usuario=usuario, **kw), Paginacion()).total

    assert total(desde=t, hasta=t) == 1  # ambos bordes inclusivos
    assert total(desde=t) == 2
    assert total(hasta=t) == 2
    # Naive = hora de Argentina: 12:00 ART == 15:00 UTC.
    assert total(desde=datetime(2026, 11, 10, 12, 0), hasta=datetime(2026, 11, 10, 12, 0)) == 1
    assert total(desde=t.astimezone(ART), hasta=t.astimezone(ART)) == 1
    # Igualdad desde == hasta no es error.
    assert total(desde=t + timedelta(days=1), hasta=t + timedelta(days=1)) == 0


def test_listar_desde_mayor_que_hasta_con_zonas_distintas(sesion):
    # 10:00 UTC (= 07:00 ART) vs 08:00 naive (= 11:00 UTC): desde < hasta, no es error.
    service.listar(
        sesion,
        FiltrosAuditoria(desde=datetime(2026, 11, 10, 10, 0, tzinfo=UTC), hasta=datetime(2026, 11, 10, 8, 0)),
        Paginacion(),
    )
    with pytest.raises(AppError) as exc:
        service.listar(
            sesion,
            FiltrosAuditoria(
                desde=datetime(2026, 11, 10, 12, 0, tzinfo=UTC), hasta=datetime(2026, 11, 10, 8, 0)
            ),
            Paginacion(),
        )
    assert exc.value.status_code == 422


def test_listar_pagina_mas_alla_del_total_vacia(sesion):
    usuario = uuid.uuid4()
    registrar(sesion, accion=Accion.ACCESO_DENEGADO, usuario_id=usuario)
    p = service.listar(sesion, FiltrosAuditoria(usuario=usuario), Paginacion(pagina=99, tamano=10))
    assert p.total == 1 and p.items == []


def test_router_desde_mayor_que_hasta_422_y_fecha_sola(sesion):
    usuario = uuid.uuid4()
    sesion.add(
        Auditoria(
            usuario_id=usuario,
            accion=Accion.ACCESO_DENEGADO.value,
            fecha_hora=datetime(2026, 12, 3, 15, 0, tzinfo=UTC),
        )
    )
    sesion.flush()
    with TestClient(_app_con_auditor(sesion), raise_server_exceptions=False) as c:
        r = c.get("/api/v1/auditoria", params={"desde": "2026-12-03", "hasta": "2026-01-01"})
        assert r.status_code == 422 and r.json()["error"]["campo"] == "hasta"
        # Fecha sola (T-09, punto 6): hasta=2026-12-03 incluye todo ese día (hora Argentina).
        r = c.get("/api/v1/auditoria", params={"usuario": str(usuario), "hasta": "2026-12-03"})
        assert r.status_code == 200 and r.json()["total"] == 1
        r = c.get("/api/v1/auditoria", params={"usuario": str(usuario), "hasta": "2026-12-02"})
        assert r.status_code == 200 and r.json()["total"] == 0
        r = c.get("/api/v1/auditoria", params={"usuario": str(usuario), "desde": "2026-12-03"})
        assert r.json()["total"] == 1
