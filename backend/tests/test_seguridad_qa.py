"""QA adversarial de T-08 (HU-01, CP-10, EX-04, docs/05 y docs/07 "Autenticación y sesión").

Ataca la cookie `aima_session`, el CSRF, el login delegado (enumeración, payloads raros, 4xx
inesperados del login institucional), la fuga de credenciales, el menú por perfil contra la matriz de
docs/07, los permisos de los routers montados y el borde de inactividad de 30:00.

Los tests sin base corren siempre; los que necesitan PostgreSQL usan `AIMA_TEST_DATABASE_URL` (si no
está, se saltean) y reutilizan las fixtures de `tests/test_seguridad.py`.
Todos los usuarios, contraseñas y valores son ficticios.
"""

import json
import logging
import re
import statistics
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from itsdangerous import URLSafeSerializer
from sqlalchemy import text
from starlette.requests import Request

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.seguridad import cookie, deps, service
from app.modules.seguridad.login_client import HttpLoginInstitucionalClient, get_login_client
from tests.test_documentacion import _id_catalogo, _pdf_unico
from tests import test_seguridad as base
from tests.test_seguridad import (
    BASE_URL,
    CSRF,
    PASSWORD,
    T0,
    LoginFalso,
    _app_sin_base,
    _auditorias,
    _crear_usuario,
    _datos,
    _id_auditoria_max,
    _ingresar,
    _perfil,
    _set_cookie,
)

# Fixtures con base reutilizadas de test_seguridad (engine → conn → sesion → entorno).
engine = base.engine
conn = base.conn
sesion = base.sesion
entorno = base.entorno

RAIZ = Path(__file__).resolve().parents[2]
PERFILES = ("OPERADOR", "SUPERVISOR", "REFERENTE", "ADMIN", "AUDITOR")
USUARIO_TIPEADO = "usuario.tipeado.qa.t08"
DNI_SINTETICOS = ("30111222", "32444555", "35666777")


@pytest.fixture(autouse=True)
def _revocados_limpios():
    # Vuelta 1: la revocación pasó a la tabla `sesiones`; se limpia el estado del login del proceso.
    service.ESTADO_LOGIN.reiniciar()
    yield
    service.ESTADO_LOGIN.reiniciar()


def _valor_cookie(set_cookie: str) -> str:
    return set_cookie.split(";", 1)[0].split("=", 1)[1]


def _carga(valor: str) -> dict:
    return cookie._serializador().loads(valor)


def _usar_cookie(e: SimpleNamespace, valor: str) -> None:
    e.c.cookies.clear()
    e.c.cookies.set(cookie.NOMBRE_COOKIE, valor)


# ============================================================================ sin base: cookie
def test_cookie_con_otro_salt_y_misma_clave_no_se_acepta():
    clave = get_settings().secret_key.get_secret_value()
    t = int(T0.timestamp())
    carga = {"u": str(uuid.uuid4()), "l": "operador1", "s": str(uuid.uuid4()), "i": t, "a": t, "r": t}
    assert cookie.leer(URLSafeSerializer(clave, salt="otro.salt").dumps(carga)) is None
    assert cookie.leer(URLSafeSerializer(clave).dumps(carga)) is None  # sin salt
    assert cookie.leer(URLSafeSerializer(clave, salt=cookie.SALT).dumps(carga)) is not None


def test_cookie_truncada_en_cualquier_punto_no_se_acepta():
    valor = cookie.firmar(_datos())
    for largo in range(len(valor)):
        assert cookie.leer(valor[:largo]) is None, largo


def test_cookie_con_carga_alterada_y_firma_original_no_se_acepta():
    valor = cookie.firmar(_datos())
    carga, firma = valor.rsplit(".", 1)
    otra = cookie.firmar(_datos(id_login="admin1"))
    carga_otra, _ = otra.rsplit(".", 1)
    assert cookie.leer(f"{carga_otra}.{firma}") is None
    assert cookie.leer(f"{carga}..{firma}") is None
    assert cookie.leer(f"{carga}.{firma}.{firma}") is None
    assert cookie.leer(".") is None


@pytest.mark.parametrize(
    "carga",
    [
        ["lista"],
        "texto",
        {},
        {"u": "no-uuid", "l": "x", "s": "s", "i": 1, "a": 1, "r": 1},
        {"u": str(uuid.uuid4()), "l": "", "s": "s", "i": 1, "a": 1, "r": 1},
        {"u": str(uuid.uuid4()), "l": "x", "s": "", "i": 1, "a": 1, "r": 1},
        {"u": str(uuid.uuid4()), "l": 5, "s": "s", "i": 1, "a": 1, "r": 1},
        {"u": str(uuid.uuid4()), "l": "x", "s": "s", "i": True, "a": 1, "r": 1},
        {"u": str(uuid.uuid4()), "l": "x", "s": "s", "i": 1, "a": -1, "r": 1},
        {"u": str(uuid.uuid4()), "l": "x", "s": "s", "i": 1, "a": 1.5, "r": 1},
        {"u": str(uuid.uuid4()), "l": "x", "s": "s", "i": 1, "a": 1},
    ],
)
def test_cookie_bien_firmada_pero_con_forma_invalida_no_se_acepta(carga):
    assert cookie.leer(cookie._serializador().dumps(carga)) is None


# ============================================================================ sin base: CSRF
def _request(metodo: str, cabeceras: dict[str, str] | None = None) -> Request:
    # Los servidores ASGI entregan los nombres de cabecera en minúsculas (como uvicorn).
    crudo = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in (cabeceras or {}).items()]
    return Request({"type": "http", "method": metodo, "path": "/", "headers": crudo})


@pytest.mark.parametrize("metodo", ["POST", "PUT", "PATCH", "DELETE"])
@pytest.mark.parametrize(
    "cabeceras",
    [
        {"x-requested-with": "XMLHttpRequest"},
        {"X-REQUESTED-WITH": "XMLHttpRequest"},
        {"X-Requested-With": "xmlhttprequest"},
        {"X-Requested-With": " XMLHttpRequest "},
    ],
)
def test_csrf_acepta_la_cabecera_sin_importar_mayusculas(metodo, cabeceras):
    deps.verificar_csrf(_request(metodo, cabeceras))


@pytest.mark.parametrize("metodo", ["POST", "PUT", "PATCH", "DELETE"])
@pytest.mark.parametrize(
    "cabeceras",
    [
        {},
        {"X-Requested-With": ""},
        {"X-Requested-With": "fetch"},
        {"X-Requested-With": "XMLHttpRequest2"},
        {"X-Requested-With": "XMLHttp Request"},
        {"X-Requested": "XMLHttpRequest"},
        {"Origin": "https://testserver"},
    ],
)
def test_csrf_rechaza_otros_valores_en_escritura(metodo, cabeceras):
    with pytest.raises(AppError) as exc:
        deps.verificar_csrf(_request(metodo, cabeceras))
    assert (exc.value.status_code, exc.value.codigo) == (403, "CSRF_INVALIDO")


@pytest.mark.parametrize("metodo", ["GET", "HEAD", "OPTIONS"])
def test_csrf_no_se_exige_en_metodos_seguros(metodo):
    deps.verificar_csrf(_request(metodo))


def test_csrf_por_http_get_sin_cabecera_es_401_y_delete_sin_cabecera_es_403():
    with TestClient(_app_sin_base(LoginFalso()), base_url=BASE_URL, raise_server_exceptions=False) as c:
        for nombre in ("x-requested-with", "X-REQUESTED-WITH"):
            # Pasa el CSRF y llega a la validación del cuerpo (422), no al 403.
            r = c.post(
                "/api/v1/sesion",
                json={"usuario": "", "password": PASSWORD},
                headers={nombre: "xmlhttprequest"},
            )
            assert r.status_code == 422, nombre
        assert c.get("/api/v1/sesion/yo").json()["error"]["codigo"] == "NO_AUTENTICADO"
        r = c.delete("/api/v1/sesion")
        assert (r.status_code, r.json()["error"]["codigo"]) == (403, "CSRF_INVALIDO")
        r = c.post(
            "/api/v1/sesion",
            json={"usuario": "x", "password": PASSWORD},
            headers={"X-Requested-With": "otra-cosa"},
        )
        assert (r.status_code, r.json()["error"]["codigo"]) == (403, "CSRF_INVALIDO")


# ============================================================================ sin base: payloads 422
PAYLOADS_INVALIDOS = [
    pytest.param({}, id="vacio"),
    pytest.param([], id="lista"),
    pytest.param("texto", id="string"),
    pytest.param(None, id="null"),
    pytest.param({"usuario": USUARIO_TIPEADO}, id="sin-password"),
    pytest.param({"password": PASSWORD}, id="sin-usuario"),
    pytest.param({"usuario": "", "password": PASSWORD}, id="usuario-vacio"),
    pytest.param({"usuario": USUARIO_TIPEADO, "password": ""}, id="password-vacia"),
    pytest.param({"usuario": "u" * 101, "password": PASSWORD}, id="usuario-101"),
    pytest.param({"usuario": USUARIO_TIPEADO, "password": PASSWORD + "p" * 300}, id="password-larga"),
    pytest.param({"usuario": USUARIO_TIPEADO, "password": 12345678}, id="password-int"),
    pytest.param({"usuario": [USUARIO_TIPEADO], "password": PASSWORD}, id="usuario-lista"),
    pytest.param({"usuario": {"$ne": None}, "password": PASSWORD}, id="usuario-objeto"),
    pytest.param({"usuario": USUARIO_TIPEADO, "password": PASSWORD, "rol": "ADMIN"}, id="extra"),
    pytest.param({"usuario": USUARIO_TIPEADO, "password": PASSWORD, "x": "y" * 2_000_000}, id="enorme"),
]


@pytest.mark.parametrize("cuerpo", PAYLOADS_INVALIDOS)
def test_post_sesion_payload_invalido_422_sin_eco_de_credenciales(cuerpo, caplog):
    caplog.set_level(logging.DEBUG)
    login = LoginFalso()
    login.modo = "caido"  # si se llegara al login daría 503: el 422 tiene que cortar antes
    with TestClient(_app_sin_base(login), base_url=BASE_URL, raise_server_exceptions=False) as c:
        r = c.post("/api/v1/sesion", json=cuerpo, headers=CSRF)
    assert r.status_code == 422
    assert r.json()["error"]["codigo"] == "DATOS_INVALIDOS"
    for secreto in (PASSWORD, USUARIO_TIPEADO, "12345678"):
        assert secreto not in r.text
        assert secreto not in caplog.text


@pytest.mark.parametrize(
    ("contenido", "tipo"),
    [
        (b"{", "application/json"),
        (
            b'{"usuario": "' + USUARIO_TIPEADO.encode() + b'", "password": "' + PASSWORD.encode(),
            "application/json",
        ),
        (b"", "application/json"),
        (b"\xff\xfe\x00basura", "application/json"),
        (f"usuario={USUARIO_TIPEADO}&password={PASSWORD}".encode(), "application/x-www-form-urlencoded"),
        (json.dumps({"usuario": USUARIO_TIPEADO, "password": PASSWORD}).encode(), "text/plain"),
    ],
    # ids fijos: que la contraseña ficticia no aparezca en los nombres de los tests (salida de pytest).
    ids=["llave-abierta", "json-cortado", "vacio", "bytes-invalidos", "form-urlencoded", "text-plain"],
)
def test_post_sesion_json_invalido_no_es_500_ni_ecoa_credenciales(contenido, tipo, caplog):
    caplog.set_level(logging.DEBUG)
    with TestClient(_app_sin_base(LoginFalso()), base_url=BASE_URL, raise_server_exceptions=False) as c:
        r = c.post("/api/v1/sesion", content=contenido, headers={**CSRF, "Content-Type": tipo})
    assert 400 <= r.status_code < 500, r.status_code
    assert PASSWORD not in r.text and USUARIO_TIPEADO not in r.text
    assert PASSWORD not in caplog.text and USUARIO_TIPEADO not in caplog.text


# ============================================================================ sin base: menú vs docs/07
# Fila de la matriz de docs/07 que habilita cada entrada de menú.
FILA_POR_MENU = {
    "nueva_consulta": "Registrar y atender consultas",
    "consultas": "Ver bandeja, detalle y texto original",
    "aprobaciones": "Aprobar / rechazar conocimiento",
    "documentos": "Documentos",
    "tablero": "Indicadores",
    "auditoria": "Auditoría",
}


def _matriz_docs07() -> dict[str, dict[str, bool]]:
    texto = (RAIZ / "docs" / "07-seguridad.md").read_text(encoding="utf-8")
    bloque = texto.split("## Matriz de permisos", 1)[1]
    lineas = bloque.splitlines()[1:]
    filas = []
    for linea in lineas:
        if linea.startswith("|"):
            filas.append(linea)
        elif filas:
            break  # fin de la tabla de la matriz
    cabecera = [c.strip() for c in filas[0].strip("|").split("|")]
    matriz: dict[str, dict[str, bool]] = {}
    for linea in filas[2:]:
        celdas = [c.strip() for c in linea.strip("|").split("|")]
        matriz[celdas[0]] = {
            p: not celdas[i].startswith(("—", "-")) and celdas[i] != ""
            for i, p in enumerate(cabecera)
            if i > 0
        }
    return matriz


def test_menu_de_cada_perfil_coincide_con_la_matriz_de_docs07():
    matriz = _matriz_docs07()
    assert set(FILA_POR_MENU.values()) <= set(matriz)
    for perfil in PERFILES:
        esperado = {clave for clave, fila in FILA_POR_MENU.items() if matriz[fila][perfil]}
        assert set(service.MENU_POR_PERFIL[perfil]) == esperado, perfil
    # ADMIN: "Catálogos, parámetros" no tiene pantalla en el MVP (documentado en service.py).
    assert matriz["Catálogos, parámetros"]["ADMIN"] and service.MENU_POR_PERFIL["ADMIN"] == ()


# ============================================================================ con base: login delegado
def _cliente_http_real(e: SimpleNamespace, manejador) -> None:
    real = HttpLoginInstitucionalClient("http://login.test", 1.0, transport=httpx.MockTransport(manejador))
    e.c.app.dependency_overrides[get_login_client] = lambda: real


@pytest.mark.parametrize("status", [400, 404, 405, 409, 410, 418, 422, 429])
def test_login_institucional_con_4xx_inesperado_da_503_ex04_y_no_500(entorno, status):
    e = entorno
    _cliente_http_real(e, lambda r: httpx.Response(status, json={"detail": "x"}))
    desde = _id_auditoria_max(e.conn)
    r = e.c.post("/api/v1/sesion", json={"usuario": USUARIO_TIPEADO, "password": PASSWORD}, headers=CSRF)
    assert r.status_code == 503
    assert r.json()["error"]["codigo"] == "LOGIN_NO_DISPONIBLE"
    (fila,) = _auditorias(e.conn, desde)
    assert fila.accion == "LOGIN_SERVICIO_NO_DISPONIBLE"
    assert fila.valor_nuevo == {"servicio": "login_institucional", "motivo_codigo": "RESPUESTA_INVALIDA"}


@pytest.mark.parametrize(
    "respuesta",
    [
        httpx.Response(200, json={"id_login": "a\x00b", "nombre": "Nombre"}),
        httpx.Response(200, json={"id_login": "op", "nombre": "N" * 201}),
        httpx.Response(200, json={"id_login": 123, "nombre": "Nombre"}),
        httpx.Response(200, content=b"\xff\xfe"),
        httpx.Response(204),
    ],
)
def test_respuesta_rara_del_login_institucional_no_es_500(entorno, respuesta):
    e = entorno
    _cliente_http_real(e, lambda r: respuesta)
    r = e.c.post("/api/v1/sesion", json={"usuario": USUARIO_TIPEADO, "password": PASSWORD}, headers=CSRF)
    assert r.status_code in (401, 403, 503), r.text
    assert r.status_code != 500


@pytest.mark.parametrize(
    "usuario",
    ["operador🙂", "אבג", "é", "a\x00b", "' OR 1=1 --", "<script>alert(1)</script>", " ", "\n"],
)
def test_usuario_unicode_o_hostil_da_401_limpio(entorno, usuario):
    e = entorno
    desde = _id_auditoria_max(e.conn)
    r = e.c.post("/api/v1/sesion", json={"usuario": usuario, "password": PASSWORD}, headers=CSRF)
    assert r.status_code == 401
    assert r.json()["error"]["codigo"] == "CREDENCIALES_INVALIDAS"
    (fila,) = _auditorias(e.conn, desde)
    assert fila.valor_nuevo == {"motivo_codigo": "CREDENCIALES_INVALIDAS"}
    assert cookie.NOMBRE_COOKIE not in r.headers.get("set-cookie", "")


def test_usuario_inexistente_y_password_mala_son_indistinguibles(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")

    def pedir(usuario: str, password: str) -> tuple[httpx.Response, list]:
        desde = _id_auditoria_max(e.conn)
        r = e.c.post("/api/v1/sesion", json={"usuario": usuario, "password": password}, headers=CSRF)
        return r, _auditorias(e.conn, desde)

    r1, a1 = pedir("no_existe_" + uuid.uuid4().hex[:6], PASSWORD)
    r2, a2 = pedir(u.login, PASSWORD + "-mal")
    assert (r1.status_code, r1.json()) == (r2.status_code, r2.json())
    assert r1.status_code == 401
    assert {k: v for k, v in r1.headers.items() if k != "x-request-id"} == {
        k: v for k, v in r2.headers.items() if k != "x-request-id"
    }
    assert [(f.accion, f.usuario_id, f.valor_nuevo) for f in a1] == [
        (f.accion, f.usuario_id, f.valor_nuevo) for f in a2
    ]
    assert a1[0].usuario_id is None


def _sin_limite_de_login(monkeypatch) -> None:
    """El test de enumeración repite 15 fallos con el mismo usuario a propósito: se sube el rate limit
    del login (T-25) para que no interfiera. El límite se prueba en tests/test_seguridad_t25.py."""
    monkeypatch.setenv("RATE_LIMIT_LOGIN_IP", "1000/minute")
    monkeypatch.setenv("RATE_LIMIT_LOGIN_USUARIO", "1000/minute")
    get_settings.cache_clear()


def test_enumeracion_con_adaptador_http_real_401_y_403_dan_lo_mismo_y_tiempos_similares(entorno, monkeypatch):
    _sin_limite_de_login(monkeypatch)
    e = entorno
    # El login institucional distingue (401 "no existe" / 403 "clave mala"); AIMA no debe distinguir.
    _cliente_http_real(e, lambda r: httpx.Response(401 if b"no_existe" in r.read() else 403))

    def medir(usuario: str) -> tuple[float, httpx.Response]:
        inicio = time.perf_counter()
        r = e.c.post("/api/v1/sesion", json={"usuario": usuario, "password": PASSWORD}, headers=CSRF)
        return time.perf_counter() - inicio, r

    t1, t2 = [], []
    for _ in range(15):
        d1, r1 = medir("no_existe_qa")
        d2, r2 = medir("existe_qa")
        assert (r1.status_code, r1.json()) == (r2.status_code, r2.json()) and r1.status_code == 401
        t1.append(d1)
        t2.append(d2)
    # Mismo camino de código: la diferencia de medianas tiene que ser ruido (holgura amplia).
    assert abs(statistics.median(t1) - statistics.median(t2)) < 0.05


# ============================================================================ con base: credenciales nunca filtradas
def test_credenciales_tipeadas_no_aparecen_en_logs_auditoria_ni_respuestas(entorno, caplog, capsys):
    e = entorno
    caplog.set_level(logging.DEBUG)
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    desde = _id_auditoria_max(e.conn)
    respuestas: list[httpx.Response] = []
    pedidos = [
        {"usuario": USUARIO_TIPEADO, "password": PASSWORD},  # 401
        {"usuario": u.login, "password": PASSWORD + "-mal"},  # 401
        {"usuario": USUARIO_TIPEADO, "password": PASSWORD, "extra": 1},  # 422
        {"usuario": USUARIO_TIPEADO, "password": PASSWORD * 20},  # 422 (larga)
    ]
    for cuerpo in pedidos:
        respuestas.append(e.c.post("/api/v1/sesion", json=cuerpo, headers=CSRF))
    e.login.modo = "caido"
    respuestas.append(
        e.c.post("/api/v1/sesion", json={"usuario": USUARIO_TIPEADO, "password": PASSWORD}, headers=CSRF)
    )
    assert [r.status_code for r in respuestas] == [401, 401, 422, 422, 503]

    filas = e.conn.execute(
        text("SELECT accion, valor_nuevo::text, valor_anterior::text, entidad FROM auditoria WHERE id > :d"),
        {"d": desde},
    ).all()
    salida = capsys.readouterr()
    volcado = repr(filas) + caplog.text + salida.out + salida.err + "".join(r.text for r in respuestas)
    for secreto in (PASSWORD, USUARIO_TIPEADO):
        assert secreto not in volcado
    # LOGIN_FALLIDO de la clave mala de un usuario existente tampoco guarda su login.
    assert u.login not in repr(filas)


# ============================================================================ con base: cookie atacada
def test_cookie_alterada_truncada_otra_clave_otro_salt_por_http_401(entorno, monkeypatch):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "AUDITOR")
    valor = _valor_cookie(_set_cookie(_ingresar(e, u)))
    clave = get_settings().secret_key.get_secret_value()
    carga = _carga(valor)
    falsas = [
        valor[:-1],
        valor[: len(valor) // 2],
        valor + "A",
        URLSafeSerializer(clave, salt="otro").dumps(carga),
        URLSafeSerializer("otra-clave-" + "z" * 40, salt=cookie.SALT).dumps(carga),
        cookie._serializador().dumps({**carga, "u": str(uuid.uuid4())}),  # usuario inexistente
    ]
    for falsa in falsas:
        _usar_cookie(e, falsa)
        r = e.c.get("/api/v1/auditoria")
        assert r.status_code == 401, falsa
        assert (
            cookie.NOMBRE_COOKIE + '=""' in r.headers.get("set-cookie", "")
            or "max-age=0" in r.headers.get("set-cookie", "").lower()
        )


def test_cookie_reutilizada_despues_del_logout_incluida_la_version_renovada(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "AUDITOR")
    original = _valor_cookie(_set_cookie(_ingresar(e, u)))
    e.reloj.avanzar(5)
    renovada = _valor_cookie(_set_cookie(e.c.get("/api/v1/sesion/yo")))
    assert renovada != original and _carga(renovada)["s"] == _carga(original)["s"]
    assert e.c.delete("/api/v1/sesion", headers=CSRF).status_code == 204
    for valor in (original, renovada):
        _usar_cookie(e, valor)
        assert e.c.get("/api/v1/sesion/yo").status_code == 401
        assert e.c.get("/api/v1/auditoria").status_code == 401
    # Logout con una cookie ya revocada: idempotente y sin auditar de nuevo.
    desde = _id_auditoria_max(e.conn)
    _usar_cookie(e, original)
    assert e.c.delete("/api/v1/sesion", headers=CSRF).status_code == 204
    assert _auditorias(e.conn, desde) == []


def test_cookie_vieja_despues_de_cambiar_el_perfil_aplica_el_perfil_nuevo(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "AUDITOR")
    valor = _valor_cookie(_set_cookie(_ingresar(e, u)))
    assert e.c.get("/api/v1/auditoria").status_code == 200

    e.conn.execute(
        text("UPDATE usuarios SET perfil_id = :p WHERE id = :i"),
        {"p": _perfil(e.conn, "REFERENTE"), "i": u.id},
    )
    _usar_cookie(e, valor)
    assert e.c.get("/api/v1/auditoria").status_code == 403
    assert e.c.get("/api/v1/documentos").status_code == 200
    assert e.c.get("/api/v1/sesion/yo").json()["menu"] == ["aprobaciones", "documentos"]


def test_cookie_vieja_despues_de_desactivar_al_usuario_401(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "AUDITOR")
    valor = _valor_cookie(_set_cookie(_ingresar(e, u)))
    e.conn.execute(text("UPDATE usuarios SET activo=false WHERE id=:i"), {"i": u.id})
    _usar_cookie(e, valor)
    r = e.c.get("/api/v1/auditoria")
    assert r.status_code == 401
    assert e.c.get("/api/v1/sesion/yo").status_code == 401


def test_sid_cambia_en_cada_login_aunque_se_envie_una_cookie_previa(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    sids = set()
    for _ in range(5):
        valor = _valor_cookie(_set_cookie(_ingresar(e, u)))  # el cliente reenvía la cookie anterior
        sids.add(_carga(valor)["s"])
    assert len(sids) == 5
    # Una cookie plantada por un tercero (su propia sesión) queda reemplazada al ingresar la víctima.
    atacante = _crear_usuario(e.conn, e.login, "ADMIN")
    plantada = _valor_cookie(_set_cookie(_ingresar(e, atacante)))
    _usar_cookie(e, plantada)
    nueva = _valor_cookie(_set_cookie(_ingresar(e, u)))
    assert _carga(nueva)["s"] != _carga(plantada)["s"]
    assert e.c.get("/api/v1/sesion/yo").json()["usuario"]["id"] == str(u.id)


# ============================================================================ con base: borde de 30:00
def test_borde_de_inactividad_2959_vale_y_3000_vence(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    valor = _valor_cookie(_set_cookie(_ingresar(e, u)))
    e.login.modo = "ok"
    e.reloj.avanzar(29 + 59 / 60)
    _usar_cookie(e, valor)
    assert e.c.get("/api/v1/sesion/yo").status_code == 200
    e.reloj.avanzar(1 / 60)  # exactamente 30:00 desde el ingreso; 00:01 desde la renovación
    assert e.c.get("/api/v1/sesion/yo").status_code == 200  # con la cookie renovada
    _usar_cookie(e, valor)  # la cookie original (actividad = T0) ya cumplió 30:00
    r = e.c.get("/api/v1/sesion/yo")
    assert r.status_code == 401
    assert "inactividad" in r.json()["error"]["mensaje"]


def test_pedidos_simultaneos_con_la_misma_cookie_en_2959_pasan_los_dos(entorno):
    e = entorno
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    valor = _valor_cookie(_set_cookie(_ingresar(e, u)))
    e.reloj.avanzar(29 + 59 / 60)
    renovadas = []
    for _ in range(2):  # dos pestañas mandan la misma cookie en el mismo segundo
        _usar_cookie(e, valor)
        r = e.c.get("/api/v1/sesion/yo")
        assert r.status_code == 200
        renovadas.append(_carga(_valor_cookie(_set_cookie(r))))
    assert renovadas[0] == renovadas[1]  # renovación idempotente: mismo sid y misma actividad
    e.reloj.avanzar(29)
    _usar_cookie(e, cookie._serializador().dumps(renovadas[0]))
    assert e.c.get("/api/v1/sesion/yo").status_code == 200


# ============================================================================ con base: permisos por endpoint
@pytest.fixture
def mundo(entorno, conn, tmp_path, monkeypatch):
    monkeypatch.setenv("ARCHIVOS_DIR", str(tmp_path))
    get_settings.cache_clear()
    usuarios = {p: _crear_usuario(conn, entorno.login, p) for p in PERFILES}
    modulo_id = conn.scalar(
        text("INSERT INTO modulos (codigo, nombre) VALUES (:c, 'Modulo QA') RETURNING id"),
        {"c": f"QA08_{uuid.uuid4().hex[:6]}"},
    )
    seccion_id = conn.scalar(
        text("INSERT INTO secciones (modulo_id, nombre) VALUES (:m, 'Seccion QA') RETURNING id"),
        {"m": modulo_id},
    )
    tipo = _id_catalogo(conn, "TIPO_DOCUMENTO", "MANUAL_USUARIO")
    return SimpleNamespace(e=entorno, u=usuarios, seccion_id=seccion_id, tipo=tipo)


def _endpoints(m: SimpleNamespace, doc_id: uuid.UUID, version_id: uuid.UUID) -> list[tuple]:
    return [
        ("GET", "/api/v1/auditoria", {}),
        ("GET", "/api/v1/documentos", {}),
        (
            "POST",
            "/api/v1/documentos",
            {"json": {"seccion_id": m.seccion_id, "tipo_documento_id": m.tipo, "titulo": "Doc QA"}},
        ),
        ("GET", f"/api/v1/documentos/{doc_id}/versiones", {}),
        (
            "POST",
            f"/api/v1/documentos/{doc_id}/versiones",
            {
                "files": {"archivo": ("m.pdf", _pdf_unico(), "application/pdf")},
                "data": {"vigencia_desde": "2026-01-01"},
            },
        ),
        ("POST", f"/api/v1/versiones/{version_id}/baja", {}),
    ]


PERFIL_DE = {"/api/v1/auditoria": "AUDITOR"}


def _perfil_requerido(ruta: str) -> str:
    return PERFIL_DE.get(ruta, "REFERENTE")


def _doc_y_version(m: SimpleNamespace) -> tuple[uuid.UUID, uuid.UUID]:
    e = m.e
    _ingresar(e, m.u["REFERENTE"])
    r = e.c.post(
        "/api/v1/documentos",
        json={"seccion_id": m.seccion_id, "tipo_documento_id": m.tipo, "titulo": "Base QA"},
        headers=CSRF,
    )
    assert r.status_code == 201, r.text
    doc_id = uuid.UUID(r.json()["id"])
    r = e.c.post(
        f"/api/v1/documentos/{doc_id}/versiones",
        files={"archivo": ("base.pdf", _pdf_unico(), "application/pdf")},
        data={"vigencia_desde": "2025-01-01"},
        headers=CSRF,
    )
    assert r.status_code == 201, r.text
    return doc_id, uuid.UUID(r.json()["id"])


def test_cada_endpoint_401_sin_sesion_403_otro_perfil_y_ok_con_el_correcto(mundo):
    m, e = mundo, mundo.e
    doc_id, version_id = _doc_y_version(m)

    e.c.cookies.clear()
    for metodo, ruta, kw in _endpoints(m, doc_id, version_id):
        r = e.c.request(metodo, ruta, headers=CSRF, **kw)
        assert r.status_code == 401, (metodo, ruta, r.status_code)

    for perfil in PERFILES:
        _ingresar(e, m.u[perfil])
        for metodo, ruta, kw in _endpoints(m, doc_id, version_id):
            desde = _id_auditoria_max(e.conn)
            r = e.c.request(metodo, ruta, headers=CSRF, **kw)
            if perfil == _perfil_requerido(ruta):
                assert 200 <= r.status_code < 300, (perfil, metodo, ruta, r.status_code, r.text)
            else:
                assert r.status_code == 403, (perfil, metodo, ruta, r.status_code)
                assert r.json()["error"]["codigo"] == "SIN_PERMISO"
                filas = [f for f in _auditorias(e.conn, desde) if f.accion == "ACCESO_DENEGADO"]
                assert len(filas) == 1, (perfil, metodo, ruta, len(filas))
                assert filas[0].usuario_id == m.u[perfil].id
                assert filas[0].valor_nuevo["perfil"] == perfil
                assert filas[0].valor_nuevo["metodo"] == metodo


def test_403_por_perfil_gana_al_422_de_la_validacion(mundo):
    m, e = mundo, mundo.e
    _ingresar(e, m.u["OPERADOR"])
    casos = [
        ("GET", "/api/v1/auditoria?pagina=abc&usuario=no-uuid", {}),
        ("POST", "/api/v1/documentos", {"json": {"basura": True}}),
        ("GET", "/api/v1/documentos/no-es-uuid/versiones", {}),
        ("POST", "/api/v1/versiones/no-es-uuid/baja", {}),
        ("POST", f"/api/v1/documentos/{uuid.uuid4()}/versiones", {"data": {"vigencia_desde": "x"}}),
    ]
    for metodo, ruta, kw in casos:
        desde = _id_auditoria_max(e.conn)
        r = e.c.request(metodo, ruta, headers=CSRF, **kw)
        assert r.status_code == 403, (ruta, r.status_code)
        assert [f.accion for f in _auditorias(e.conn, desde)] == ["ACCESO_DENEGADO"]


def test_401_sin_sesion_gana_al_422_de_la_validacion(mundo):
    e = mundo.e
    e.c.cookies.clear()
    for metodo, ruta, kw in [
        ("GET", "/api/v1/auditoria?pagina=abc", {}),
        ("POST", "/api/v1/documentos", {"json": {"basura": True}}),
        ("GET", "/api/v1/documentos/no-es-uuid/versiones", {}),
    ]:
        assert e.c.request(metodo, ruta, headers=CSRF, **kw).status_code == 401, ruta


# ============================================================================ grep sobre la salida
def test_salida_de_los_tests_sin_password_mock_ni_dni_sinteticos(entorno, caplog, capsys):
    e = entorno
    caplog.set_level(logging.DEBUG)
    u = _crear_usuario(e.conn, e.login, "OPERADOR")
    _ingresar(e, u)
    e.c.get("/api/v1/sesion/yo")
    e.c.post("/api/v1/sesion", json={"usuario": "30111222", "password": PASSWORD}, headers=CSRF)
    e.c.delete("/api/v1/sesion", headers=CSRF)
    salida = capsys.readouterr()
    volcado = caplog.text + salida.out + salida.err
    assert PASSWORD not in volcado
    for dni in DNI_SINTETICOS:
        assert not re.search(dni, volcado)
