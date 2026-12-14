"""Tests de T-08 (HU-01, CP-10, EX-04): login delegado, sesión, `require_perfil` y `/sesion/yo`.

- Sin base: adaptador HTTP del login institucional (httpx `MockTransport` y un socket real que no
  responde, para el timeout), firma de la cookie, CSRF, `require_perfil` mal configurado.
- Con base (`AIMA_TEST_DATABASE_URL`, nombre con "test"; si no, se saltean): flujos completos por
  HTTP con el cliente de login simulado y un reloj inyectable. Cada test corre en una transacción
  externa que se revierte; la sesión usa SAVEPOINTs.
Todos los usuarios y contraseñas son ficticios.
"""

import logging
import os
import socket
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Annotated

import httpx
import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import registrar_manejadores
from app.core.logging import RequestIdMiddleware
from app.modules.auditoria.router import router as auditoria_router
from app.modules.documentacion.router import router as documentacion_router
from app.modules.seguridad import cookie, deps, service
from app.modules.seguridad.login_client import (
    HttpLoginInstitucionalClient,
    IdentidadExterna,
    LoginNoDisponible,
    get_login_client,
)
from app.modules.seguridad.router import router as sesion_router
from app.modules.seguridad.schemas import UsuarioAutenticado

VARIABLE_URL = "AIMA_TEST_DATABASE_URL"
RAIZ_BACKEND = Path(__file__).resolve().parents[1]
BASE_URL = "https://testserver"  # https: el cliente de pruebas solo reenvía cookies Secure por https
CSRF = {"X-Requested-With": "XMLHttpRequest"}
PASSWORD = "Clave-Ficticia-T08-zq81"
MENSAJE_EX04 = "El sistema de ingreso institucional no responde. Intentá en unos minutos."
MENSAJE_NO_HABILITADO = "Tu usuario no está habilitado en AIMA. Pedile acceso al administrador."
T0 = datetime(2026, 12, 3, 13, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _estado_login_limpio():
    service.ESTADO_LOGIN.reiniciar()
    yield
    service.ESTADO_LOGIN.reiniciar()


# ============================================================================ sin base: adaptador HTTP
def _cliente_http(manejador) -> HttpLoginInstitucionalClient:
    return HttpLoginInstitucionalClient("http://login.test", 1.0, transport=httpx.MockTransport(manejador))


def test_autenticar_ok_envia_credenciales_al_contrato_de_docs05():
    recibido: list[httpx.Request] = []

    def manejador(request: httpx.Request) -> httpx.Response:
        recibido.append(request)
        return httpx.Response(
            200, json={"id_login": "operador1", "nombre": "Operador Uno", "rol": "OPERADOR"}
        )

    identidad = _cliente_http(manejador).autenticar("operador1", PASSWORD)
    assert identidad == IdentidadExterna("operador1", "Operador Uno", "OPERADOR")
    (req,) = recibido
    assert (req.method, req.url.path) == ("POST", "/auth/login")
    assert req.read() == b'{"usuario":"operador1","password":"' + PASSWORD.encode() + b'"}'


@pytest.mark.parametrize("status", [401, 403])
def test_autenticar_credenciales_invalidas_devuelve_none(status):
    assert _cliente_http(lambda r: httpx.Response(status)).autenticar("x", PASSWORD) is None


@pytest.mark.parametrize(
    ("respuesta", "motivo"),
    [
        (httpx.Response(503), "ERROR_SERVIDOR"),
        (httpx.Response(500, text="Traceback ..."), "ERROR_SERVIDOR"),
        (httpx.Response(200, text="no es json"), "RESPUESTA_INVALIDA"),
        (httpx.Response(200, json=["lista"]), "RESPUESTA_INVALIDA"),
        (httpx.Response(200, json={"id_login": "", "nombre": "X"}), "RESPUESTA_INVALIDA"),
        (httpx.Response(200, json={"id_login": "x" * 101, "nombre": "X"}), "RESPUESTA_INVALIDA"),
        (httpx.Response(302, headers={"location": "http://otro.test/"}), "RESPUESTA_INVALIDA"),
        (httpx.Response(422), "RESPUESTA_INVALIDA"),
    ],
)
def test_autenticar_fallas_del_servicio_son_login_no_disponible(respuesta, motivo):
    with pytest.raises(LoginNoDisponible) as exc:
        _cliente_http(lambda r: respuesta).autenticar("operador1", PASSWORD)
    assert exc.value.motivo == motivo
    assert PASSWORD not in str(exc.value) and "operador1" not in str(exc.value)


@pytest.mark.parametrize(
    ("error", "motivo"),
    [
        (httpx.ReadTimeout("lento"), "TIMEOUT"),
        (httpx.ConnectTimeout("lento"), "TIMEOUT"),
        (httpx.ConnectError("rechazada"), "ERROR_CONEXION"),
    ],
)
def test_autenticar_timeout_o_conexion_son_login_no_disponible(error, motivo):
    def manejador(request: httpx.Request) -> httpx.Response:
        raise error

    with pytest.raises(LoginNoDisponible) as exc:
        _cliente_http(manejador).autenticar("operador1", PASSWORD)
    assert exc.value.motivo == motivo
    assert exc.value.__cause__ is None and exc.value.__suppress_context__


def test_timeout_real_contra_un_servidor_que_no_responde():
    # El socket acepta la conexión (backlog) pero nunca contesta: el timeout corto tiene que cortar.
    servidor = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    servidor.bind(("127.0.0.1", 0))
    servidor.listen(1)
    try:
        puerto = servidor.getsockname()[1]
        cliente = HttpLoginInstitucionalClient(f"http://127.0.0.1:{puerto}", 0.3)
        inicio = datetime.now(UTC)
        with pytest.raises(LoginNoDisponible) as exc:
            cliente.autenticar("operador1", PASSWORD)
        assert exc.value.motivo == "TIMEOUT"
        assert datetime.now(UTC) - inicio < timedelta(seconds=3)
    finally:
        servidor.close()


@pytest.mark.parametrize(
    ("respuesta", "esperado"),
    [
        (httpx.Response(200, json={"activo": True}), True),
        (httpx.Response(200, json={"activo": False}), False),
        (httpx.Response(404), False),
    ],
)
def test_esta_activo(respuesta, esperado):
    rutas: list[str] = []

    def manejador(request: httpx.Request) -> httpx.Response:
        rutas.append(request.url.raw_path.decode())
        return respuesta

    assert _cliente_http(manejador).esta_activo("operador/1") is esperado
    assert rutas == ["/auth/usuarios/operador%2F1/estado"]


@pytest.mark.parametrize(
    "respuesta", [httpx.Response(503), httpx.Response(200, json={"activo": "si"}), httpx.Response(401)]
)
def test_esta_activo_respuesta_invalida_es_login_no_disponible(respuesta):
    with pytest.raises(LoginNoDisponible):
        _cliente_http(lambda r: respuesta).esta_activo("operador1")


def test_get_login_client_usa_la_configuracion(monkeypatch):
    monkeypatch.setenv("LOGIN_API_URL", "http://login.interno:9000/")
    cliente = get_login_client()
    assert isinstance(cliente, HttpLoginInstitucionalClient)
    assert cliente._base_url == "http://login.interno:9000"


# ============================================================================ sin base: cookie y deps
def _datos(**cambios) -> cookie.DatosSesion:
    t = int(T0.timestamp())
    base = cookie.DatosSesion(uuid.uuid4(), "operador1", cookie.nuevo_sid(), t, t, t)
    return base.con(**cambios)


def test_cookie_firmada_ida_y_vuelta():
    datos = _datos()
    assert cookie.leer(cookie.firmar(datos)) == datos


def test_cookie_alterada_o_de_otra_clave_no_se_acepta(monkeypatch):
    valor = cookie.firmar(_datos())
    carga, firma = valor.rsplit(".", 1)
    otro = "A" if firma[0] != "A" else "B"
    assert cookie.leer(f"{carga}.{otro}{firma[1:]}") is None
    assert cookie.leer(valor[:-2]) is None
    assert cookie.leer("") is None and cookie.leer(None) is None
    assert cookie.leer("x" * 5000) is None
    # Misma carga firmada con otra SECRET_KEY.
    from app.core.config import get_settings

    monkeypatch.setenv("SECRET_KEY", "otra-clave-de-test-" + "y" * 40)
    get_settings.cache_clear()
    falsificada = cookie.firmar(_datos())
    monkeypatch.setenv("SECRET_KEY", "test-" + "x" * 40)
    get_settings.cache_clear()
    assert cookie.leer(falsificada) is None


def test_cookie_no_contiene_el_perfil_ni_la_contrasena():
    _, contenido = cookie._serializador().loads_unsafe(cookie.firmar(_datos()))
    assert set(contenido) == {"u", "l", "s", "i", "a", "r"}


def test_require_perfil_con_codigos_invalidos_falla_al_definir():
    with pytest.raises(ValueError):
        deps.require_perfil()
    with pytest.raises(ValueError):
        deps.require_perfil("SUPERUSUARIO")


def test_menu_cubre_los_cinco_perfiles_de_docs04():
    from app.scripts.seed_datos import PERFILES

    assert set(service.MENU_POR_PERFIL) == {codigo for codigo, _ in PERFILES}


class LoginFalso:
    """Simula el login institucional. `modo`: "ok", "caido" o "timeout"."""

    def __init__(self) -> None:
        self.cuentas: dict[str, str] = {}
        self.inactivos: set[str] = set()
        self.modo = "ok"
        self.llamadas_activo: list[str] = []

    def _fallar(self) -> None:
        if self.modo == "caido":
            raise LoginNoDisponible("ERROR_SERVIDOR")
        if self.modo == "timeout":
            raise LoginNoDisponible("TIMEOUT")

    def autenticar(self, usuario: str, password: str) -> IdentidadExterna | None:
        self._fallar()
        if self.cuentas.get(usuario) != password:
            return None
        return IdentidadExterna(usuario, f"Nombre de {usuario}", "IGNORADO")

    def esta_activo(self, id_login: str) -> bool:
        self.llamadas_activo.append(id_login)
        self._fallar()
        return id_login in self.cuentas and id_login not in self.inactivos


def _app_sin_base(login: LoginFalso) -> FastAPI:
    app = FastAPI()
    registrar_manejadores(app)
    app.include_router(sesion_router, prefix="/api/v1")
    app.dependency_overrides[get_login_client] = lambda: login
    app.dependency_overrides[get_db] = lambda: None
    return app


def test_post_sesion_sin_cabecera_csrf_es_403_y_no_llama_al_login():
    login = LoginFalso()
    login.modo = "caido"  # si se llamara, daría 503
    with TestClient(_app_sin_base(login), base_url=BASE_URL, raise_server_exceptions=False) as c:
        r = c.post("/api/v1/sesion", json={"usuario": "operador1", "password": PASSWORD})
    assert r.status_code == 403
    assert r.json()["error"]["codigo"] == "CSRF_INVALIDO"


def test_post_sesion_cuerpo_invalido_no_devuelve_la_contrasena():
    with TestClient(_app_sin_base(LoginFalso()), base_url=BASE_URL, raise_server_exceptions=False) as c:
        r = c.post("/api/v1/sesion", json={"usuario": "", "password": PASSWORD}, headers=CSRF)
        assert r.status_code == 422
        assert PASSWORD not in r.text
        r = c.post(
            "/api/v1/sesion", json={"usuario": "a", "password": PASSWORD, "rol": "ADMIN"}, headers=CSRF
        )
        assert r.status_code == 422
        assert PASSWORD not in r.text


def test_sesion_yo_sin_cookie_es_401():
    with TestClient(_app_sin_base(LoginFalso()), base_url=BASE_URL, raise_server_exceptions=False) as c:
        r = c.get("/api/v1/sesion/yo")
    assert r.status_code == 401
    assert r.json()["error"] == {
        "codigo": "NO_AUTENTICADO",
        "mensaje": "Tenés que iniciar sesión para continuar.",
        "campo": None,
    }


def test_settings_de_sesion_por_defecto():
    from app.core.config import get_settings

    s = get_settings()
    assert (s.sesion_inactividad_min, s.sesion_revalidacion_min, s.sesion_cookie_secure) == (30, 15, True)
    assert s.login_timeout_s <= 5


# ============================================================================ con base
@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get(VARIABLE_URL)
    if not url:
        pytest.skip(f"{VARIABLE_URL} no definida: se omiten los tests de seguridad con base")
    if "test" not in (make_url(url).database or ""):
        pytest.skip(f"{VARIABLE_URL} debe apuntar a una base de pruebas (nombre con 'test')")
    eng = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 — sin base disponible, se saltea
        eng.dispose()
        pytest.skip("La base de pruebas no responde: se omiten los tests de seguridad con base")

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
def conn(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as c:
        trans = c.begin()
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


class Reloj:
    def __init__(self) -> None:
        self.ahora = T0

    def __call__(self) -> datetime:
        return self.ahora

    def avanzar(self, minutos: float) -> None:
        self.ahora += timedelta(minutes=minutos)


def _perfil(conn: Connection, codigo: str) -> int:
    existente = conn.scalar(text("SELECT id FROM perfiles WHERE codigo = :c"), {"c": codigo})
    if existente is not None:
        return existente
    return conn.scalar(
        text("INSERT INTO perfiles (codigo, nombre) VALUES (:c, :n) RETURNING id"),
        {"c": codigo, "n": codigo.capitalize()},
    )


def _crear_usuario(conn: Connection, login: LoginFalso, codigo: str, activo: bool = True) -> SimpleNamespace:
    id_login = f"t08_{codigo.lower()}_{uuid.uuid4().hex[:6]}"
    usuario_id = conn.scalar(
        text(
            "INSERT INTO usuarios (id_login, nombre, perfil_id, activo) "
            "VALUES (:l, :n, :p, :a) RETURNING id"
        ),
        {"l": id_login, "n": f"Usuario ficticio {codigo}", "p": _perfil(conn, codigo), "a": activo},
    )
    login.cuentas[id_login] = PASSWORD
    return SimpleNamespace(id=usuario_id, login=id_login, perfil=codigo)


def _id_auditoria_max(conn: Connection) -> int:
    return conn.scalar(text("SELECT coalesce(max(id), 0) FROM auditoria"))


def _auditorias(conn: Connection, desde_id: int) -> list:
    return conn.execute(
        text(
            "SELECT accion, usuario_id, entidad, entidad_id, valor_nuevo, valor_anterior, ip::text AS ip "
            "FROM auditoria WHERE id > :d ORDER BY id"
        ),
        {"d": desde_id},
    ).all()


prueba_router = APIRouter(prefix="/prueba")


@prueba_router.get("/supervisor")
def _solo_supervisor(
    usuario: Annotated[UsuarioAutenticado, Depends(deps.require_perfil("SUPERVISOR"))],
) -> dict:
    return {"usuario_id": str(usuario.usuario_id), "perfil": usuario.perfil_codigo}


@prueba_router.post("/supervisor")
def _escritura_supervisor(
    usuario: Annotated[UsuarioAutenticado, Depends(deps.require_perfil("SUPERVISOR", "REFERENTE"))],
) -> dict:
    return {"ok": True}


@pytest.fixture
def entorno(sesion: Session, conn: Connection) -> Iterator[SimpleNamespace]:
    login, reloj = LoginFalso(), Reloj()
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    registrar_manejadores(app)
    for r in (sesion_router, documentacion_router, auditoria_router, prueba_router):
        app.include_router(r, prefix="/api/v1")

    def _db() -> Iterator[Session]:
        yield sesion

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_login_client] = lambda: login
    app.dependency_overrides[deps.get_reloj] = lambda: reloj
    with TestClient(app, base_url=BASE_URL, raise_server_exceptions=False) as c:
        yield SimpleNamespace(c=c, login=login, reloj=reloj, conn=conn, sesion=sesion)


def _ingresar(e: SimpleNamespace, usuario: SimpleNamespace) -> httpx.Response:
    r = e.c.post("/api/v1/sesion", json={"usuario": usuario.login, "password": PASSWORD}, headers=CSRF)
    assert r.status_code == 200, r.text
    return r


def _set_cookie(r: httpx.Response) -> str:
    (valor,) = [v for v in r.headers.get_list("set-cookie") if v.startswith(cookie.NOMBRE_COOKIE + "=")]
    return valor


# ---------------------------------------------------------------------------- login
def test_login_correcto_cookie_con_flags_y_login_ok(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    desde = _id_auditoria_max(e.conn)
    r = _ingresar(e, u)

    assert r.json() == {
        "usuario": {"id": str(u.id), "nombre": "Usuario ficticio OPERADOR", "login": u.login},
        "perfil": {"codigo": "OPERADOR", "nombre": "Operador"},
        "menu": ["consultas", "nueva_consulta"],
        "pendientes": {},
    }
    sc = _set_cookie(r)
    partes = {p.strip().split("=")[0].lower() for p in sc.split(";")}
    assert {"httponly", "secure", "samesite", "path", "max-age"} <= partes
    assert "samesite=strict" in sc.lower()
    assert "max-age=1800" in sc.lower()
    assert "path=/" in sc.lower()

    (fila,) = _auditorias(e.conn, desde)
    assert (fila.accion, fila.usuario_id, fila.entidad, fila.entidad_id) == (
        "LOGIN_OK",
        u.id,
        "usuario",
        str(u.id),
    )
    assert fila.valor_nuevo == {"perfil": "OPERADOR"}
    ultimo = e.conn.scalar(text("SELECT ultimo_ingreso FROM usuarios WHERE id = :u"), {"u": u.id})
    assert ultimo == T0

    # La cookie sirve para /sesion/yo y no lleva el nombre ni el perfil.
    assert e.c.get("/api/v1/sesion/yo").status_code == 200
    assert "OPERADOR" not in sc and "ficticio" not in sc


def test_cookie_secure_configurable_para_dev(entorno, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("SESION_COOKIE_SECURE", "false")
    get_settings.cache_clear()
    u = _crear_usuario(entorno.conn, entorno.login, "OPERADOR")
    sc = _set_cookie(_ingresar(entorno, u)).lower()
    assert "secure" not in sc and "httponly" in sc and "samesite=strict" in sc


def test_credenciales_invalidas_401_y_login_fallido_sin_usuario_tipeado(entorno, caplog):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    desde = _id_auditoria_max(e.conn)
    tipeado = "usuario_tipeado_t08_xq"
    caplog.set_level(logging.DEBUG)
    for usuario, password in ((u.login, "Otra-Clave-Ficticia-99"), (tipeado, PASSWORD)):
        r = e.c.post("/api/v1/sesion", json={"usuario": usuario, "password": password}, headers=CSRF)
        assert r.status_code == 401
        assert r.json()["error"]["codigo"] == "CREDENCIALES_INVALIDAS"
        assert r.json()["error"]["mensaje"] == "Usuario o contraseña incorrectos."
        assert "set-cookie" not in r.headers
    filas = _auditorias(e.conn, desde)
    assert [(f.accion, f.usuario_id, f.valor_nuevo) for f in filas] == [
        ("LOGIN_FALLIDO", None, {"motivo_codigo": "CREDENCIALES_INVALIDAS"})
    ] * 2
    volcado = repr(filas)
    for secreto in (tipeado, u.login, PASSWORD, "Otra-Clave-Ficticia-99"):
        assert secreto not in volcado
        assert secreto not in caplog.text


def test_no_habilitado_en_aima_403_sin_crear_usuario(entorno):
    e = entorno
    e.login.cuentas["t08_externo_sin_alta"] = PASSWORD
    desde = _id_auditoria_max(e.conn)
    r = e.c.post(
        "/api/v1/sesion", json={"usuario": "t08_externo_sin_alta", "password": PASSWORD}, headers=CSRF
    )
    assert r.status_code == 403
    assert r.json()["error"] == {"codigo": "NO_HABILITADO", "mensaje": MENSAJE_NO_HABILITADO, "campo": None}
    assert "set-cookie" not in r.headers
    assert e.conn.scalar(text("SELECT count(*) FROM usuarios WHERE id_login = 't08_externo_sin_alta'")) == 0
    (fila,) = _auditorias(e.conn, desde)
    assert (fila.accion, fila.usuario_id, fila.valor_nuevo) == (
        "LOGIN_FALLIDO",
        None,
        {"motivo_codigo": "NO_HABILITADO"},
    )


def test_usuario_inactivo_en_aima_403(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR", activo=False)
    desde = _id_auditoria_max(e.conn)
    r = e.c.post("/api/v1/sesion", json={"usuario": u.login, "password": PASSWORD}, headers=CSRF)
    assert r.status_code == 403
    assert r.json()["error"]["codigo"] == "USUARIO_INACTIVO"
    assert "set-cookie" not in r.headers
    (fila,) = _auditorias(e.conn, desde)
    assert (fila.accion, fila.usuario_id, fila.valor_nuevo) == (
        "LOGIN_FALLIDO",
        u.id,
        {"motivo_codigo": "INACTIVO"},
    )


@pytest.mark.parametrize(("modo", "motivo"), [("caido", "ERROR_SERVIDOR"), ("timeout", "TIMEOUT")])
def test_ex04_login_caido_o_timeout_503_mensaje_exacto_y_auditoria(entorno, modo, motivo):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    e.login.modo = modo
    desde = _id_auditoria_max(e.conn)
    r = e.c.post("/api/v1/sesion", json={"usuario": u.login, "password": PASSWORD}, headers=CSRF)
    assert r.status_code == 503
    assert r.json()["error"] == {"codigo": "LOGIN_NO_DISPONIBLE", "mensaje": MENSAJE_EX04, "campo": None}
    assert "set-cookie" not in r.headers
    (fila,) = _auditorias(e.conn, desde)
    assert (fila.accion, fila.usuario_id) == ("LOGIN_SERVICIO_NO_DISPONIBLE", None)
    assert fila.valor_nuevo == {"servicio": "login_institucional", "motivo_codigo": motivo}


def test_ex04_con_el_adaptador_http_real_y_timeout(entorno):
    e = entorno
    _crear_usuario(e.conn, e.login, "OPERADOR")

    def manejador(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("lento")

    real = HttpLoginInstitucionalClient("http://login.test", 0.5, transport=httpx.MockTransport(manejador))
    e.c.app.dependency_overrides[get_login_client] = lambda: real
    desde = _id_auditoria_max(e.conn)
    r = e.c.post("/api/v1/sesion", json={"usuario": "operador1", "password": PASSWORD}, headers=CSRF)
    assert (r.status_code, r.json()["error"]["mensaje"]) == (503, MENSAJE_EX04)
    (fila,) = _auditorias(e.conn, desde)
    assert fila.valor_nuevo["motivo_codigo"] == "TIMEOUT"


# ---------------------------------------------------------------------------- cookie y expiración
def test_cookie_alterada_401_y_se_borra(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    _ingresar(e, u)
    original = e.c.cookies[cookie.NOMBRE_COOKIE]
    carga, firma = original.rsplit(".", 1)
    e.c.cookies.clear()
    e.c.cookies.set(cookie.NOMBRE_COOKIE, f"{carga}.{'A' if firma[0] != 'A' else 'B'}{firma[1:]}")
    r = e.c.get("/api/v1/sesion/yo")
    assert r.status_code == 401
    assert r.json()["error"]["codigo"] == "NO_AUTENTICADO"
    assert "max-age=0" in r.headers["set-cookie"].lower()

    # Carga de otro usuario con la firma original: tampoco.
    otra = cookie.firmar(_datos(usuario_id=uuid.uuid4())).rsplit(".", 1)[0]
    e.c.cookies.clear()
    e.c.cookies.set(cookie.NOMBRE_COOKIE, f"{otra}.{firma}")
    assert e.c.get("/api/v1/sesion/yo").status_code == 401


def test_cookie_de_usuario_inexistente_o_con_id_login_cambiado_401(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    t = int(T0.timestamp())
    for datos in (
        cookie.DatosSesion(uuid.uuid4(), u.login, cookie.nuevo_sid(), t, t, t),
        cookie.DatosSesion(u.id, "otro_login", cookie.nuevo_sid(), t, t, t),
    ):
        e.c.cookies.clear()
        e.c.cookies.set(cookie.NOMBRE_COOKIE, cookie.firmar(datos))
        assert e.c.get("/api/v1/sesion/yo").status_code == 401


def test_inactividad_de_30_min_deslizante(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    _ingresar(e, u)
    e.reloj.avanzar(29)
    assert e.c.get("/api/v1/sesion/yo").status_code == 200  # renueva la actividad
    e.reloj.avanzar(29)  # 58 min desde el ingreso, 29 desde la última actividad
    assert e.c.get("/api/v1/sesion/yo").status_code == 200
    e.reloj.avanzar(30)  # 30 min exactos sin actividad
    r = e.c.get("/api/v1/sesion/yo")
    assert r.status_code == 401
    assert r.json()["error"]["mensaje"] == "Tu sesión venció por inactividad. Ingresá de nuevo."
    assert "max-age=0" in r.headers["set-cookie"].lower()


def test_cookie_vencida_reusada_tambien_es_401(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    _ingresar(e, u)
    vieja = e.c.cookies[cookie.NOMBRE_COOKIE]
    e.reloj.avanzar(31)
    e.c.cookies.clear()
    e.c.cookies.set(cookie.NOMBRE_COOKIE, vieja)
    assert e.c.get("/api/v1/sesion/yo").status_code == 401


def test_revalidacion_a_los_15_min_con_usuario_dado_de_baja(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    _ingresar(e, u)
    e.reloj.avanzar(14)
    assert e.c.get("/api/v1/sesion/yo").status_code == 200
    assert e.login.llamadas_activo == []  # todavía no toca revalidar
    vigente = e.c.cookies[cookie.NOMBRE_COOKIE]
    e.reloj.avanzar(1)
    assert e.c.get("/api/v1/sesion/yo").status_code == 200
    assert e.login.llamadas_activo == [u.login]
    e.reloj.avanzar(5)
    assert e.c.get("/api/v1/sesion/yo").status_code == 200
    assert e.login.llamadas_activo == [u.login]  # la revalidación se renovó a los 15 min

    e.login.inactivos.add(u.login)  # baja en el sistema institucional
    e.reloj.avanzar(10)
    r = e.c.get("/api/v1/sesion/yo")
    assert r.status_code == 401
    assert "max-age=0" in r.headers["set-cookie"].lower()
    # La cookie anterior (con la revalidación vieja) tampoco sirve: el sid quedó revocado.
    e.login.inactivos.clear()
    e.c.cookies.clear()
    e.c.cookies.set(cookie.NOMBRE_COOKIE, vigente)
    assert e.c.get("/api/v1/sesion/yo").status_code == 401


def test_baja_en_aima_corta_la_sesion_en_el_siguiente_pedido(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    _ingresar(e, u)
    e.conn.execute(text("UPDATE usuarios SET activo = false WHERE id = :u"), {"u": u.id})
    assert e.c.get("/api/v1/sesion/yo").status_code == 401


def test_cambio_de_perfil_en_aima_se_ve_en_el_siguiente_pedido(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    _ingresar(e, u)
    e.conn.execute(
        text("UPDATE usuarios SET perfil_id = :p WHERE id = :u"), {"p": _perfil(e.conn, "AUDITOR"), "u": u.id}
    )
    assert e.c.get("/api/v1/sesion/yo").json()["menu"] == ["auditoria"]


def test_revalidacion_con_login_caido_tolera_la_gracia_y_despues_es_503(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    _ingresar(e, u)
    e.login.modo = "caido"
    desde = _id_auditoria_max(e.conn)
    for _ in range(3):  # 15, 22 y 29 min desde la última revalidación: dentro de la gracia
        e.reloj.avanzar(15 if not e.login.llamadas_activo else 7)
        assert e.c.get("/api/v1/sesion/yo").status_code == 200
    assert len(e.login.llamadas_activo) == 3  # cada pedido cae fuera de la pausa de 60 s
    assert _auditorias(e.conn, desde) == []
    e.reloj.avanzar(1)  # 30 min sin poder revalidar
    r = e.c.get("/api/v1/sesion/yo")
    assert r.status_code == 503
    assert r.json()["error"]["mensaje"] == MENSAJE_EX04
    (fila,) = _auditorias(e.conn, desde)
    assert (fila.accion, fila.usuario_id) == ("LOGIN_SERVICIO_NO_DISPONIBLE", u.id)
    # Vuelve el servicio: pasada la pausa de 60 s, la misma cookie sigue sirviendo y se revalida.
    e.login.modo = "ok"
    e.reloj.avanzar(1)
    assert e.c.get("/api/v1/sesion/yo").status_code == 200


def test_login_caido_una_sola_llamada_en_60_s_y_una_sola_auditoria_por_sid(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    otro = _crear_usuario(e.conn, e.login, "SUPERVISOR")
    _ingresar(e, otro)
    cookie_otro = e.c.cookies[cookie.NOMBRE_COOKIE]
    _ingresar(e, u)
    e.login.modo = "caido"
    desde = _id_auditoria_max(e.conn)

    e.reloj.avanzar(16)
    assert e.c.get("/api/v1/sesion/yo").status_code == 200
    assert len(e.login.llamadas_activo) == 1
    e.reloj.avanzar(0.5)  # dentro de los 60 s: ni este usuario ni otro vuelven a llamar al login
    assert e.c.get("/api/v1/sesion/yo").status_code == 200
    mia = e.c.cookies[cookie.NOMBRE_COOKIE]
    e.c.cookies.clear()
    e.c.cookies.set(cookie.NOMBRE_COOKIE, cookie_otro)
    assert e.c.get("/api/v1/sesion/yo").status_code == 200
    assert len(e.login.llamadas_activo) == 1
    e.c.cookies.clear()
    e.c.cookies.set(cookie.NOMBRE_COOKIE, mia)

    e.reloj.avanzar(14)  # 30,5 min sin revalidar: vence la gracia
    for paso in (0, 0.5, 2):
        e.reloj.avanzar(paso)
        r = e.c.get("/api/v1/sesion/yo")
        assert (r.status_code, r.json()["error"]["mensaje"]) == (503, MENSAJE_EX04)
    assert len(e.login.llamadas_activo) == 3  # 30,5 y 33 min; a los 31 estaba en pausa
    filas = _auditorias(e.conn, desde)
    assert [(f.accion, f.usuario_id) for f in filas] == [("LOGIN_SERVICIO_NO_DISPONIBLE", u.id)]


# ---------------------------------------------------------------------------- tabla sesiones
def _fila_sesion(conn: Connection, valor_cookie: str):
    sid = cookie.leer(valor_cookie).sid
    return conn.execute(
        text("SELECT usuario_id, revocada_en, motivo_revocacion FROM sesiones WHERE sid = :s"), {"s": sid}
    ).one()


def test_login_inserta_la_sesion_en_la_base(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    _ingresar(e, u)
    fila = _fila_sesion(e.conn, e.c.cookies[cookie.NOMBRE_COOKIE])
    assert (fila.usuario_id, fila.revocada_en, fila.motivo_revocacion) == (u.id, None, None)


def test_revocacion_sobrevive_a_un_reinicio(entorno, sesion):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    _ingresar(e, u)
    vieja = e.c.cookies[cookie.NOMBRE_COOKIE]
    assert e.c.delete("/api/v1/sesion", headers=CSRF).status_code == 204
    fila = _fila_sesion(e.conn, vieja)
    assert (fila.revocada_en, fila.motivo_revocacion) == (T0, "LOGOUT")

    # "Reinicio": app nueva, estado del proceso vacío, misma base.
    service.ESTADO_LOGIN.reiniciar()
    app = FastAPI()
    registrar_manejadores(app)
    app.include_router(sesion_router, prefix="/api/v1")

    def _db() -> Iterator[Session]:
        yield sesion

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_login_client] = lambda: e.login
    app.dependency_overrides[deps.get_reloj] = lambda: e.reloj
    with TestClient(app, base_url=BASE_URL, raise_server_exceptions=False) as nuevo:
        nuevo.cookies.set(cookie.NOMBRE_COOKIE, vieja)
        assert nuevo.get("/api/v1/sesion/yo").status_code == 401


def test_desactivar_y_reactivar_en_aima_deja_la_cookie_vieja_en_401(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    _ingresar(e, u)
    vieja = e.c.cookies[cookie.NOMBRE_COOKIE]
    e.conn.execute(text("UPDATE usuarios SET activo = false WHERE id = :u"), {"u": u.id})
    assert e.c.get("/api/v1/sesion/yo").status_code == 401
    e.conn.execute(text("UPDATE usuarios SET activo = true WHERE id = :u"), {"u": u.id})
    e.c.cookies.clear()
    e.c.cookies.set(cookie.NOMBRE_COOKIE, vieja)
    assert e.c.get("/api/v1/sesion/yo").status_code == 401
    assert _fila_sesion(e.conn, vieja).motivo_revocacion == "USUARIO_DESACTIVADO"
    # Un ingreso nuevo funciona.
    _ingresar(e, u)
    assert e.c.get("/api/v1/sesion/yo").status_code == 200


def test_perfil_invalido_y_baja_institucional_revocan_en_la_base(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    _ingresar(e, u)
    primera = e.c.cookies[cookie.NOMBRE_COOKIE]
    e.conn.execute(
        text("UPDATE usuarios SET perfil_id = :p WHERE id = :u"),
        {"p": _perfil(e.conn, "RARO_T08"), "u": u.id},
    )
    assert e.c.get("/api/v1/sesion/yo").status_code == 401
    assert _fila_sesion(e.conn, primera).motivo_revocacion == "PERFIL_INVALIDO"

    e.conn.execute(
        text("UPDATE usuarios SET perfil_id = :p WHERE id = :u"),
        {"p": _perfil(e.conn, "OPERADOR"), "u": u.id},
    )
    _ingresar(e, u)
    segunda = e.c.cookies[cookie.NOMBRE_COOKIE]
    e.login.inactivos.add(u.login)
    e.reloj.avanzar(15)
    assert e.c.get("/api/v1/sesion/yo").status_code == 401
    assert _fila_sesion(e.conn, segunda).motivo_revocacion == "INACTIVO_INSTITUCIONAL"


def test_revocar_sesiones_de_usuario_corta_todas_las_vigentes(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    _ingresar(e, u)
    a = e.c.cookies[cookie.NOMBRE_COOKIE]
    _ingresar(e, u)
    b = e.c.cookies[cookie.NOMBRE_COOKIE]
    assert service.revocar_sesiones_de_usuario(e.sesion, u.id, "USUARIO_DESACTIVADO", T0) == 2
    e.sesion.commit()
    for valor in (a, b):
        e.c.cookies.clear()
        e.c.cookies.set(cookie.NOMBRE_COOKIE, valor)
        assert e.c.get("/api/v1/sesion/yo").status_code == 401


def test_cookie_con_sid_que_no_es_uuid_no_se_acepta():
    assert cookie.leer(cookie.firmar(_datos(sid="no-es-uuid"))) is None
    sid = cookie.nuevo_sid()
    assert cookie.leer(cookie.firmar(_datos(sid=sid.upper()))) is None


# ---------------------------------------------------------------------------- logout
def test_logout_audita_borra_cookie_y_revoca(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    _ingresar(e, u)
    vieja = e.c.cookies[cookie.NOMBRE_COOKIE]
    desde = _id_auditoria_max(e.conn)

    assert e.c.delete("/api/v1/sesion").status_code == 403  # sin X-Requested-With (CSRF)
    r = e.c.delete("/api/v1/sesion", headers=CSRF)
    assert r.status_code == 204
    sc = r.headers["set-cookie"].lower()
    assert sc.startswith(cookie.NOMBRE_COOKIE) and "max-age=0" in sc
    (fila,) = _auditorias(e.conn, desde)
    assert (fila.accion, fila.usuario_id, fila.entidad_id) == ("LOGOUT", u.id, str(u.id))

    assert e.c.get("/api/v1/sesion/yo").status_code == 401
    e.c.cookies.set(cookie.NOMBRE_COOKIE, vieja)  # la cookie copiada antes del logout ya no sirve
    assert e.c.get("/api/v1/sesion/yo").status_code == 401

    # Logout sin sesión: idempotente y sin auditoría.
    e.c.cookies.clear()
    assert e.c.delete("/api/v1/sesion", headers=CSRF).status_code == 204
    assert len(_auditorias(e.conn, desde)) == 1


def test_nuevo_login_genera_otra_sesion(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    _ingresar(e, u)
    primera = cookie.leer(e.c.cookies[cookie.NOMBRE_COOKIE])
    _ingresar(e, u)
    segunda = cookie.leer(e.c.cookies[cookie.NOMBRE_COOKIE])
    assert primera.sid != segunda.sid


# ---------------------------------------------------------------------------- /sesion/yo y menú
@pytest.mark.parametrize(
    ("perfil", "menu"),
    [
        ("OPERADOR", ["consultas", "nueva_consulta"]),
        ("SUPERVISOR", ["consultas", "nueva_consulta", "aprobaciones", "tablero"]),
        ("REFERENTE", ["aprobaciones", "documentos"]),
        ("ADMIN", []),
        ("AUDITOR", ["auditoria"]),
    ],
)
def test_sesion_yo_forma_y_menu_por_perfil(entorno, perfil, menu):
    e = entorno
    u = _crear_usuario(e.conn, e.login, perfil)
    _ingresar(e, u)
    r = e.c.get("/api/v1/sesion/yo")
    assert r.status_code == 200
    assert r.json() == {
        "usuario": {"id": str(u.id), "nombre": f"Usuario ficticio {perfil}", "login": u.login},
        "perfil": {"codigo": perfil, "nombre": perfil.capitalize()},
        "menu": menu,
        "pendientes": {},
    }
    assert _set_cookie(r)  # expiración deslizante: cada pedido renueva la cookie


def test_perfil_desconocido_no_puede_ingresar(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "PERFIL_RARO_T08")
    r = e.c.post("/api/v1/sesion", json={"usuario": u.login, "password": PASSWORD}, headers=CSRF)
    assert (r.status_code, r.json()["error"]["codigo"]) == (403, "NO_HABILITADO")


# ---------------------------------------------------------------------------- require_perfil
def test_require_perfil_401_403_con_acceso_denegado_y_200(entorno):
    e = entorno
    assert e.c.get("/api/v1/prueba/supervisor").status_code == 401

    operador = _crear_usuario(e.conn, e.login, "OPERADOR")
    _ingresar(e, operador)
    desde = _id_auditoria_max(e.conn)
    r = e.c.get("/api/v1/prueba/supervisor")
    assert r.status_code == 403
    assert r.json()["error"]["codigo"] == "SIN_PERMISO"
    (fila,) = _auditorias(e.conn, desde)
    assert (fila.accion, fila.usuario_id) == ("ACCESO_DENEGADO", operador.id)
    assert fila.valor_nuevo == {
        "perfil": "OPERADOR",
        "perfil_requerido": ["SUPERVISOR"],
        "metodo": "GET",
        "ruta": "/api/v1/prueba/supervisor",
    }

    supervisor = _crear_usuario(e.conn, e.login, "SUPERVISOR")
    _ingresar(e, supervisor)
    r = e.c.get("/api/v1/prueba/supervisor")
    assert r.status_code == 200
    assert r.json() == {"usuario_id": str(supervisor.id), "perfil": "SUPERVISOR"}

    # Escritura: exige X-Requested-With (CSRF, docs/07).
    assert e.c.post("/api/v1/prueba/supervisor").json()["error"]["codigo"] == "CSRF_INVALIDO"
    assert e.c.post("/api/v1/prueba/supervisor", headers=CSRF).status_code == 200


def test_routers_montados_auditoria_y_documentos_con_sesion_real(entorno):
    e = entorno
    auditor = _crear_usuario(e.conn, e.login, "AUDITOR")
    referente = _crear_usuario(e.conn, e.login, "REFERENTE")

    _ingresar(e, auditor)
    r = e.c.get("/api/v1/auditoria", params={"usuario": str(auditor.id), "accion": "LOGIN_OK"})
    assert r.status_code == 200
    assert r.json()["total"] == 1
    assert e.c.get("/api/v1/documentos").status_code == 403

    _ingresar(e, referente)
    assert e.c.get("/api/v1/documentos").status_code == 200
    assert e.c.get("/api/v1/auditoria").status_code == 403
    r = e.c.post("/api/v1/documentos", json={"seccion_id": 32000, "tipo_documento_id": 1, "titulo": "X"})
    assert r.json()["error"]["codigo"] == "CSRF_INVALIDO"
    r = e.c.post(
        "/api/v1/documentos", json={"seccion_id": 32000, "tipo_documento_id": 1, "titulo": "X"}, headers=CSRF
    )
    assert r.status_code == 422  # llegó al servicio con el usuario_id del referente (sección inexistente)


# ---------------------------------------------------------------------------- grep de secretos
def test_la_contrasena_nunca_aparece_en_logs_ni_en_auditoria(entorno, caplog):
    e = entorno
    caplog.set_level(logging.DEBUG)
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    desde = _id_auditoria_max(e.conn)

    # Flujo completo con el adaptador HTTP real (así también se revisan los logs de httpx).
    def manejador(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/auth/login":
            import json

            cuerpo = json.loads(request.read())
            if cuerpo["password"] == PASSWORD and cuerpo["usuario"] == u.login:
                return httpx.Response(200, json={"id_login": u.login, "nombre": "X", "rol": "OPERADOR"})
            return httpx.Response(401)
        return httpx.Response(503)

    real = HttpLoginInstitucionalClient("http://login.test", 1.0, transport=httpx.MockTransport(manejador))
    e.c.app.dependency_overrides[get_login_client] = lambda: real
    _ingresar(e, u)
    e.c.post("/api/v1/sesion", json={"usuario": u.login, "password": PASSWORD + "-mal"}, headers=CSRF)
    e.reloj.avanzar(16)  # revalidación con el login caído (503 → dentro de la gracia)
    assert e.c.get("/api/v1/sesion/yo").status_code == 200
    e.c.delete("/api/v1/sesion", headers=CSRF)

    filas = _auditorias(e.conn, desde)
    assert [f.accion for f in filas] == ["LOGIN_OK", "LOGIN_FALLIDO", "LOGOUT"]
    volcado = repr(filas) + caplog.text
    assert PASSWORD not in volcado
    assert "password" not in caplog.text.lower()
