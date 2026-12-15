"""Tests de `consultas` (T-16): registro, bandeja, detalle, pertenencia y máquina de estados.

- Sin base: permisos (401/403), CSRF, validación del cuerpo y de la query, fecha futura (CP-01, se
  rechaza antes de tocar la base), tabla de transiciones y zona horaria.
- Con base (`AIMA_TEST_DATABASE_URL`, nombre con "test"; si no, se saltean): registro y anonimización,
  catálogos, correlativo concurrente, bandeja compartida y paginada, detalle de otro operador = 200
  (mesa compartida, decisión 2026-12-04) e inexistente = 404, transiciones (409) y rollback, C01–C17 registrables, y que ni la bandeja ni los logs ni los
  errores muestren DNI/CUIL sintéticos.

Todos los datos son sintéticos (docs/10).
"""

import json
import logging
import os
import threading
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, registrar_manejadores
from app.modules.auditoria.models import Auditoria
from app.modules.consultas import router as modulo_router
from app.modules.consultas import service
from app.modules.consultas.models import Consulta, EstadoConsulta
from app.modules.consultas.schemas import ConsultaCrear
from app.modules.seguridad import deps
from app.modules.seguridad.cookie import NOMBRE_COOKIE
from app.modules.seguridad.schemas import UsuarioAutenticado

VARIABLE_URL = "AIMA_TEST_DATABASE_URL"
RAIZ_BACKEND = Path(__file__).resolve().parents[1]
ARCHIVO_CONSULTAS = RAIZ_BACKEND.parent / "data" / "sinteticos" / "consultas.jsonl"
CSRF = {"X-Requested-With": "XMLHttpRequest"}
URL = "/api/v1/consultas"

# Datos personales sintéticos de docs/10 (consultas.jsonl).
DNI_SINTETICO = "30.111.222"
DNI_SIN_PUNTOS = "30111222"
CUIL_SINTETICO = "20-30111222-0"
SENSIBLES = (DNI_SINTETICO, DNI_SIN_PUNTOS, CUIL_SINTETICO, "123456/01", "381-4556677")

E = EstadoConsulta
# Nombres visibles del seed (docs/04): otros tests comparan el nombre del perfil.
NOMBRES_PERFIL = {
    "OPERADOR": "Operador",
    "SUPERVISOR": "Supervisor",
    "REFERENTE": "Referente",
    "ADMIN": "Administrador",
    "AUDITOR": "Auditor",
}


def _usuario(perfil: str, uid: uuid.UUID | None = None) -> UsuarioAutenticado:
    return UsuarioAutenticado(
        uid or uuid.uuid4(), f"t16_{perfil.lower()}", "Usuario ficticio", perfil, perfil
    )


def _cuerpo(**cambios) -> dict:
    base = {
        "fecha_problema": "2026-01-10",
        "canal_id": 1,
        "area_id": 2,
        "modulo_id": 1,
        "solicitante": "Delegación 99 (ficticia)",
        "asunto": "Error al autorizar práctica",
        "texto": "El sistema muestra el error B-412 al autorizar.",
    }
    base.update(cambios)
    return base


def _app(usuario: UsuarioAutenticado | None, sesion: Session | None = None) -> FastAPI:
    app = FastAPI()
    registrar_manejadores(app)
    app.include_router(modulo_router.router, prefix="/api/v1")
    if usuario is not None:
        app.dependency_overrides[deps.require_sesion] = lambda: usuario
    app.dependency_overrides[get_db] = lambda: sesion
    return app


def _pedidos(c: TestClient, headers: dict[str, str] | None = None) -> list:
    return [
        c.post(URL, json=_cuerpo(), headers=headers),
        c.get(URL, headers=headers),
        c.get(f"{URL}/{uuid.uuid4()}", headers=headers),
    ]


# ============================================================================ sin base
def test_sin_sesion_responde_401_en_todos_los_endpoints():
    with TestClient(_app(None), raise_server_exceptions=False) as c:
        respuestas = _pedidos(c, CSRF)
    assert [r.status_code for r in respuestas] == [401] * 3
    assert all(r.json()["error"]["codigo"] == "NO_AUTENTICADO" for r in respuestas)


@pytest.mark.parametrize("perfil", ["REFERENTE", "ADMIN", "AUDITOR"])
def test_perfil_sin_permiso_responde_403_y_audita(monkeypatch, perfil):
    auditados: list[tuple[str, list[str]]] = []
    monkeypatch.setattr(
        deps.service,
        "registrar_acceso_denegado",
        lambda session, usuario, perfiles, metodo, ruta, ip=None: auditados.append(
            (usuario.perfil_codigo, sorted(perfiles))
        ),
    )
    with TestClient(_app(_usuario(perfil)), raise_server_exceptions=False) as c:
        respuestas = _pedidos(c, CSRF)
    assert [r.status_code for r in respuestas] == [403] * 3
    assert all(r.json()["error"]["codigo"] == "SIN_PERMISO" for r in respuestas)
    assert auditados == [
        (perfil, ["OPERADOR", "SUPERVISOR"]),
        (perfil, ["OPERADOR", "SUPERVISOR"]),
        (perfil, ["OPERADOR", "SUPERVISOR"]),
    ]


@pytest.mark.parametrize("perfil", ["REFERENTE", "ADMIN", "AUDITOR"])
def test_otros_perfiles_no_pueden_registrar(monkeypatch, perfil):
    auditados: list[str] = []
    monkeypatch.setattr(
        deps.service,
        "registrar_acceso_denegado",
        lambda session, usuario, perfiles, metodo, ruta, ip=None: auditados.append(metodo),
    )
    with TestClient(_app(_usuario(perfil)), raise_server_exceptions=False) as c:
        r = c.post(URL, json=_cuerpo(), headers=CSRF)
    assert r.status_code == 403
    assert auditados == ["POST"]


def test_router_montado_en_main_y_csrf(client):
    assert client.get(URL).status_code == 401
    # Con una cookie cualquiera, la escritura sin X-Requested-With se corta antes de validar la sesión.
    r = client.post(URL, json=_cuerpo(), headers={"Cookie": f"{NOMBRE_COOKIE}=valor-cualquiera"})
    assert r.status_code == 403
    assert r.json()["error"]["codigo"] == "CSRF_INVALIDO"


@pytest.mark.parametrize(
    ("cambios", "campo"),
    [
        ({"texto": "   "}, "texto"),
        ({"texto": "a" * 10_001}, "texto"),
        ({"texto": "con nul \x00 " + DNI_SINTETICO}, "texto"),
        ({"solicitante": ""}, "solicitante"),
        ({"asunto": "ab"}, "asunto"),
        ({"asunto": "a" * 121}, "asunto"),
        ({"asunto": "     "}, "asunto"),
        ({"asunto": "con nul \x00 " + DNI_SINTETICO}, "asunto"),
        ({"asunto": None}, "asunto"),
        ({"canal_id": 0}, "canal_id"),
        ({"area_id": 40000}, "area_id"),
        ({"fecha_problema": "10/08/2025"}, "fecha_problema"),
        ({"operador_id": str(uuid.uuid4())}, None),  # campo desconocido: sin eco del nombre (`campo` null)
        ({"estado": "CERRADA"}, None),
    ],
)
def test_cuerpo_invalido_es_422_sin_eco_del_valor(cambios, campo):
    with TestClient(_app(_usuario("OPERADOR")), raise_server_exceptions=False) as c:
        r = c.post(URL, json=_cuerpo(**cambios), headers=CSRF)
    assert r.status_code == 422
    assert r.json()["error"]["campo"] == campo
    assert DNI_SINTETICO not in r.text


def test_asunto_faltante_es_422():
    cuerpo = _cuerpo()
    del cuerpo["asunto"]
    with TestClient(_app(_usuario("OPERADOR")), raise_server_exceptions=False) as c:
        r = c.post(URL, json=cuerpo, headers=CSRF)
    assert r.status_code == 422
    assert r.json()["error"]["campo"] == "asunto"


def test_fecha_futura_es_422_antes_de_tocar_la_base():
    # CP-01: get_db devuelve None; si el servicio llegara a la base, fallaría con 500.
    manana = (service.hoy_argentina() + timedelta(days=1)).isoformat()
    texto = f"Afiliado con DNI {DNI_SINTETICO} no puede autorizar."
    with TestClient(_app(_usuario("OPERADOR")), raise_server_exceptions=False) as c:
        r = c.post(URL, json=_cuerpo(fecha_problema=manana, texto=texto), headers=CSRF)
    assert r.status_code == 422
    assert r.json()["error"] == {
        "codigo": "FECHA_PROBLEMA_FUTURA",
        "mensaje": "La fecha del problema no puede ser posterior a hoy.",
        "campo": "fecha_problema",
    }
    assert DNI_SINTETICO not in r.text


@pytest.mark.parametrize(
    "params",
    [{"tamano": 101}, {"tamano": 0}, {"pagina": 0}, {"estado": "INVENTADO"}, {"desde": "ayer"}],
)
def test_query_invalida_de_bandeja_es_422(params):
    with TestClient(_app(_usuario("OPERADOR")), raise_server_exceptions=False) as c:
        r = c.get(URL, params=params)
    assert r.status_code == 422


def test_id_que_no_es_uuid_es_422():
    with TestClient(_app(_usuario("OPERADOR")), raise_server_exceptions=False) as c:
        assert c.get(f"{URL}/1024").status_code == 422


def test_hoy_en_hora_argentina():
    # 02:00 UTC del 5/12 son las 23:00 del 4/12 en Argentina.
    assert service.hoy_argentina(datetime(2026, 12, 5, 2, 0, tzinfo=UTC)) == date(2026, 12, 4)
    assert service.hoy_argentina(datetime(2026, 12, 5, 3, 0, tzinfo=UTC)) == date(2026, 12, 5)


def test_tabla_de_transiciones_segun_docs_04():
    assert set(service.TRANSICIONES) == set(EstadoConsulta)
    assert service.ESTADO_INICIAL == E.ABIERTA
    esperadas = {
        (E.ABIERTA, E.EN_ANALISIS),
        (E.ABIERTA, E.PENDIENTE_SUGERENCIA),
        (E.ABIERTA, E.REVISION_ANONIMIZACION),
        (E.PENDIENTE_SUGERENCIA, E.EN_ANALISIS),
        (E.REVISION_ANONIMIZACION, E.EN_ANALISIS),
        (E.EN_ANALISIS, E.DERIVADA),
        (E.PENDIENTE_SUGERENCIA, E.DERIVADA),
        (E.DERIVADA, E.EN_ANALISIS),
        (E.EN_ANALISIS, E.RESPONDIDA),
        (E.PENDIENTE_SUGERENCIA, E.RESPONDIDA),
        (E.RESPONDIDA, E.CERRADA),
        (E.RESPONDIDA, E.EN_ANALISIS),  # "No se resolvió" (2026-12-14)
        # Ajuste 2026-12-05: edición de la consulta que deja la entrada incompleta.
        (E.PENDIENTE_SUGERENCIA, E.REVISION_ANONIMIZACION),
        (E.EN_ANALISIS, E.REVISION_ANONIMIZACION),
    }
    reales = {(o, d) for o, destinos in service.TRANSICIONES.items() for d in destinos}
    assert reales == esperadas
    assert service.TRANSICIONES[E.CERRADA] == frozenset()
    assert not service.transicion_valida(E.ABIERTA, E.CERRADA)


# ============================================================================ con base
@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get(VARIABLE_URL)
    if not url:
        pytest.skip(f"{VARIABLE_URL} no definida: se omiten los tests de consultas con base")
    if "test" not in (make_url(url).database or ""):
        pytest.skip(f"{VARIABLE_URL} debe apuntar a una base de pruebas (nombre con 'test')")
    eng = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 — sin base disponible, se saltea
        eng.dispose()
        pytest.skip("La base de pruebas no responde: se omiten los tests de consultas con base")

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


def _catalogo(conn: Connection, tipo: str, codigo: str, activo: bool = True) -> int:
    existente = conn.scalar(
        text("SELECT id FROM catalogos WHERE tipo = :t AND codigo = :c"), {"t": tipo, "c": codigo}
    )
    if existente is not None:
        conn.execute(text("UPDATE catalogos SET activo = :a WHERE id = :id"), {"id": existente, "a": activo})
        return existente
    return conn.scalar(
        text("INSERT INTO catalogos (tipo, codigo, nombre, activo) VALUES (:t, :c, :c, :a) RETURNING id"),
        {"t": tipo, "c": codigo, "a": activo},
    )


def _modulo(conn: Connection, codigo: str) -> int:
    existente = conn.scalar(text("SELECT id FROM modulos WHERE codigo = :c"), {"c": codigo})
    if existente is not None:
        conn.execute(text("UPDATE modulos SET activo = true WHERE id = :id"), {"id": existente})
        return existente
    return conn.scalar(
        text("INSERT INTO modulos (codigo, nombre) VALUES (:c, :c) RETURNING id"), {"c": codigo}
    )


def _usuario_db(conn: Connection, perfil: str) -> UsuarioAutenticado:
    perfil_id = conn.scalar(text("SELECT id FROM perfiles WHERE codigo = :c"), {"c": perfil})
    if perfil_id is None:
        perfil_id = conn.scalar(
            text("INSERT INTO perfiles (codigo, nombre) VALUES (:c, :n) RETURNING id"),
            {"c": perfil, "n": NOMBRES_PERFIL[perfil]},
        )
    login = f"t16_{uuid.uuid4().hex[:8]}"
    uid = conn.scalar(
        text(
            "INSERT INTO usuarios (id_login, nombre, perfil_id) VALUES (:l, 'Usuario ficticio', :p) RETURNING id"
        ),
        {"l": login, "p": perfil_id},
    )
    return UsuarioAutenticado(uid, login, "Usuario ficticio", perfil, perfil)


@pytest.fixture
def datos(conn: Connection) -> SimpleNamespace:
    """Catálogos, módulos y usuarios ficticios (se revierten al final de cada test)."""
    canales = {c: _catalogo(conn, "CANAL", c) for c in ("TELEFONO", "CORREO", "TICKET", "PRESENCIAL")}
    areas = {a: _catalogo(conn, "AREA", a) for a in ("FILIALES", "CASA_CENTRAL", "PRESTADORES", "AFILIADOS")}
    return SimpleNamespace(
        canales=canales,
        areas=areas,
        canal_inactivo=_catalogo(conn, "CANAL", f"T16_INACTIVO_{uuid.uuid4().hex[:6]}", activo=False),
        modulos={m: _modulo(conn, m) for m in ("SIA", "FAR")},
        operador1=_usuario_db(conn, "OPERADOR"),
        operador2=_usuario_db(conn, "OPERADOR"),
        supervisor=_usuario_db(conn, "SUPERVISOR"),
        referente=_usuario_db(conn, "REFERENTE"),
    )


def _crear(datos: SimpleNamespace, **cambios) -> ConsultaCrear:
    base = {
        "fecha_problema": date(2026, 1, 10),
        "canal_id": datos.canales["TELEFONO"],
        "area_id": datos.areas["FILIALES"],
        "modulo_id": datos.modulos["SIA"],
        "solicitante": "Delegación 99 (ficticia)",
        "asunto": "Error al autorizar práctica",
        "texto": "El sistema muestra el error B-412 al autorizar.",
    }
    base.update(cambios)
    return ConsultaCrear(**base)


def _registrar(sesion: Session, datos: SimpleNamespace, usuario=None, **cambios):
    return service.registrar_consulta(sesion, _crear(datos, **cambios), (usuario or datos.operador1).id)


class _Cliente:
    """TestClient con el usuario autenticado intercambiable (sesión real de la base de pruebas)."""

    def __init__(self, sesion: Session, usuario: UsuarioAutenticado) -> None:
        self.usuario = usuario
        app = FastAPI()
        registrar_manejadores(app)
        app.include_router(modulo_router.router, prefix="/api/v1")
        app.dependency_overrides[deps.require_sesion] = lambda: self.usuario
        app.dependency_overrides[get_db] = lambda: sesion
        self.c = TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def http(sesion: Session, datos: SimpleNamespace) -> Iterator[_Cliente]:
    cliente = _Cliente(sesion, datos.operador1)
    with cliente.c:
        yield cliente


def _json_alta(datos: SimpleNamespace, **cambios) -> dict:
    return _crear(datos, **cambios).model_dump(mode="json")


def _auditorias(conn: Connection, entidad_id: uuid.UUID, accion: str | None = None) -> list:
    filtro = "AND accion = :a" if accion else ""
    return conn.execute(
        text(f"SELECT accion, usuario_id, valor_nuevo FROM auditoria WHERE entidad_id = :e {filtro}"),
        {"e": str(entidad_id), "a": accion},
    ).all()


# ---------------------------------------------------------------------------- registro
def test_registro_feliz_anonimiza_y_queda_abierta(conn, http, datos):
    texto = f"Error B-412 al autorizar una tomografía para el afiliado con DNI {DNI_SINTETICO}."
    r = http.c.post(URL, json=_json_alta(datos, texto=texto), headers=CSRF)
    assert r.status_code == 201, r.text
    cuerpo = r.json()
    assert cuerpo["estado"] == "ABIERTA"
    assert isinstance(cuerpo["numero"], int)
    uuid.UUID(cuerpo["id"])
    assert cuerpo["operador_id"] == str(datos.operador1.id)
    assert cuerpo["canal_codigo"] == "TELEFONO" and cuerpo["area_codigo"] == "FILIALES"
    assert cuerpo["modulo_codigo"] == "SIA"
    assert cuerpo["texto_original"] == texto  # el operador dueño lo ve (docs/07)
    assert "<DNI>" in cuerpo["texto_anonimizado"]
    assert DNI_SINTETICO not in cuerpo["texto_anonimizado"]
    assert cuerpo["anonimizacion"] == {
        "completa": True,
        "entidades": ["DNI"],
        "cantidades": {"DNI": 1},
        "motivos": [],
        "revisada_manualmente": False,
    }
    assert cuerpo["version"] == 1 and cuerpo["derivaciones"] == [] and cuerpo["respuesta"] is None
    fila = conn.execute(
        text(
            "SELECT texto_original, texto_anonimizado, estado::text, entidades_detectadas FROM consultas WHERE id = :id"
        ),
        {"id": cuerpo["id"]},
    ).one()
    assert fila.texto_original == texto
    assert DNI_SINTETICO not in fila.texto_anonimizado
    assert fila.estado == "ABIERTA"
    assert DNI_SINTETICO not in json.dumps(fila.entidades_detectadas)


def test_fecha_futura_con_base_no_guarda_nada(conn, http, datos):
    antes = conn.scalar(text("SELECT count(*) FROM consultas"))
    manana = service.hoy_argentina() + timedelta(days=1)
    r = http.c.post(URL, json=_json_alta(datos, fecha_problema=manana), headers=CSRF)
    assert r.status_code == 422
    assert r.json()["error"]["campo"] == "fecha_problema"
    assert conn.scalar(text("SELECT count(*) FROM consultas")) == antes


def test_fecha_de_hoy_se_acepta(http, datos):
    r = http.c.post(URL, json=_json_alta(datos, fecha_problema=service.hoy_argentina()), headers=CSRF)
    assert r.status_code == 201, r.text


def test_check_de_la_base_se_traduce_a_422(sesion, datos):
    # Si la app creyera que "hoy" es más tarde, el CHECK de la base frena igual: mismo 422, sin guardar.
    lejana = date.today() + timedelta(days=30)
    with pytest.raises(AppError) as exc:
        service.registrar_consulta(
            sesion, _crear(datos, fecha_problema=lejana), datos.operador1.id, hoy=lejana
        )
    assert (exc.value.status_code, exc.value.codigo) == (422, "FECHA_PROBLEMA_FUTURA")


@pytest.mark.parametrize(
    ("campo", "valor", "codigo"),
    [
        ("canal_id", "area", "CANAL_INVALIDO"),  # id de otro tipo de catálogo
        ("canal_id", "inactivo", "CANAL_INVALIDO"),
        ("canal_id", 32000, "CANAL_INVALIDO"),
        ("area_id", "canal", "AREA_INVALIDA"),
        ("area_id", 32000, "AREA_INVALIDA"),
        ("modulo_id", 32000, "MODULO_INVALIDO"),
    ],
)
def test_catalogo_invalido_es_422(conn, http, datos, campo, valor, codigo):
    sustitutos = {
        "area": datos.areas["FILIALES"],
        "canal": datos.canales["TELEFONO"],
        "inactivo": datos.canal_inactivo,
    }
    antes = conn.scalar(text("SELECT count(*) FROM consultas"))
    r = http.c.post(URL, json=_json_alta(datos, **{campo: sustitutos.get(valor, valor)}), headers=CSRF)
    assert r.status_code == 422
    assert r.json()["error"]["codigo"] == codigo
    assert r.json()["error"]["campo"] == campo
    assert conn.scalar(text("SELECT count(*) FROM consultas")) == antes


def test_modulo_inactivo_es_422(conn, http, datos):
    conn.execute(text("UPDATE modulos SET activo = false WHERE id = :id"), {"id": datos.modulos["FAR"]})
    r = http.c.post(URL, json=_json_alta(datos, modulo_id=datos.modulos["FAR"]), headers=CSRF)
    assert r.status_code == 422
    assert r.json()["error"]["codigo"] == "MODULO_INVALIDO"


def test_anonimizacion_incompleta_se_registra_marcada(conn, http, datos):
    # CUIL con dígito verificador inválido: el anonimizador lo marca igual pero devuelve completo=False.
    r = http.c.post(
        URL, json=_json_alta(datos, texto="Mi CUIL es 20-30111222-5 y no puedo entrar."), headers=CSRF
    )
    assert r.status_code == 201, r.text
    cuerpo = r.json()
    assert cuerpo["estado"] == "ABIERTA"  # no se inventa un estado ni se pierde la consulta
    assert cuerpo["anonimizacion"]["completa"] is False
    assert cuerpo["anonimizacion"]["motivos"] == ["CUIL_DV_INVALIDO"]
    assert "20-30111222-5" not in cuerpo["texto_anonimizado"]
    guardado = conn.scalar(
        text("SELECT entidades_detectadas FROM consultas WHERE id = :id"), {"id": cuerpo["id"]}
    )
    assert guardado["completo"] is False and guardado["motivos"] == ["CUIL_DV_INVALIDO"]


def test_registro_no_llama_a_la_ia(http, datos, monkeypatch):
    import app.gateway_ia as gateway

    def prohibido(*_a, **_k):
        raise AssertionError("el registro no debe usar la IA")

    for nombre in ("generar", "embeddings", "clasificar", "get_gateway"):
        if hasattr(gateway, nombre):
            monkeypatch.setattr(gateway, nombre, prohibido)
    r = http.c.post(URL, json=_json_alta(datos), headers=CSRF)
    assert r.status_code == 201


def test_numero_correlativo_creciente(sesion, datos):
    a = _registrar(sesion, datos)
    b = _registrar(sesion, datos)
    assert b.numero > a.numero


@pytest.fixture
def datos_confirmados(engine: Engine) -> Iterator[SimpleNamespace]:
    """Datos confirmados (visibles desde otras conexiones) para el test de concurrencia; se borran al final."""
    # Solo letras: el código del módulo se audita y 7+ dígitos seguidos parecerían un DNI.
    sufijo = uuid.uuid4().hex[:6].translate(str.maketrans("0123456789", "ghijklmnop"))
    with engine.begin() as c:
        perfil_existia = c.scalar(text("SELECT id FROM perfiles WHERE codigo = 'OPERADOR'")) is not None
        canal = _catalogo(c, "CANAL", f"T16_CANAL_{sufijo}")
        area = _catalogo(c, "AREA", f"T16_AREA_{sufijo}")
        modulo = _modulo(c, f"T16_{sufijo}")
        operador = _usuario_db(c, "OPERADOR")
    try:
        yield SimpleNamespace(
            canales={"TELEFONO": canal}, areas={"FILIALES": area}, modulos={"SIA": modulo}, operador1=operador
        )
    finally:
        with engine.begin() as c:
            c.execute(text("DELETE FROM consultas WHERE operador_id = :u"), {"u": operador.id})
            c.execute(text("DELETE FROM usuarios WHERE id = :u"), {"u": operador.id})
            c.execute(text("DELETE FROM modulos WHERE id = :m"), {"m": modulo})
            c.execute(text("DELETE FROM catalogos WHERE id IN (:a, :b)"), {"a": canal, "b": area})
            if not perfil_existia:
                c.execute(
                    text(
                        "DELETE FROM perfiles WHERE codigo = 'OPERADOR' "
                        "AND NOT EXISTS (SELECT 1 FROM usuarios u WHERE u.perfil_id = perfiles.id)"
                    )
                )


def test_correlativo_concurrente_sin_duplicados(engine, datos_confirmados):
    hilos = 8
    barrera = threading.Barrier(hilos)
    numeros: list[int] = []
    errores: list[BaseException] = []
    candado = threading.Lock()

    def registrar_en_paralelo() -> None:
        try:
            with engine.connect() as c:
                trans = c.begin()
                s = Session(bind=c, join_transaction_mode="create_savepoint", autoflush=False)
                try:
                    barrera.wait(timeout=10)
                    d = _registrar(s, datos_confirmados)
                    with candado:
                        numeros.append(d.numero)
                finally:
                    s.close()
                    trans.rollback()
        except BaseException as exc:  # noqa: BLE001 — se reporta en el hilo principal
            with candado:
                errores.append(exc)

    workers = [threading.Thread(target=registrar_en_paralelo) for _ in range(hilos)]
    for w in workers:
        w.start()
    for w in workers:
        w.join(timeout=30)
    assert not errores, [type(e).__name__ for e in errores]
    assert len(numeros) == hilos
    assert len(set(numeros)) == hilos


def test_casos_sinteticos_c01_a_c17_registrables(conn, http, datos):
    casos = [
        json.loads(linea) for linea in ARCHIVO_CONSULTAS.read_text(encoding="utf-8").splitlines() if linea
    ]
    assert [c["id"] for c in casos] == [f"C{i:02d}" for i in range(1, 18)]
    for caso in casos:
        cuerpo = {
            "fecha_problema": caso["fecha_problema"],
            "canal_id": datos.canales[caso["canal"]],
            "area_id": datos.areas[caso["area"]],
            "modulo_id": datos.modulos[caso["modulo"]],
            "solicitante": caso["solicitante"],
            "asunto": "Consulta sintética de prueba",
            "texto": caso["texto"],
        }
        r = http.c.post(URL, json=cuerpo, headers=CSRF)
        assert r.status_code == 201, (caso["id"], r.status_code)
        detalle = r.json()
        assert detalle["estado"] == "ABIERTA", caso["id"]
        assert detalle["anonimizacion"]["completa"] is True, caso["id"]
        for dato in caso["datos_personales"]:
            if dato["tipo"] == "DATO_SALUD":
                continue  # no es un identificador: el anonimizador lo marca por contexto (docs/07)
            assert dato["valor"] not in detalle["texto_anonimizado"], (caso["id"], dato["tipo"])
            assert dato["marcador"] in detalle["texto_anonimizado"], (caso["id"], dato["tipo"])


# ---------------------------------------------------------------------------- bandeja
def test_bandeja_compartida_operador_ve_todas(http, sesion, datos):
    # Mesa compartida: el operador ve también las registradas por otro operador.
    propias = {_registrar(sesion, datos).id, _registrar(sesion, datos).id}
    ajena = _registrar(sesion, datos, datos.operador2).id
    todas = {str(x) for x in propias} | {str(ajena)}

    r = http.c.get(URL, params={"tamano": 100})
    assert r.status_code == 200
    cuerpo = r.json()
    assert todas <= {i["id"] for i in cuerpo["items"]}
    assert cuerpo["total"] >= 3
    por_id = {i["id"]: i for i in cuerpo["items"]}
    assert por_id[str(ajena)]["operador_id"] == str(datos.operador2.id)  # se conserva quién la registró
    item = cuerpo["items"][0]
    assert set(item) == {
        "id",
        "numero",
        "fecha_registro",
        "fecha_problema",
        "canal_id",
        "canal_codigo",
        "solicitante",
        "asunto",
        "estado",
        "marca_codigo",
        "operador_id",
        "con_retorno_nivel2",
    }
    assert "texto_original" not in r.text and "texto_anonimizado" not in r.text

    for usuario in (datos.operador2, datos.supervisor):
        http.usuario = usuario
        ids = {i["id"] for i in http.c.get(URL, params={"tamano": 100}).json()["items"]}
        assert todas <= ids


def test_bandeja_filtros(http, sesion, datos):
    telefono = _registrar(sesion, datos).id
    correo = _registrar(sesion, datos, canal_id=datos.canales["CORREO"]).id
    service.transicionar(sesion, correo, E.PENDIENTE_SUGERENCIA, usuario_id=datos.operador1.id)
    sesion.commit()

    def ids(**params) -> set[str]:
        r = http.c.get(URL, params=params)
        assert r.status_code == 200, r.text
        return {i["id"] for i in r.json()["items"]}

    assert ids(canal=datos.canales["CORREO"]) == {str(correo)}
    assert ids(estado="ABIERTA") == {str(telefono)}
    assert ids(estado="PENDIENTE_SUGERENCIA") == {str(correo)}
    hoy = service.hoy_argentina()
    assert ids(desde=hoy.isoformat(), hasta=hoy.isoformat()) == {str(telefono), str(correo)}
    assert ids(hasta=(hoy - timedelta(days=1)).isoformat()) == set()
    r = http.c.get(URL, params={"desde": hoy.isoformat(), "hasta": (hoy - timedelta(days=1)).isoformat()})
    assert r.status_code == 422
    assert r.json()["error"]["campo"] == "hasta"


def test_bandeja_paginada(http, sesion, datos):
    numeros = [_registrar(sesion, datos).numero for _ in range(3)]
    r1 = http.c.get(URL, params={"pagina": 1, "tamano": 2}).json()
    r2 = http.c.get(URL, params={"pagina": 2, "tamano": 2}).json()
    r3 = http.c.get(URL, params={"pagina": 3, "tamano": 2}).json()
    assert {k: r1[k] for k in ("total", "pagina", "tamano")} == {"total": 3, "pagina": 1, "tamano": 2}
    assert [i["numero"] for i in r1["items"] + r2["items"]] == sorted(numeros, reverse=True)
    assert r2["pagina"] == 2 and len(r2["items"]) == 1
    assert r3["items"] == [] and r3["total"] == 3
    assert http.c.get(URL).json()["tamano"] == 50


# ---------------------------------------------------------------------------- detalle (mesa compartida)
def test_detalle_propio_y_de_supervisor(http, sesion, datos):
    d = _registrar(sesion, datos, texto=f"Afiliado DNI {DNI_SINTETICO} sin autorización.")
    r = http.c.get(f"{URL}/{d.id}")
    assert r.status_code == 200
    assert r.json()["numero"] == d.numero
    http.usuario = datos.supervisor
    r = http.c.get(f"{URL}/{d.id}")
    assert r.status_code == 200
    assert DNI_SINTETICO in r.json()["texto_original"]  # docs/07: el supervisor ve todas, con texto original


def test_detalle_de_otro_operador_es_200_sin_acceso_denegado(conn, http, sesion, datos):
    otra = _registrar(sesion, datos, datos.operador2, texto=f"DNI {DNI_SINTETICO} con error A-101.")
    r = http.c.get(f"{URL}/{otra.id}")
    assert r.status_code == 200
    assert r.json()["operador_id"] == str(datos.operador2.id)
    assert DNI_SINTETICO in r.json()["texto_original"]  # mesa compartida: el operador ve el original
    assert _auditorias(conn, otra.id, "ACCESO_DENEGADO") == []


def test_detalle_inexistente_es_404(http):
    r = http.c.get(f"{URL}/{uuid.uuid4()}")
    assert r.status_code == 404
    assert r.json()["error"]["codigo"] == "NO_ENCONTRADO"


def test_referente_recibe_403_y_queda_auditado(conn, http, datos):
    http.usuario = datos.referente
    r = http.c.get(URL)
    assert r.status_code == 403
    n = conn.scalar(
        text("SELECT count(*) FROM auditoria WHERE accion = 'ACCESO_DENEGADO' AND usuario_id = :u"),
        {"u": datos.referente.id},
    )
    assert n == 1


def test_obtener_para_actuar_admite_cualquier_operador_y_no_al_supervisor(conn, sesion, datos):
    d = _registrar(sesion, datos)
    ctx = service.ContextoPedido("POST", f"/api/v1/consultas/{d.id}/sugerencias")
    for operador in (datos.operador1, datos.operador2):
        assert service.obtener_para_actuar(sesion, d.id, operador, ctx).id == d.id
    with pytest.raises(AppError) as exc:
        service.obtener_para_actuar(sesion, d.id, datos.supervisor, ctx)  # supervisor: solo lectura
    assert (exc.value.status_code, exc.value.codigo) == (403, "SIN_PERMISO")
    filas = _auditorias(conn, d.id, "ACCESO_DENEGADO")
    assert len(filas) == 1
    assert filas[0].valor_nuevo["perfil"] == "SUPERVISOR"
    assert filas[0].valor_nuevo["perfil_requerido"] == ["OPERADOR"]
    with pytest.raises(AppError) as exc:
        service.obtener_para_actuar(sesion, uuid.uuid4(), datos.operador2, ctx)
    assert exc.value.status_code == 404


def test_dos_operadores_sobre_la_misma_consulta_bloqueo_optimista(conn, sesion, datos):
    d = _registrar(sesion, datos)
    # Ambos leyeron version=1; el primero gana, el segundo recibe 409.
    service.transicionar(sesion, d.id, E.EN_ANALISIS, usuario_id=datos.operador1.id, version_esperada=1)
    with pytest.raises(AppError) as exc:
        service.transicionar(
            sesion, d.id, E.PENDIENTE_SUGERENCIA, usuario_id=datos.operador2.id, version_esperada=1
        )
    assert (exc.value.status_code, exc.value.codigo) == (409, "CONFLICTO_CONCURRENTE")
    sesion.commit()
    (fila,) = _auditorias(conn, d.id, "CONSULTA_ESTADO_CAMBIADO")
    assert fila.usuario_id == datos.operador1.id


# ---------------------------------------------------------------------------- máquina de estados
CAMBIO = "CONSULTA_ESTADO_CAMBIADO"


def test_transicion_valida_audita_y_sube_version(conn, sesion, datos):
    d = _registrar(sesion, datos)
    nuevo = service.transicionar(
        sesion,
        d.id,
        E.EN_ANALISIS,
        usuario_id=datos.operador1.id,
        version_esperada=1,
    )
    sesion.commit()
    assert nuevo == E.EN_ANALISIS
    fila = conn.execute(
        text("SELECT estado::text, version FROM consultas WHERE id = :id"), {"id": d.id}
    ).one()
    assert (fila.estado, fila.version) == ("EN_ANALISIS", 2)
    auditado = _auditorias(conn, d.id, CAMBIO)
    assert len(auditado) == 1
    assert auditado[0].usuario_id == datos.operador1.id
    assert auditado[0].valor_nuevo == {"estado_anterior": "ABIERTA", "estado_nuevo": "EN_ANALISIS"}


def test_transicion_audita_motivo_codigo(conn, sesion, datos):
    d = _registrar(sesion, datos)
    service.transicionar(
        sesion,
        d.id,
        E.REVISION_ANONIMIZACION,
        usuario_id=datos.operador1.id,
        motivo_codigo="ANONIMIZACION_INCOMPLETA",
    )
    sesion.commit()
    (fila,) = _auditorias(conn, d.id, CAMBIO)
    assert fila.valor_nuevo == {
        "estado_anterior": "ABIERTA",
        "estado_nuevo": "REVISION_ANONIMIZACION",
        "motivo_codigo": "ANONIMIZACION_INCOMPLETA",
    }


def test_transicion_invalida_es_409_sin_cambios(conn, sesion, datos):
    d = _registrar(sesion, datos)
    with pytest.raises(AppError) as exc:
        service.transicionar(sesion, d.id, E.CERRADA, usuario_id=datos.operador1.id)
    assert (exc.value.status_code, exc.value.codigo) == (409, "TRANSICION_INVALIDA")
    assert conn.scalar(text("SELECT estado::text FROM consultas WHERE id = :id"), {"id": d.id}) == "ABIERTA"
    assert _auditorias(conn, d.id, CAMBIO) == []


def test_transicion_hasta_cerrada_fija_fecha_cierre(conn, sesion, datos):
    d = _registrar(sesion, datos)
    for destino in (E.EN_ANALISIS, E.RESPONDIDA, E.CERRADA):
        service.transicionar(sesion, d.id, destino, usuario_id=datos.operador1.id)
    sesion.commit()
    fila = conn.execute(
        text("SELECT estado::text, fecha_cierre, version FROM consultas WHERE id = :id"), {"id": d.id}
    ).one()
    assert fila.estado == "CERRADA" and fila.fecha_cierre is not None and fila.version == 4
    with pytest.raises(AppError) as exc:
        service.transicionar(sesion, d.id, E.EN_ANALISIS, usuario_id=datos.operador1.id)
    assert exc.value.status_code == 409


def test_transicion_con_version_vieja_es_409(sesion, datos):
    d = _registrar(sesion, datos)
    with pytest.raises(AppError) as exc:
        service.transicionar(
            sesion,
            d.id,
            E.EN_ANALISIS,
            usuario_id=datos.operador1.id,
            version_esperada=7,
        )
    assert (exc.value.status_code, exc.value.codigo) == (409, "CONFLICTO_CONCURRENTE")


def test_transicion_concurrente_es_409(conn, sesion, datos, monkeypatch):
    # Otro pedido cambia el estado entre la lectura y el UPDATE condicionado: 0 filas → 409.
    d = _registrar(sesion, datos)
    original = service.transicion_valida

    def valida_y_cambia_en_el_medio(origen, destino):
        conn.execute(
            text(
                "UPDATE consultas SET estado = 'PENDIENTE_SUGERENCIA', version = version + 1 WHERE id = :id"
            ),
            {"id": d.id},
        )
        return original(origen, destino)

    monkeypatch.setattr(service, "transicion_valida", valida_y_cambia_en_el_medio)
    with pytest.raises(AppError) as exc:
        service.transicionar(sesion, d.id, E.EN_ANALISIS, usuario_id=datos.operador1.id)
    assert (exc.value.status_code, exc.value.codigo) == (409, "CONFLICTO_CONCURRENTE")


def test_transicion_de_consulta_inexistente_es_404(sesion, datos):
    with pytest.raises(AppError) as exc:
        service.transicionar(sesion, uuid.uuid4(), E.EN_ANALISIS, usuario_id=None)
    assert exc.value.status_code == 404


def test_rollback_no_deja_cambio_ni_auditoria(conn, sesion, datos):
    d = _registrar(sesion, datos)
    service.transicionar(sesion, d.id, E.EN_ANALISIS, usuario_id=datos.operador1.id)
    sesion.rollback()
    assert conn.scalar(text("SELECT estado::text FROM consultas WHERE id = :id"), {"id": d.id}) == "ABIERTA"
    assert _auditorias(conn, d.id, CAMBIO) == []


def test_perfil_denegado_descarta_lo_pendiente_y_audita_igual(conn, sesion, datos):
    d = _registrar(sesion, datos)
    service.transicionar(sesion, d.id, E.EN_ANALISIS, usuario_id=datos.operador1.id)
    with pytest.raises(AppError):
        service.obtener_para_actuar(sesion, d.id, datos.supervisor, service.ContextoPedido("POST", "/x"))
    assert conn.scalar(text("SELECT estado::text FROM consultas WHERE id = :id"), {"id": d.id}) == "ABIERTA"
    assert _auditorias(conn, d.id, CAMBIO) == []
    assert len(_auditorias(conn, d.id, "ACCESO_DENEGADO")) == 1


def test_registro_deja_exactamente_una_auditoria(conn, sesion, datos):
    d = _registrar(sesion, datos, texto=f"Afiliado con DNI {DNI_SINTETICO} no puede autorizar.")
    filas = _auditorias(conn, d.id)
    assert len(filas) == 1
    assert filas[0].accion == "CONSULTA_REGISTRADA"
    assert filas[0].usuario_id == datos.operador1.id
    assert filas[0].valor_nuevo == {"estado": "ABIERTA", "codigo": "SIA", "cantidad": 1}
    assert DNI_SINTETICO not in json.dumps(filas[0].valor_nuevo)


def test_registro_con_anonimizacion_incompleta_audita_motivo(conn, sesion, datos):
    d = _registrar(sesion, datos, texto="Mi CUIL es 20-30111222-5 y no puedo entrar.")
    (fila,) = _auditorias(conn, d.id, "CONSULTA_REGISTRADA")
    assert fila.valor_nuevo["motivo_codigo"] == "ANONIMIZACION_INCOMPLETA"
    assert fila.valor_nuevo["estado"] == "ABIERTA"


def _cantidad_registradas(conn: Connection) -> int:
    return conn.scalar(text("SELECT count(*) FROM auditoria WHERE accion = 'CONSULTA_REGISTRADA'"))


def test_registro_fallido_no_deja_consulta(conn, sesion, datos, monkeypatch):
    antes = conn.scalar(text("SELECT count(*) FROM consultas"))
    auditorias_antes = _cantidad_registradas(conn)

    def falla(*_a, **_k):
        raise RuntimeError("falla simulada")

    monkeypatch.setattr(sesion, "commit", falla)
    with pytest.raises(RuntimeError):
        _registrar(sesion, datos)
    assert conn.scalar(text("SELECT count(*) FROM consultas")) == antes
    assert _cantidad_registradas(conn) == auditorias_antes  # rollback: ni consulta ni auditoría


def test_registro_con_auditoria_invalida_no_deja_nada(conn, sesion, datos, monkeypatch):
    # Si la auditoría falla (misma transacción), tampoco queda la consulta.
    antes = conn.scalar(text("SELECT count(*) FROM consultas"))
    auditorias_antes = _cantidad_registradas(conn)

    def auditoria_rota(*_a, **_k):
        raise service.AuditoriaInvalida("falla simulada")

    monkeypatch.setattr(service, "registrar", auditoria_rota)
    with pytest.raises(service.AuditoriaInvalida):
        _registrar(sesion, datos)
    assert conn.scalar(text("SELECT count(*) FROM consultas")) == antes
    assert _cantidad_registradas(conn) == auditorias_antes


# ---------------------------------------------------------------------------- sin datos personales
class _Captura(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.textos: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.textos.append(record.getMessage() + " " + repr(record.__dict__))


def test_sin_dni_ni_cuil_en_bandeja_errores_ni_logs(http, sesion, datos):
    captura = _Captura()
    raiz = logging.getLogger()
    nivel_anterior = raiz.level
    raiz.addHandler(captura)
    raiz.setLevel(logging.DEBUG)
    try:
        texto = (
            f"La afiliada María Gómez, DNI {DNI_SINTETICO}, CUIL {CUIL_SINTETICO}, afiliado 123456/01, "
            "teléfono 381-4556677, no puede autorizar."
        )
        r = http.c.post(URL, json=_json_alta(datos, texto=texto), headers=CSRF)
        assert r.status_code == 201
        assert all(s not in r.json()["texto_anonimizado"] for s in SENSIBLES)
        consulta_id = r.json()["id"]
        salidas = [
            http.c.get(URL).text,
            http.c.post(
                URL,
                json=_json_alta(datos, texto=texto, fecha_problema=date.today() + timedelta(days=3)),
                headers=CSRF,
            ).text,
            http.c.post(URL, json=_json_alta(datos, texto=texto, canal_id=32000), headers=CSRF).text,
            http.c.post(URL, json={**_json_alta(datos, texto=texto), "extra": texto}, headers=CSRF).text,
        ]
        http.usuario = datos.referente
        salidas.append(http.c.get(f"{URL}/{consulta_id}").text)  # 403 por perfil, sin texto
    finally:
        raiz.removeHandler(captura)
        raiz.setLevel(nivel_anterior)
    todo = "\n".join(salidas + captura.textos)
    for sensible in SENSIBLES + ("María Gómez",):
        assert sensible not in todo, sensible
    assert sesion.scalar(select(func.count()).select_from(Consulta).where(Consulta.id == consulta_id)) == 1
    acciones = sesion.scalars(select(Auditoria.accion).where(Auditoria.entidad_id == str(consulta_id))).all()
    assert acciones == ["CONSULTA_REGISTRADA"]


# ---------------------------------------------------------------------------- asunto (migración 0006)
def test_asunto_valido_se_guarda_y_aparece_en_bandeja_y_detalle(conn, http, datos):
    r = http.c.post(URL, json=_json_alta(datos, asunto="  Error al autorizar tomografía  "), headers=CSRF)
    assert r.status_code == 201, r.text
    cuerpo = r.json()
    assert cuerpo["asunto"] == "Error al autorizar tomografía"
    assert http.c.get(f"{URL}/{cuerpo['id']}").json()["asunto"] == "Error al autorizar tomografía"
    items = http.c.get(URL, params={"tamano": 100}).json()["items"]
    assert {i["id"]: i["asunto"] for i in items}[cuerpo["id"]] == "Error al autorizar tomografía"


@pytest.mark.parametrize("asunto", [f"Reclamo DNI {DNI_SINTETICO}", "paciente: Juan Pérez"])
def test_asunto_con_datos_detectados_es_422_sin_fila(conn, http, datos, asunto):
    antes = conn.scalar(text("SELECT count(*) FROM consultas"))
    r = http.c.post(URL, json=_json_alta(datos, asunto=asunto), headers=CSRF)
    assert r.status_code == 422
    assert r.json()["error"]["codigo"] == "ASUNTO_CON_DATOS_PERSONALES"
    assert r.json()["error"]["campo"] == "asunto"
    assert DNI_SINTETICO not in r.text and "Juan" not in r.text
    assert conn.scalar(text("SELECT count(*) FROM consultas")) == antes


def test_asunto_con_anonimizacion_incompleta_es_422_y_no_crea_fila(conn, http, datos):
    antes = conn.scalar(text("SELECT count(*) FROM consultas"))
    auditorias = _cantidad_registradas(conn)
    # CUIL con dígito verificador inválido: queda completo=False.
    r = http.c.post(URL, json=_json_alta(datos, asunto="Mi CUIL es 20-30111222-5"), headers=CSRF)
    assert r.status_code == 422
    error = r.json()["error"]
    assert error["codigo"] == "ASUNTO_CON_DATOS_PERSONALES" and error["campo"] == "asunto"
    assert error["mensaje"].startswith("El asunto no debe incluir datos personales del afiliado")
    assert "20-30111222-5" not in r.text
    assert conn.scalar(text("SELECT count(*) FROM consultas")) == antes
    assert _cantidad_registradas(conn) == auditorias


def test_asunto_no_va_a_auditoria_ni_logs(conn, http, datos, caplog):
    centinela = "Centinela-asunto-ZX9"
    with caplog.at_level(logging.DEBUG):
        r = http.c.post(URL, json=_json_alta(datos, asunto=centinela), headers=CSRF)
        http.c.get(URL, params={"tamano": 100})
        http.c.get(f"{URL}/{r.json()['id']}")
    assert r.status_code == 201
    assert centinela not in caplog.text
    filas = conn.execute(text("SELECT row_to_json(a)::text AS fila FROM auditoria a")).all()
    assert filas and all(centinela not in f.fila for f in filas)


def test_consulta_previa_sin_asunto_se_devuelve_null(conn, http, datos):
    d = _registrar(http.c.app.dependency_overrides[get_db](), datos)
    conn.execute(text("UPDATE consultas SET asunto = NULL WHERE id = :i"), {"i": str(d.id)})
    assert http.c.get(f"{URL}/{d.id}").json()["asunto"] is None
    items = http.c.get(URL, params={"tamano": 100}).json()["items"]
    assert {i["id"]: i["asunto"] for i in items}[str(d.id)] is None
