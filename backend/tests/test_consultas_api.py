"""Tests de T-21: respuesta final, marcas, cierre, derivación y retorno de Nivel 2, revisión de EX-08.

CP-06, HU-05, HU-15, HU-17..19, EX-07 (CP-05), EX-08; docs/04, docs/05, docs/07.

- Sin base: 401, 403 por perfil (SUPERVISOR, REFERENTE, ADMIN, AUDITOR) con auditoría, CSRF y 422 de
  cuerpo sin eco del valor.
- Con base (`AIMA_TEST_DATABASE_URL`, nombre con "test"; si no, se saltean): CP-06 completo, cada
  transición válida e inválida, reglas de origen/marca/motivo, EX-07, EX-08 segura e insegura,
  conocimiento propuesto anonimizado, concurrencia por `version`, y que ni respuestas, ni logs, ni
  auditoría muestren DNI/CUIL sintéticos.

Todos los datos son sintéticos (docs/10).
"""

import json
import logging
import os
import uuid
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, registrar_manejadores
from app.modules.consultas import router as modulo_router
from app.modules.consultas import service
from app.modules.consultas.models import EstadoConsulta
from app.modules.consultas.schemas import ConsultaCrear
from app.modules.seguridad import deps
from app.modules.seguridad.cookie import NOMBRE_COOKIE
from app.modules.seguridad.schemas import UsuarioAutenticado

VARIABLE_URL = "AIMA_TEST_DATABASE_URL"
RAIZ_BACKEND = Path(__file__).resolve().parents[1]
CSRF = {"X-Requested-With": "XMLHttpRequest"}
URL = "/api/v1/consultas"

DNI_SINTETICO = "30.111.222"
DNI_SIN_PUNTOS = "30111222"
CUIL_SINTETICO = "20-30111222-0"  # dígito verificador válido
CUIL_DV_INVALIDO = "20-30111222-7"  # el anonimizador lo marca pero lo da por incompleto
SENSIBLES = (DNI_SINTETICO, DNI_SIN_PUNTOS, CUIL_SINTETICO, CUIL_DV_INVALIDO)

E = EstadoConsulta


def _usuario(perfil: str) -> UsuarioAutenticado:
    return UsuarioAutenticado(uuid.uuid4(), f"t21_{perfil.lower()}", "Usuario ficticio", perfil, perfil)


def _app(usuario_fn: Any, sesion: Session | None = None) -> FastAPI:
    app = FastAPI()
    registrar_manejadores(app)
    app.include_router(modulo_router.router, prefix="/api/v1")
    if usuario_fn is not None:
        app.dependency_overrides[deps.require_sesion] = usuario_fn
    app.dependency_overrides[get_db] = lambda: sesion
    return app


def _pedidos(c: TestClient, headers: dict[str, str] | None = None) -> list:
    cid, sid, did = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    return [
        c.patch(f"{URL}/{cid}/sugerencias/{sid}", json={"accion": "ACEPTAR"}, headers=headers),
        c.patch(
            f"{URL}/{cid}/sugerencias/{sid}/anonimizacion", json={"texto_revisado": "x"}, headers=headers
        ),
        c.post(f"{URL}/{cid}/derivaciones", json={"area_destino_id": 1, "motivo": "m"}, headers=headers),
        c.patch(f"{URL}/{cid}/derivaciones/{did}", json={"respuesta_nivel_2": "r"}, headers=headers),
        c.post(f"{URL}/{cid}/respuesta", json={"texto": "t", "origen": "MANUAL"}, headers=headers),
        c.post(f"{URL}/{cid}/cierre", headers=headers),
        c.patch(f"{URL}/{cid}/anonimizacion", json={"texto_revisado": "x"}, headers=headers),
    ]


# ============================================================================ sin base
def test_sin_sesion_401_en_todos():
    with TestClient(_app(None), raise_server_exceptions=False) as c:
        respuestas = _pedidos(c, CSRF)
    assert [r.status_code for r in respuestas] == [401] * 7


@pytest.mark.parametrize("perfil", ["SUPERVISOR", "REFERENTE", "ADMIN", "AUDITOR"])
def test_perfiles_no_operador_403_y_auditan(monkeypatch, perfil):
    auditados: list[str] = []
    monkeypatch.setattr(
        deps.service,
        "registrar_acceso_denegado",
        lambda session, usuario, perfiles, metodo, ruta, ip=None: auditados.append(metodo),
    )
    with TestClient(_app(lambda: _usuario(perfil)), raise_server_exceptions=False) as c:
        respuestas = _pedidos(c, CSRF)
    assert [r.status_code for r in respuestas] == [403] * 7
    assert all(r.json()["error"]["codigo"] == "SIN_PERMISO" for r in respuestas)
    assert auditados == ["PATCH", "PATCH", "POST", "PATCH", "POST", "POST", "PATCH"]


def test_csrf_en_todos_los_endpoints(client):
    respuestas = _pedidos(client, {"Cookie": f"{NOMBRE_COOKIE}=valor-cualquiera"})
    assert [r.status_code for r in respuestas] == [403] * 7
    assert all(r.json()["error"]["codigo"] == "CSRF_INVALIDO" for r in respuestas)


@pytest.mark.parametrize(
    ("ruta", "cuerpo", "campo"),
    [
        ("sugerencias/{u}", {"accion": "BORRAR"}, "accion"),
        (
            "sugerencias/{u}",
            {"accion": "ACEPTAR", "extra": 1},
            None,
        ),  # campo desconocido: sin eco del nombre (`campo` null)
        ("sugerencias/{u}/anonimizacion", {"texto_revisado": "   "}, "texto_revisado"),
        ("derivaciones", {"area_destino_id": 0, "motivo": "m"}, "area_destino_id"),
        ("derivaciones", {"area_destino_id": 1, "motivo": f"DNI {DNI_SINTETICO} \x00"}, "motivo"),
        ("respuesta", {"texto": f"DNI {DNI_SINTETICO}", "origen": "INVENTADO"}, "origen"),
        ("respuesta", {"texto": "t", "origen": "MANUAL", "marca_codigo": "sin doc"}, "marca_codigo"),
        ("respuesta", {"texto": "t", "origen": "MANUAL", "version_esperada": 0}, "version_esperada"),
        ("respuesta", {"texto": "a" * 10_001, "origen": "MANUAL"}, "texto"),
    ],
)
def test_cuerpo_invalido_422_sin_eco(ruta, cuerpo, campo):
    url = f"{URL}/{uuid.uuid4()}/" + ruta.format(u=uuid.uuid4())
    metodo = "patch" if ruta.startswith("sugerencias") else "post"
    with TestClient(_app(lambda: _usuario("OPERADOR")), raise_server_exceptions=False) as c:
        r = getattr(c, metodo)(url, json=cuerpo, headers=CSRF)
    assert r.status_code == 422
    assert r.json()["error"]["campo"] == campo
    assert DNI_SINTETICO not in r.text


# ============================================================================ con base
@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get(VARIABLE_URL)
    if not url:
        pytest.skip(f"{VARIABLE_URL} no definida: se omiten los tests de T-21 con base")
    if "test" not in (make_url(url).database or ""):
        pytest.skip(f"{VARIABLE_URL} debe apuntar a una base de pruebas (nombre con 'test')")
    eng = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        eng.dispose()
        pytest.skip("La base de pruebas no responde: se omiten los tests de T-21 con base")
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


def _id(conn: Connection, sql: str, **p: Any) -> Any:
    return conn.execute(text(sql), p).scalar_one()


def _catalogo(conn: Connection, tipo: str, codigo: str) -> int:
    existente = conn.scalar(
        text("SELECT id FROM catalogos WHERE tipo = :t AND codigo = :c"), {"t": tipo, "c": codigo}
    )
    if existente is not None:
        conn.execute(text("UPDATE catalogos SET activo = true WHERE id = :i"), {"i": existente})
        return existente
    return _id(
        conn,
        "INSERT INTO catalogos (tipo, codigo, nombre) VALUES (:t, :c, :c) RETURNING id",
        t=tipo,
        c=codigo,
    )


def _usuario_db(conn: Connection, perfil: str) -> UsuarioAutenticado:
    perfil_id = conn.scalar(text("SELECT id FROM perfiles WHERE codigo = :c"), {"c": perfil})
    if perfil_id is None:
        perfil_id = _id(conn, "INSERT INTO perfiles (codigo, nombre) VALUES (:c, :c) RETURNING id", c=perfil)
    login = f"t21_{uuid.uuid4().hex[:8]}"
    uid = _id(
        conn,
        "INSERT INTO usuarios (id_login, nombre, perfil_id) VALUES (:l, 'Usuario ficticio', :p) RETURNING id",
        l=login,
        p=perfil_id,
    )
    return UsuarioAutenticado(uid, login, "Usuario ficticio", perfil, perfil)


@pytest.fixture
def datos(conn: Connection) -> SimpleNamespace:
    suf = uuid.uuid4().hex[:8].translate(str.maketrans("0123456789", "ghijklmnop"))
    modulo = _id(
        conn,
        "INSERT INTO modulos (codigo, nombre, en_piloto) VALUES (:c, 'SIA', true) RETURNING id",
        c=f"S{suf}",
    )
    return SimpleNamespace(
        canal=_catalogo(conn, "CANAL", "TELEFONO"),
        area=_catalogo(conn, "AREA", "FILIALES"),
        modulo=modulo,
        sistemas=_catalogo(conn, "AREA_NIVEL2", "SISTEMAS"),
        marcas={
            m: _catalogo(conn, "MARCA_RESOLUCION", m)
            for m in (
                "SIN_DOCUMENTACION",
                "RESOLUCION_MANUAL",
                "RESOLUCION_NIVEL_2",
                "FUERA_DE_ALCANCE",
                "CONTROL_SUPERVISOR",
            )
        },
        operador1=_usuario_db(conn, "OPERADOR"),
        operador2=_usuario_db(conn, "OPERADOR"),
        supervisor=_usuario_db(conn, "SUPERVISOR"),
    )


class _Cliente:
    def __init__(self, sesion: Session, usuario: UsuarioAutenticado) -> None:
        self.usuario = usuario
        self.c = TestClient(_app(lambda: self.usuario, sesion), raise_server_exceptions=False)
        self.respuestas: list[str] = []

    def _guardar(self, r):
        self.respuestas.append(r.text)
        return r

    def post(self, ruta: str, cuerpo: dict | None = None):
        return self._guardar(self.c.post(f"{URL}/{ruta}", json=cuerpo, headers=CSRF))

    def patch(self, ruta: str, cuerpo: dict):
        return self._guardar(self.c.patch(f"{URL}/{ruta}", json=cuerpo, headers=CSRF))

    def get(self, ruta: str):
        return self._guardar(self.c.get(f"{URL}/{ruta}"))


@pytest.fixture
def http(sesion: Session, datos: SimpleNamespace) -> Iterator[_Cliente]:
    cliente = _Cliente(sesion, datos.operador1)
    with cliente.c:
        yield cliente


def _consulta(
    sesion: Session, datos: SimpleNamespace, estado: EstadoConsulta = E.EN_ANALISIS, texto: str | None = None
):
    alta = ConsultaCrear(
        fecha_problema=date(2026, 1, 10),
        canal_id=datos.canal,
        area_id=datos.area,
        modulo_id=datos.modulo,
        solicitante="Delegación 99 (ficticia)",
        asunto="Error al autorizar",
        texto=texto or f"Error B-412 al autorizar para la afiliada con DNI {DNI_SINTETICO}.",
    )
    cid = service.registrar_consulta(sesion, alta, datos.operador1.id, hoy=date(2026, 12, 4)).id
    if estado != E.ABIERTA:
        # Preparación: el estado se fija directo (los caminos de la IA los prueba test_asistente).
        sesion.execute(
            text("UPDATE consultas SET estado = CAST(:e AS estado_consulta) WHERE id = :i"),
            {"e": estado.value, "i": cid},
        )
        sesion.commit()
    return cid


def _sugerencia(
    conn: Connection,
    consulta_id: uuid.UUID,
    texto: str | None = "Adjuntá el Formulario F-60 [F1].",
    *,
    ok: bool = True,
    avisos: list[str] | None = None,
    sin_informacion: bool = False,
    estado: str = "GENERADA",
) -> uuid.UUID:
    return _id(
        conn,
        "INSERT INTO sugerencias (consulta_id, texto, confianza, sin_informacion, anonimizacion_ok, avisos, estado) "
        "VALUES (:c, :t, 0.8, :s, :ok, CAST(:a AS jsonb), CAST(:e AS estado_sugerencia)) RETURNING id",
        c=consulta_id,
        t=texto,
        s=sin_informacion,
        ok=ok,
        a=json.dumps(avisos or []),
        e=estado,
    )


def _fila(conn: Connection, sql: str, **p: Any) -> Any:
    return conn.execute(text(sql), p).one()


def _estado(conn: Connection, cid: uuid.UUID) -> str:
    return conn.scalar(text("SELECT estado::text FROM consultas WHERE id = :i"), {"i": cid})


def _acciones(conn: Connection) -> list[tuple[str, Any, Any]]:
    return conn.execute(text("SELECT accion, entidad_id, valor_nuevo FROM auditoria ORDER BY id")).all()


def _version(conn: Connection, cid: uuid.UUID) -> int:
    return conn.scalar(text("SELECT version FROM consultas WHERE id = :i"), {"i": cid})


def _sin_sensibles(*textos: str) -> None:
    for t in textos:
        for s in SENSIBLES:
            assert s not in t


def _error(r) -> str:
    return r.json()["error"]["codigo"]


# ---------------------------------------------------------------------------- CP-06
def test_cp06_derivar_retorno_respuesta_nivel2_conocimiento_y_cierre(conn, sesion, http, datos, caplog):
    caplog.set_level(logging.DEBUG)
    cid = _consulta(sesion, datos)
    v = _version(conn, cid)
    r = http.post(
        f"{cid}/derivaciones",
        {"area_destino_id": datos.sistemas, "motivo": "Falla del sistema B-412", "version_esperada": v},
    )
    assert r.status_code == 201, r.text
    cuerpo = r.json()
    assert cuerpo["estado"] == "DERIVADA" and cuerpo["version"] == v + 1
    (der,) = cuerpo["derivaciones"]
    assert der["area_destino_codigo"] == "SISTEMAS" and der["fecha_retorno"] is None

    # Retorno, registrado por otro operador (mesa compartida).
    http.usuario = datos.operador2
    r = http.patch(
        f"{cid}/derivaciones/{der['id']}",
        {
            "respuesta_nivel_2": "Se corrigió el parámetro del circuito.",
            "observacion": "Ver ticket",
            "version_esperada": v + 1,
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "EN_ANALISIS"
    assert r.json()["derivaciones"][0]["fecha_retorno"] is not None

    # Respuesta NIVEL_2 con un DNI: la respuesta se guarda tal cual, el conocimiento anonimizado.
    texto = f"Para la afiliada con DNI {DNI_SINTETICO}: se corrigió el parámetro; reintentar la autorización."
    r = http.post(f"{cid}/respuesta", {"texto": texto, "origen": "NIVEL_2"})
    assert r.status_code == 201, r.text
    resp = r.json()["respuesta"]
    assert r.json()["estado"] == "RESPONDIDA"
    assert resp["origen"] == "NIVEL_2" and resp["marca_codigo"] == "RESOLUCION_NIVEL_2"
    assert resp["texto"] == texto and resp["conocimiento_estado"] == "PENDIENTE_APROBACION"
    cono = _fila(
        conn,
        "SELECT c.estado::text, c.autor_id, c.pregunta_anonimizada, c.respuesta, c.indexado "
        "FROM conocimiento c JOIN respuestas_finales r ON r.id = c.respuesta_id WHERE r.consulta_id = :c",
        c=cid,
    )
    assert cono.estado == "PENDIENTE_APROBACION" and cono.autor_id == datos.operador2.id and not cono.indexado
    assert "<DNI>" in cono.respuesta and "<DNI>" in cono.pregunta_anonimizada
    _sin_sensibles(cono.respuesta, cono.pregunta_anonimizada)

    r = http.post(f"{cid}/cierre", {"version_esperada": r.json()["version"]})
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "CERRADA" and r.json()["fecha_cierre"] is not None

    acciones = [a for a, _, _ in _acciones(conn)]
    for esperada in (
        "CONSULTA_DERIVADA",
        "RETORNO_NIVEL2_REGISTRADO",
        "RESPUESTA_REGISTRADA",
        "CONOCIMIENTO_PROPUESTO",
        "CONSULTA_CERRADA",
    ):
        assert esperada in acciones
    detalle = r.json()
    assert len(detalle["derivaciones"]) == 1 and detalle["respuesta"]["origen"] == "NIVEL_2"
    auditoria_txt = json.dumps([list(map(str, f)) for f in _acciones(conn)])
    _sin_sensibles(auditoria_txt, caplog.text)
    assert "parámetro" not in auditoria_txt and "parámetro" not in caplog.text


# ---------------------------------------------------------------------------- derivación
def test_derivar_desde_pendiente_sugerencia(conn, sesion, http, datos):
    cid = _consulta(sesion, datos, E.PENDIENTE_SUGERENCIA)
    r = http.post(f"{cid}/derivaciones", {"area_destino_id": datos.sistemas, "motivo": "IA caída"})
    assert r.status_code == 201 and r.json()["estado"] == "DERIVADA"


@pytest.mark.parametrize("estado", [E.ABIERTA, E.REVISION_ANONIMIZACION, E.DERIVADA, E.RESPONDIDA, E.CERRADA])
def test_derivar_desde_estado_invalido_409(conn, sesion, http, datos, estado):
    cid = _consulta(sesion, datos, estado)
    r = http.post(f"{cid}/derivaciones", {"area_destino_id": datos.sistemas, "motivo": "m"})
    assert r.status_code == 409 and _error(r) == "TRANSICION_INVALIDA"
    assert _estado(conn, cid) == estado.value


def test_derivar_area_que_no_es_nivel2_422(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    r = http.post(f"{cid}/derivaciones", {"area_destino_id": datos.area, "motivo": "m"})
    assert r.status_code == 422 and _error(r) == "AREA_DESTINO_INVALIDA"
    assert _estado(conn, cid) == "EN_ANALISIS"


def test_retorno_reglas(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    d1 = http.post(f"{cid}/derivaciones", {"area_destino_id": datos.sistemas, "motivo": "m"}).json()[
        "derivaciones"
    ][0]["id"]
    otra = _consulta(sesion, datos)
    assert http.patch(f"{otra}/derivaciones/{d1}", {"respuesta_nivel_2": "r"}).status_code == 404
    assert http.patch(f"{cid}/derivaciones/{d1}", {"respuesta_nivel_2": "r"}).status_code == 200
    # EN_ANALISIS: un retorno nuevo sobre la misma derivación ya respondida.
    r = http.patch(f"{cid}/derivaciones/{d1}", {"respuesta_nivel_2": "r"})
    assert r.status_code == 409 and _error(r) == "DERIVACION_YA_RESPONDIDA"
    # Segunda derivación: la primera sigue respondida.
    http.post(f"{cid}/derivaciones", {"area_destino_id": datos.sistemas, "motivo": "otra vez"})
    r = http.patch(f"{cid}/derivaciones/{d1}", {"respuesta_nivel_2": "r"})
    assert r.status_code == 409 and _error(r) == "DERIVACION_YA_RESPONDIDA"
    assert http.patch(f"{cid}/derivaciones/{uuid.uuid4()}", {"respuesta_nivel_2": "r"}).status_code == 404


# ---------------------------------------------------------------------------- respuesta
def test_respuesta_aceptada_sin_conocimiento(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sid = _sugerencia(conn, cid)
    r = http.post(
        f"{cid}/respuesta",
        {"texto": "Adjuntá el Formulario F-60 [F1].", "origen": "ACEPTADA", "sugerencia_id": str(sid)},
    )
    assert r.status_code == 201, r.text
    assert r.json()["respuesta"]["marca_codigo"] is None
    assert r.json()["respuesta"]["conocimiento_estado"] is None
    assert r.json()["sugerencias"][0]["estado"] == "ACEPTADA"
    assert (
        conn.scalar(
            text(
                "SELECT count(*) FROM conocimiento c JOIN respuestas_finales r ON r.id = c.respuesta_id WHERE r.consulta_id = :c"
            ),
            {"c": cid},
        )
        == 0
    )
    (fila,) = [f for f in _acciones(conn) if f[0] == "RESPUESTA_REGISTRADA"]
    assert fila[2] == {
        "estado": "RESPONDIDA",
        "codigo": "ACEPTADA",
        "motivo_codigo": None,
        "conocimiento": "NO_APLICA",
    }


def test_respuesta_corregida_marca_sugerencia_y_propone(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sid = _sugerencia(conn, cid)
    cuerpo = {"texto": "Adjuntá el Formulario F-60 [F1].", "origen": "CORREGIDA", "sugerencia_id": str(sid)}
    r = http.post(f"{cid}/respuesta", cuerpo)
    assert r.status_code == 422 and _error(r) == "ORIGEN_INCONSISTENTE"
    cuerpo["texto"] = "Adjuntá el Formulario F-60 firmado por el prestador."
    r = http.post(f"{cid}/respuesta", cuerpo)
    assert r.status_code == 201, r.text
    assert r.json()["sugerencias"][0]["estado"] == "CORREGIDA"
    assert r.json()["respuesta"]["conocimiento_estado"] == "PENDIENTE_APROBACION"


def test_respuesta_aceptada_con_texto_distinto_422(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sid = _sugerencia(conn, cid)
    r = http.post(
        f"{cid}/respuesta", {"texto": "Otra cosa.", "origen": "ACEPTADA", "sugerencia_id": str(sid)}
    )
    assert r.status_code == 422 and _error(r) == "ORIGEN_INCONSISTENTE"
    r = http.post(f"{cid}/respuesta", {"texto": "Otra cosa.", "origen": "ACEPTADA"})
    assert r.status_code == 422 and r.json()["error"]["campo"] == "sugerencia_id"
    assert _estado(conn, cid) == "EN_ANALISIS"


def test_ex07_exige_confirmacion_y_marca_control_supervisor(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sid = _sugerencia(conn, cid, avisos=["BAJA_CONFIANZA"])
    cuerpo = {"texto": "Adjuntá el Formulario F-60 [F1].", "origen": "ACEPTADA", "sugerencia_id": str(sid)}
    r = http.post(f"{cid}/respuesta", cuerpo)
    assert r.status_code == 422 and _error(r) == "CONFIRMACION_REQUERIDA"
    assert r.json()["error"]["campo"] == "confirmo_baja_confianza"
    assert _estado(conn, cid) == "EN_ANALISIS"
    r = http.post(
        f"{cid}/respuesta", {**cuerpo, "marca_codigo": "RESOLUCION_MANUAL", "confirmo_baja_confianza": True}
    )
    assert r.status_code == 422 and _error(r) == "MARCA_INVALIDA"
    r = http.post(f"{cid}/respuesta", {**cuerpo, "confirmo_baja_confianza": True})
    assert r.status_code == 201, r.text
    assert r.json()["respuesta"]["marca_codigo"] == "CONTROL_SUPERVISOR"


def test_manual_exige_marca_y_motivo_y_descarta_sugerencias(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sid = _sugerencia(conn, cid)
    base = {"texto": "Se resolvió reiniciando el circuito.", "origen": "MANUAL"}
    r = http.post(f"{cid}/respuesta", base)
    assert r.status_code == 422 and _error(r) == "MARCA_INVALIDA"
    r = http.post(f"{cid}/respuesta", {**base, "marca_codigo": "CONTROL_SUPERVISOR", "motivo": "m"})
    assert r.status_code == 422 and _error(r) == "MARCA_INVALIDA"
    r = http.post(f"{cid}/respuesta", {**base, "marca_codigo": "RESOLUCION_MANUAL"})
    assert r.status_code == 422 and _error(r) == "MOTIVO_OBLIGATORIO"
    r = http.post(
        f"{cid}/respuesta",
        {**base, "marca_codigo": "RESOLUCION_MANUAL", "motivo": "m", "sugerencia_id": str(sid)},
    )
    assert r.status_code == 422 and _error(r) == "ORIGEN_INCONSISTENTE"
    r = http.post(
        f"{cid}/respuesta",
        {**base, "marca_codigo": "RESOLUCION_MANUAL", "motivo": "La sugerencia no aplica."},
    )
    assert r.status_code == 201, r.text
    assert r.json()["respuesta"]["motivo"] == "La sugerencia no aplica."
    assert r.json()["sugerencias"][0]["estado"] == "DESCARTADA"


def test_hu17_sin_documentacion_desde_pendiente_sugerencia(conn, sesion, http, datos):
    cid = _consulta(sesion, datos, E.PENDIENTE_SUGERENCIA)
    r = http.post(f"{cid}/respuesta", {"texto": "x", "origen": "NIVEL_2"})
    assert r.status_code == 409 and _error(r) == "TRANSICION_INVALIDA"
    r = http.post(
        f"{cid}/respuesta",
        {
            "texto": "Solución propia.",
            "origen": "MANUAL",
            "marca_codigo": "SIN_DOCUMENTACION",
            "motivo": "No hay manual.",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["respuesta"]["marca_codigo"] == "SIN_DOCUMENTACION"
    assert r.json()["respuesta"]["conocimiento_estado"] == "PENDIENTE_APROBACION"


def test_nivel2_sin_retorno_422(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    r = http.post(f"{cid}/respuesta", {"texto": "x", "origen": "NIVEL_2"})
    assert r.status_code == 422 and _error(r) == "ORIGEN_INCONSISTENTE"


@pytest.mark.parametrize("estado", [E.ABIERTA, E.REVISION_ANONIMIZACION, E.DERIVADA, E.RESPONDIDA, E.CERRADA])
def test_respuesta_desde_estado_invalido_409(conn, sesion, http, datos, estado):
    cid = _consulta(sesion, datos, estado)
    r = http.post(
        f"{cid}/respuesta",
        {"texto": "x", "origen": "MANUAL", "marca_codigo": "RESOLUCION_MANUAL", "motivo": "m"},
    )
    assert r.status_code == 409 and _error(r) == "TRANSICION_INVALIDA"


def test_respuesta_con_dato_inseguro_no_propone_conocimiento(conn, sesion, http, datos, caplog):
    caplog.set_level(logging.DEBUG)
    cid = _consulta(sesion, datos)
    texto = f"El CUIL {CUIL_DV_INVALIDO} quedó mal cargado; se corrigió."
    r = http.post(
        f"{cid}/respuesta",
        {"texto": texto, "origen": "MANUAL", "marca_codigo": "RESOLUCION_MANUAL", "motivo": "m"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["respuesta"]["conocimiento_estado"] is None
    (fila,) = [f for f in _acciones(conn) if f[0] == "RESPUESTA_REGISTRADA"]
    assert fila[2]["conocimiento"] == "ANONIMIZACION_INCOMPLETA"
    assert "CONOCIMIENTO_PROPUESTO" not in [a for a, _, _ in _acciones(conn)]
    _sin_sensibles(caplog.text, json.dumps([list(map(str, f)) for f in _acciones(conn)]))


def test_segunda_respuesta_409(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    cuerpo = {"texto": "x", "origen": "MANUAL", "marca_codigo": "RESOLUCION_MANUAL", "motivo": "m"}
    assert http.post(f"{cid}/respuesta", cuerpo).status_code == 201
    r = http.post(f"{cid}/respuesta", cuerpo)
    assert r.status_code == 409 and _error(r) == "TRANSICION_INVALIDA"


# ---------------------------------------------------------------------------- sugerencias
def test_aceptar_y_descartar_sugerencia(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sid = _sugerencia(conn, cid)
    r = http.patch(f"{cid}/sugerencias/{sid}", {"accion": "ACEPTAR", "motivo": "x"})
    assert r.status_code == 422 and r.json()["error"]["campo"] == "motivo"
    r = http.patch(f"{cid}/sugerencias/{sid}", {"accion": "ACEPTAR"})
    assert r.status_code == 200 and r.json()["sugerencias"][0]["estado"] == "ACEPTADA"
    assert r.json()["estado"] == "EN_ANALISIS"
    r = http.patch(f"{cid}/sugerencias/{sid}", {"accion": "ACEPTAR"})
    assert r.status_code == 409 and _error(r) == "SUGERENCIA_NO_DISPONIBLE"
    r = http.patch(f"{cid}/sugerencias/{sid}", {"accion": "DESCARTAR", "motivo": "No corresponde al caso."})
    assert r.status_code == 200 and r.json()["sugerencias"][0]["estado"] == "DESCARTADA"
    assert (
        conn.scalar(text("SELECT motivo_descarte FROM sugerencias WHERE id = :i"), {"i": sid})
        == "No corresponde al caso."
    )
    r = http.patch(f"{cid}/sugerencias/{sid}", {"accion": "DESCARTAR"})
    assert r.status_code == 409 and _error(r) == "SUGERENCIA_NO_DISPONIBLE"
    acciones = [a for a, _, _ in _acciones(conn)]
    assert "SUGERENCIA_ACEPTADA" in acciones and "SUGERENCIA_DESCARTADA" in acciones


def test_aceptar_sugerencia_no_utilizable(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sin_info = _sugerencia(
        conn, cid, "No encontré documentación que sustente una respuesta.", sin_informacion=True
    )
    r = http.patch(f"{cid}/sugerencias/{sin_info}", {"accion": "ACEPTAR"})
    assert r.status_code == 409 and _error(r) == "SUGERENCIA_SIN_TEXTO"
    otra = _consulta(sesion, datos)
    assert http.patch(f"{otra}/sugerencias/{sin_info}", {"accion": "ACEPTAR"}).status_code == 404


def test_ex08_sin_revisar_no_se_acepta_ni_se_usa(conn, sesion, http, datos):
    cid = _consulta(sesion, datos, E.REVISION_ANONIMIZACION)
    sid = _sugerencia(conn, cid, "Llamar al ⟦3811234567⟧ [F1].", ok=False)
    r = http.patch(f"{cid}/sugerencias/{sid}", {"accion": "ACEPTAR"})
    assert r.status_code == 409 and _error(r) == "SUGERENCIA_EN_REVISION"


def test_ex08_descartar_sale_de_revision(conn, sesion, http, datos):
    sesion.expire_on_commit = False  # como en producción
    cid = _consulta(sesion, datos, E.REVISION_ANONIMIZACION)
    sid = _sugerencia(conn, cid, "Llamar al ⟦3811234567⟧ [F1].", ok=False)
    assert http.get(str(cid)).json()["sugerencias"][0]["texto"] is not None
    r = http.patch(f"{cid}/sugerencias/{sid}", {"accion": "DESCARTAR"})
    assert r.status_code == 200 and r.json()["estado"] == "EN_ANALISIS"
    # La misma respuesta HTTP ya trae la sugerencia actualizada y sin el texto marcado.
    sug = r.json()["sugerencias"][0]
    assert sug["estado"] == "DESCARTADA" and sug["texto"] is None and sug["anonimizacion_ok"] is False
    fila = _fila(conn, "SELECT texto, anonimizacion_ok FROM sugerencias WHERE id = :i", i=sid)
    assert fila.texto is None and fila.anonimizacion_ok is False


def test_en_revision_solo_se_descarta_la_sugerencia_marcada(conn, sesion, http, datos):
    cid = _consulta(sesion, datos, E.REVISION_ANONIMIZACION)
    revisada = _sugerencia(conn, cid)
    r = http.patch(f"{cid}/sugerencias/{revisada}", {"accion": "DESCARTAR"})
    assert r.status_code == 409 and _error(r) == "SUGERENCIA_NO_DISPONIBLE"
    assert _estado(conn, cid) == "REVISION_ANONIMIZACION"


def test_respuesta_http_de_cada_patch_trae_la_sugerencia_actualizada(conn, sesion, http, datos):
    sesion.expire_on_commit = False  # como `core/db.get_sessionmaker` en producción
    cid = _consulta(sesion, datos)
    sid = _sugerencia(conn, cid)
    # Cargar el detalle primero deja la sugerencia en la identidad de la sesión (como en producción).
    assert http.get(str(cid)).json()["sugerencias"][0]["estado"] == "GENERADA"
    r = http.patch(f"{cid}/sugerencias/{sid}", {"accion": "ACEPTAR"})
    assert r.json()["sugerencias"][0]["estado"] == "ACEPTADA"
    r = http.patch(f"{cid}/sugerencias/{sid}", {"accion": "DESCARTAR", "motivo": "m"})
    assert r.json()["sugerencias"][0]["estado"] == "DESCARTADA"

    cid2 = _consulta(sesion, datos, E.REVISION_ANONIMIZACION)
    sid2 = _sugerencia(conn, cid2, "Adjuntá el F-60 ⟦x⟧ [F1].", ok=False)
    assert http.get(str(cid2)).json()["sugerencias"][0]["anonimizacion_ok"] is False
    r = http.patch(f"{cid2}/sugerencias/{sid2}/anonimizacion", {"texto_revisado": "Adjuntá el F-60 [F1]."})
    sug = r.json()["sugerencias"][0]
    assert sug["texto"] == "Adjuntá el F-60 [F1]." and sug["anonimizacion_ok"] is True
    assert sug["estado"] == "GENERADA"


# ---------------------------------------------------------------------------- revisión EX-08
def test_ex08_revision_segura_libera(conn, sesion, http, datos, caplog):
    caplog.set_level(logging.DEBUG)
    cid = _consulta(sesion, datos, E.REVISION_ANONIMIZACION)
    sid = _sugerencia(conn, cid, f"Para el DNI ⟦{DNI_SINTETICO}⟧ adjuntá el F-60 [F1].", ok=False)
    r = http.patch(
        f"{cid}/sugerencias/{sid}/anonimizacion",
        {"texto_revisado": f"Para el DNI {DNI_SINTETICO} adjuntá el F-60 [F1]."},
    )
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "EN_ANALISIS"
    fila = _fila(conn, "SELECT texto, anonimizacion_ok FROM sugerencias WHERE id = :i", i=sid)
    assert fila.anonimizacion_ok is True and "<DNI>" in fila.texto and "⟦" not in fila.texto
    _sin_sensibles(fila.texto, caplog.text, json.dumps([list(map(str, f)) for f in _acciones(conn)]))
    assert "ANONIMIZACION_REVISADA" in [a for a, _, _ in _acciones(conn)]
    # Ya revisada: ahora se puede aceptar y usar.
    assert http.patch(f"{cid}/sugerencias/{sid}", {"accion": "ACEPTAR"}).status_code == 200
    r = http.patch(f"{cid}/sugerencias/{sid}/anonimizacion", {"texto_revisado": "x"})
    assert r.status_code == 409


def test_ex08_revision_insegura_422_y_no_libera(conn, sesion, http, datos, caplog):
    caplog.set_level(logging.DEBUG)
    cid = _consulta(sesion, datos, E.REVISION_ANONIMIZACION)
    marcado = "Revisar el CUIL ⟦x⟧ [F1]."
    sid = _sugerencia(conn, cid, marcado, ok=False)
    v = _version(conn, cid)
    r = http.patch(
        f"{cid}/sugerencias/{sid}/anonimizacion",
        {"texto_revisado": f"Revisar el CUIL {CUIL_DV_INVALIDO} [F1]."},
    )
    assert r.status_code == 422 and _error(r) == "ANONIMIZACION_INSEGURA"
    r = http.patch(f"{cid}/sugerencias/{sid}/anonimizacion", {"texto_revisado": marcado})
    assert r.status_code == 422 and _error(r) == "MARCAS_SIN_RESOLVER"
    fila = _fila(conn, "SELECT texto, anonimizacion_ok FROM sugerencias WHERE id = :i", i=sid)
    assert fila.texto == marcado and fila.anonimizacion_ok is False
    assert _estado(conn, cid) == "REVISION_ANONIMIZACION" and _version(conn, cid) == v
    _sin_sensibles(caplog.text, *http.respuestas)


def test_revision_con_consulta_en_otro_estado_409(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sid = _sugerencia(conn, cid, "⟦x⟧", ok=False)
    r = http.patch(f"{cid}/sugerencias/{sid}/anonimizacion", {"texto_revisado": "Texto limpio."})
    assert r.status_code == 409 and _error(r) == "TRANSICION_INVALIDA"


# ---------------------------------------------------------------------------- cierre y concurrencia
@pytest.mark.parametrize("estado", [E.ABIERTA, E.EN_ANALISIS, E.DERIVADA, E.CERRADA])
def test_cierre_solo_desde_respondida(conn, sesion, http, datos, estado):
    cid = _consulta(sesion, datos, estado)
    r = http.post(f"{cid}/cierre")
    assert r.status_code == 409 and _error(r) == "TRANSICION_INVALIDA"


def test_version_vieja_409_y_no_cambia_nada(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    v = _version(conn, cid)
    # Otro operador deriva primero con la versión vigente.
    http.usuario = datos.operador2
    assert (
        http.post(
            f"{cid}/derivaciones", {"area_destino_id": datos.sistemas, "motivo": "m", "version_esperada": v}
        ).status_code
        == 201
    )
    # El primero responde con la pantalla vieja.
    http.usuario = datos.operador1
    r = http.post(
        f"{cid}/respuesta",
        {
            "texto": "x",
            "origen": "MANUAL",
            "marca_codigo": "RESOLUCION_MANUAL",
            "motivo": "m",
            "version_esperada": v,
        },
    )
    assert r.status_code == 409 and _error(r) == "CONFLICTO_CONCURRENTE"
    assert _estado(conn, cid) == "DERIVADA"
    assert (
        conn.scalar(text("SELECT count(*) FROM respuestas_finales WHERE consulta_id = :c"), {"c": cid}) == 0
    )


def test_carrera_entre_lectura_y_update_revierte_todo(conn, sesion, http, datos, monkeypatch):
    cid = _consulta(sesion, datos)
    original = service.transicionar

    def con_carrera(session, consulta_id, destino, **kw):
        # Otro pedido cambia la versión justo antes del UPDATE condicionado.
        session.execute(text("UPDATE consultas SET version = version + 1 WHERE id = :i"), {"i": consulta_id})
        return original(session, consulta_id, destino, **kw)

    monkeypatch.setattr(service, "transicionar", con_carrera)
    r = http.post(
        f"{cid}/derivaciones",
        {"area_destino_id": datos.sistemas, "motivo": "m", "version_esperada": _version(conn, cid)},
    )
    assert r.status_code == 409 and _error(r) == "CONFLICTO_CONCURRENTE"
    assert conn.scalar(text("SELECT count(*) FROM derivaciones WHERE consulta_id = :c"), {"c": cid}) == 0
    assert "CONSULTA_DERIVADA" not in [a for a, _, _ in _acciones(conn)]


def test_supervisor_403_en_el_servicio_y_audita(conn, sesion, datos):
    cid = _consulta(sesion, datos)
    from app.modules.consultas.schemas import CierreConsulta

    with pytest.raises(AppError) as exc:
        service.cerrar(
            sesion, cid, CierreConsulta(), datos.supervisor, service.ContextoPedido("POST", "/api/v1/x")
        )
    assert exc.value.status_code == 403
    assert "ACCESO_DENEGADO" in [a for a, _, _ in _acciones(conn)]


# ---------------------------------------------------------------------------- revisión de la entrada
def _consulta_entrada_incompleta(sesion: Session, datos: SimpleNamespace) -> uuid.UUID:
    cid = _consulta(sesion, datos, E.ABIERTA, texto=f"No valida el CUIL {CUIL_DV_INVALIDO} del afiliado.")
    sesion.execute(text("UPDATE consultas SET estado = 'REVISION_ANONIMIZACION' WHERE id = :i"), {"i": cid})
    sesion.commit()
    return cid


def test_entrada_incompleta_revision_segura_pasa_a_en_analisis(conn, sesion, http, datos, caplog):
    caplog.set_level(logging.DEBUG)
    cid = _consulta_entrada_incompleta(sesion, datos)
    antes = http.get(str(cid)).json()
    assert antes["anonimizacion"]["completa"] is False
    assert antes["anonimizacion"]["revisada_manualmente"] is False
    r = http.patch(
        f"{cid}/anonimizacion",
        {"texto_revisado": "No valida el CUIL <CUIL> del afiliado.", "version_esperada": antes["version"]},
    )
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["estado"] == "EN_ANALISIS" and cuerpo["anonimizacion"]["completa"] is True
    assert cuerpo["texto_anonimizado"] == "No valida el CUIL <CUIL> del afiliado."
    assert cuerpo["anonimizacion"]["motivos"] == []
    assert cuerpo["anonimizacion"]["revisada_manualmente"] is True  # el front oculta "Pedir sugerencia"
    (fila,) = [f for f in _acciones(conn) if f[0] == "ANONIMIZACION_REVISADA"]
    assert fila[1] == str(cid)
    _sin_sensibles(caplog.text, json.dumps([list(map(str, f)) for f in _acciones(conn)]))
    # Desde ahí se resuelve a mano.
    r = http.post(
        f"{cid}/respuesta",
        {"texto": "x", "origen": "MANUAL", "marca_codigo": "RESOLUCION_MANUAL", "motivo": "m"},
    )
    assert r.status_code == 201
    # Ya no admite otra revisión de entrada.
    assert http.patch(f"{cid}/anonimizacion", {"texto_revisado": "x"}).status_code == 409


def test_entrada_incompleta_revision_insegura_422(conn, sesion, http, datos, caplog):
    caplog.set_level(logging.DEBUG)
    cid = _consulta_entrada_incompleta(sesion, datos)
    previo = conn.scalar(text("SELECT texto_anonimizado FROM consultas WHERE id = :i"), {"i": cid})
    v = _version(conn, cid)
    r = http.patch(f"{cid}/anonimizacion", {"texto_revisado": f"El CUIL {CUIL_DV_INVALIDO} sigue."})
    assert r.status_code == 422 and _error(r) == "ANONIMIZACION_INSEGURA"
    r = http.patch(f"{cid}/anonimizacion", {"texto_revisado": "Queda ⟦algo⟧."})
    assert r.status_code == 422 and _error(r) == "MARCAS_SIN_RESOLVER"
    assert _estado(conn, cid) == "REVISION_ANONIMIZACION" and _version(conn, cid) == v
    assert conn.scalar(text("SELECT texto_anonimizado FROM consultas WHERE id = :i"), {"i": cid}) == previo
    _sin_sensibles(caplog.text, *http.respuestas)


def test_revision_de_entrada_no_aplica_a_ex08_ni_a_otro_estado(conn, sesion, http, datos):
    # REVISION_ANONIMIZACION por EX-08 (entrada completa): va por el endpoint de la sugerencia.
    cid = _consulta(sesion, datos, E.REVISION_ANONIMIZACION)
    r = http.patch(f"{cid}/anonimizacion", {"texto_revisado": "Texto limpio."})
    assert r.status_code == 409 and _error(r) == "TRANSICION_INVALIDA"
    cid2 = _consulta(sesion, datos)
    assert http.patch(f"{cid2}/anonimizacion", {"texto_revisado": "Texto limpio."}).status_code == 409


def test_revision_de_entrada_supervisor_403(conn, sesion, http, datos):
    cid = _consulta_entrada_incompleta(sesion, datos)
    http.usuario = datos.supervisor
    assert http.patch(f"{cid}/anonimizacion", {"texto_revisado": "x"}).status_code == 403


def test_detalle_no_devuelve_sugerencia_cacheada_en_la_sesion(conn, sesion, datos):
    """Regresión del revisor: con `expire_on_commit=False`, un objeto `Sugerencia` vivo en la sesión no lo
    actualizan los UPDATE masivos; el detalle tiene que salir fresco igual (`expire_all` tras el commit)."""
    from app.modules.asistente.models import Sugerencia
    from app.modules.consultas.schemas import AccionSugerencia

    sesion.expire_on_commit = False
    cid = _consulta(sesion, datos)
    sid = _sugerencia(conn, cid)
    vivo = sesion.get(Sugerencia, sid)  # referencia fuerte: queda en el identity map
    assert vivo is not None and vivo.estado.value == "GENERADA"
    detalle = service.accionar_sugerencia(
        sesion,
        cid,
        sid,
        AccionSugerencia(accion="ACEPTAR"),
        datos.operador1,
        service.ContextoPedido("PATCH", "/x"),
    )
    assert detalle.sugerencias[0].estado.value == "ACEPTADA"


# ============================================================================ edición (ajuste 2026-12-05)
# `PATCH /consultas/{id}`: solo OPERADOR, en ABIERTA / PENDIENTE_SUGERENCIA / EN_ANALISIS; mismas
# validaciones que el alta; texto nuevo re-anonimizado (incompleto → REVISION_ANONIMIZACION); cambiar
# texto, fecha o módulo descarta las sugerencias GENERADA/ACEPTADA; auditoría CONSULTA_MODIFICADA solo
# con nombres de campos.
@pytest.mark.parametrize("perfil", ["SUPERVISOR", "REFERENTE", "ADMIN", "AUDITOR"])
def test_edicion_otro_perfil_403_y_audita(monkeypatch, perfil):
    auditados: list[str] = []
    monkeypatch.setattr(
        deps.service,
        "registrar_acceso_denegado",
        lambda session, usuario, perfiles, metodo, ruta, ip=None: auditados.append(metodo),
    )
    with TestClient(_app(lambda: _usuario(perfil)), raise_server_exceptions=False) as c:
        r = c.patch(f"{URL}/{uuid.uuid4()}", json={"asunto": "Otro asunto"}, headers=CSRF)
    assert r.status_code == 403 and r.json()["error"]["codigo"] == "SIN_PERMISO"
    assert auditados == ["PATCH"]


def test_edicion_sin_sesion_401_y_sin_csrf_403(client):
    with TestClient(_app(None), raise_server_exceptions=False) as c:
        assert c.patch(f"{URL}/{uuid.uuid4()}", json={}, headers=CSRF).status_code == 401
    r = client.patch(f"{URL}/{uuid.uuid4()}", json={}, headers={"Cookie": f"{NOMBRE_COOKIE}=x"})
    assert r.status_code == 403 and r.json()["error"]["codigo"] == "CSRF_INVALIDO"


@pytest.mark.parametrize(
    ("cuerpo", "campo"),
    [
        ({"texto": None}, "texto"),
        ({"asunto": "ab"}, "asunto"),
        ({"modulo_id": 0}, "modulo_id"),
        ({"texto": f"DNI {DNI_SINTETICO} \x00"}, "texto"),
        ({"estado": "CERRADA"}, None),  # campo desconocido: sin eco del nombre (`campo` null)
        ({"version_esperada": 0}, "version_esperada"),
    ],
)
def test_edicion_cuerpo_invalido_422_sin_eco(cuerpo, campo):
    with TestClient(_app(lambda: _usuario("OPERADOR")), raise_server_exceptions=False) as c:
        r = c.patch(f"{URL}/{uuid.uuid4()}", json=cuerpo, headers=CSRF)
    assert r.status_code == 422 and r.json()["error"]["campo"] == campo
    assert DNI_SINTETICO not in r.text


def _modificaciones(conn: Connection, cid: uuid.UUID) -> list[dict]:
    return [v for a, e, v in _acciones(conn) if a == "CONSULTA_MODIFICADA" and e == str(cid)]


def test_edicion_valida_actualiza_sube_version_y_audita_sin_valores(conn, sesion, http, datos, caplog):
    caplog.set_level(logging.DEBUG)
    cid = _consulta(sesion, datos, E.ABIERTA)
    otro_canal = _catalogo(conn, "CANAL", "EMAIL_T")
    v = _version(conn, cid)
    r = http.patch(
        str(cid),
        {
            "asunto": "Rechazo al validar",
            "canal_id": otro_canal,
            "solicitante": "Delegación 98 (ficticia)",
            "version_esperada": v,
        },
    )
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["asunto"], cuerpo["canal_id"], cuerpo["solicitante"]) == (
        "Rechazo al validar",
        otro_canal,
        "Delegación 98 (ficticia)",
    )
    assert cuerpo["estado"] == "ABIERTA" and cuerpo["version"] == v + 1 == _version(conn, cid)
    (detalle,) = _modificaciones(conn, cid)
    assert detalle == {
        "estado": "ABIERTA",
        "campo": ["asunto", "canal_id", "solicitante"],
        "cantidad": 0,
        "motivo_codigo": None,
    }
    volcado = json.dumps(detalle)
    assert "Rechazo" not in volcado and "Delegación" not in volcado
    _sin_sensibles(caplog.text)


def test_edicion_sin_cambios_no_audita_ni_sube_version(conn, sesion, http, datos):
    cid = _consulta(sesion, datos, E.EN_ANALISIS)
    v = _version(conn, cid)
    r = http.patch(str(cid), {"asunto": "Error al autorizar", "modulo_id": datos.modulo})
    assert r.status_code == 200 and r.json()["version"] == v
    assert _modificaciones(conn, cid) == []


@pytest.mark.parametrize("estado", [E.REVISION_ANONIMIZACION, E.DERIVADA, E.RESPONDIDA, E.CERRADA])
def test_edicion_en_estado_no_editable_409(conn, sesion, http, datos, estado):
    cid = _consulta(sesion, datos, estado)
    v = _version(conn, cid)
    r = http.patch(str(cid), {"asunto": "Otro asunto"})
    assert r.status_code == 409 and _error(r) == "TRANSICION_INVALIDA"
    assert _version(conn, cid) == v and _modificaciones(conn, cid) == []


def test_edicion_version_vieja_409_y_no_cambia_nada(conn, sesion, http, datos):
    cid = _consulta(sesion, datos, E.EN_ANALISIS)
    v = _version(conn, cid)
    r = http.patch(str(cid), {"asunto": "Otro asunto", "version_esperada": v - 1 if v > 1 else v + 5})
    assert r.status_code == 409 and _error(r) == "CONFLICTO_CONCURRENTE"
    assert conn.scalar(text("SELECT asunto FROM consultas WHERE id = :i"), {"i": cid}) == "Error al autorizar"


def test_edicion_carrera_entre_lectura_y_update_409(conn, sesion, http, datos, monkeypatch):
    cid = _consulta(sesion, datos, E.EN_ANALISIS)
    original = service._cambios_validados

    def y_otro_cambia(*args, **kwargs):
        conn.execute(text("UPDATE consultas SET version = version + 1 WHERE id = :i"), {"i": cid})
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "_cambios_validados", y_otro_cambia)
    r = http.patch(str(cid), {"asunto": "Otro asunto"})
    assert r.status_code == 409 and _error(r) == "CONFLICTO_CONCURRENTE"
    assert _modificaciones(conn, cid) == []


def test_edicion_asunto_con_datos_personales_422(conn, sesion, http, datos):
    cid = _consulta(sesion, datos, E.ABIERTA)
    v = _version(conn, cid)
    r = http.patch(str(cid), {"asunto": f"DNI {DNI_SINTETICO} no puede"})
    assert r.status_code == 422 and _error(r) == "ASUNTO_CON_DATOS_PERSONALES"
    assert r.json()["error"]["campo"] == "asunto" and DNI_SINTETICO not in r.text
    assert _version(conn, cid) == v


def test_edicion_validaciones_del_alta(conn, sesion, http, datos):
    from datetime import timedelta

    cid = _consulta(sesion, datos, E.ABIERTA)
    futura = (service.hoy_argentina() + timedelta(days=3)).isoformat()
    r = http.patch(str(cid), {"fecha_problema": futura})
    assert r.status_code == 422 and _error(r) == "FECHA_PROBLEMA_FUTURA"
    inactivo = _id(
        conn,
        "INSERT INTO modulos (codigo, nombre, activo) VALUES (:c, 'X', false) RETURNING id",
        c=f"X{uuid.uuid4().hex[:6]}".translate(str.maketrans("0123456789", "ghijklmnop")),
    )
    r = http.patch(str(cid), {"modulo_id": inactivo})
    assert r.status_code == 422 and _error(r) == "MODULO_INVALIDO"
    assert http.patch(str(cid), {"canal_id": 32000}).json()["error"]["codigo"] == "CANAL_INVALIDO"
    assert http.patch(str(cid), {"area_id": 32000}).json()["error"]["codigo"] == "AREA_INVALIDA"
    assert _modificaciones(conn, cid) == []


@pytest.mark.parametrize("estado_sugerencia", ["GENERADA", "ACEPTADA"])
def test_edicion_de_fecha_descarta_la_sugerencia_y_permite_repedir(
    conn, sesion, http, datos, estado_sugerencia
):
    cid = _consulta(sesion, datos, E.EN_ANALISIS)
    sid = _sugerencia(conn, cid, estado=estado_sugerencia)
    r = http.patch(str(cid), {"fecha_problema": "2025-11-03", "version_esperada": _version(conn, cid)})
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["estado"] == "EN_ANALISIS" and cuerpo["fecha_problema"] == "2025-11-03"
    assert [s["estado"] for s in cuerpo["sugerencias"]] == ["DESCARTADA"]
    fila = _fila(conn, "SELECT estado::text, motivo_descarte FROM sugerencias WHERE id = :i", i=sid)
    assert tuple(fila) == ("DESCARTADA", service.MOTIVO_DESCARTE_MODIFICADA)
    descarte = [v for a, e, v in _acciones(conn) if a == "SUGERENCIA_DESCARTADA" and e == str(sid)]
    assert descarte == [
        {
            "estado": "EN_ANALISIS",
            "estado_anterior": estado_sugerencia,
            "estado_nuevo": "DESCARTADA",
            "motivo_codigo": "CONSULTA_MODIFICADA",
        }
    ]
    (detalle,) = _modificaciones(conn, cid)
    assert detalle["campo"] == ["fecha_problema"] and detalle["cantidad"] == 1
    # La regla del re-pedido (asistente) ve que no queda ninguna sugerencia utilizable.
    from app.modules.asistente import service as asistente

    assert asistente._admite_repedir(sesion, cid)


def test_edicion_de_asunto_no_descarta_la_sugerencia(conn, sesion, http, datos):
    cid = _consulta(sesion, datos, E.EN_ANALISIS)
    sid = _sugerencia(conn, cid)
    assert http.patch(str(cid), {"asunto": "Otro asunto"}).status_code == 200
    assert conn.scalar(text("SELECT estado::text FROM sugerencias WHERE id = :i"), {"i": sid}) == "GENERADA"


@pytest.mark.parametrize("estado", [E.ABIERTA, E.PENDIENTE_SUGERENCIA, E.EN_ANALISIS])
def test_edicion_texto_incompleto_pasa_a_revision_y_se_destraba(conn, sesion, http, datos, estado, caplog):
    caplog.set_level(logging.DEBUG)
    cid = _consulta(sesion, datos, estado)
    sid = _sugerencia(conn, cid) if estado == E.EN_ANALISIS else None
    texto = f"Ahora el CUIL {CUIL_DV_INVALIDO} no valida."
    r = http.patch(str(cid), {"texto": texto, "version_esperada": _version(conn, cid)})
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["estado"] == "REVISION_ANONIMIZACION"
    assert cuerpo["texto_original"] == texto  # mismo lugar donde ya se guarda el original
    assert CUIL_DV_INVALIDO not in cuerpo["texto_anonimizado"] and "<CUIL>" in cuerpo["texto_anonimizado"]
    assert cuerpo["anonimizacion"]["completa"] is False
    assert "CUIL_DV_INVALIDO" in cuerpo["anonimizacion"]["motivos"]
    if sid is not None:
        assert (
            conn.scalar(text("SELECT estado::text FROM sugerencias WHERE id = :i"), {"i": sid})
            == "DESCARTADA"
        )
    (detalle,) = _modificaciones(conn, cid)
    assert detalle["campo"] == ["texto"] and detalle["motivo_codigo"] == "ANONIMIZACION_INCOMPLETA"
    cambio = [v for a, e, v in _acciones(conn) if a == "CONSULTA_ESTADO_CAMBIADO" and e == str(cid)][-1]
    assert (cambio["estado_anterior"], cambio["estado_nuevo"]) == (estado.value, "REVISION_ANONIMIZACION")
    # Se destraba con la revisión manual de la entrada (camino existente).
    r = http.patch(f"{cid}/anonimizacion", {"texto_revisado": "Ahora el CUIL <CUIL> no valida."})
    assert r.status_code == 200 and r.json()["estado"] == "EN_ANALISIS"
    assert r.json()["anonimizacion"]["revisada_manualmente"] is True
    # Editar el texto otra vez pierde la marca de revisión manual.
    r = http.patch(str(cid), {"texto": "Rechazo B-412 al autorizar."})
    assert r.json()["anonimizacion"]["revisada_manualmente"] is False
    _sin_sensibles(caplog.text, json.dumps([list(map(str, f)) for f in _acciones(conn)]))


def test_edicion_texto_completo_se_reanonimiza(conn, sesion, http, datos):
    cid = _consulta(sesion, datos, E.ABIERTA, texto=f"No valida el CUIL {CUIL_DV_INVALIDO}.")
    assert http.get(str(cid)).json()["anonimizacion"]["completa"] is False
    r = http.patch(str(cid), {"texto": f"Rechazo B-412 para el DNI {DNI_SINTETICO}."})
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["estado"] == "ABIERTA" and cuerpo["anonimizacion"]["completa"] is True
    assert cuerpo["texto_anonimizado"] == "Rechazo B-412 para el DNI <DNI>."
    assert cuerpo["anonimizacion"]["entidades"] == ["DNI"]


def test_edicion_supervisor_403_en_el_servicio(conn, sesion, datos):
    from app.modules.consultas.schemas import ConsultaModificar

    cid = _consulta(sesion, datos, E.ABIERTA)
    with pytest.raises(AppError) as exc:
        service.modificar_consulta(
            sesion,
            cid,
            ConsultaModificar(asunto="Otro asunto"),
            datos.supervisor,
            service.ContextoPedido("PATCH", "/api/v1/x"),
        )
    assert exc.value.status_code == 403
    assert "ACCESO_DENEGADO" in [a for a, _, _ in _acciones(conn)]


def test_edicion_inexistente_404(http):
    r = http.patch(str(uuid.uuid4()), {"asunto": "Otro asunto"})
    assert r.status_code == 404
