"""Pedidos del 2026-12-14: tablero (T-27), auditoría con nombres, supervisor que atiende sus consultas
y reintento de la indexación."""

import uuid
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.db import get_db
from app.core.errors import AppError, registrar_manejadores
from app.modules.auditoria import router as auditoria_router
from app.modules.auditoria import service as auditoria_service
from app.modules.auditoria.acciones import Accion
from app.modules.conocimiento import router as conocimiento_router
from app.modules.consultas import router as consultas_router
from app.modules.documentacion import router as documentacion_router
from app.modules.documentacion import service as documentacion_service
from app.modules.documentacion.models import EstadoVersion
from app.modules.reportes import router as reportes_router
from app.modules.reportes import service as reportes_service
from app.modules.seguridad import deps
from tests.test_consultas_api import (
    CSRF,
    DNI_SINTETICO,
    URL,
    _acciones,
    _consulta,
    _estado,
    _sugerencia,
    _usuario,
    conn,  # noqa: F401
    datos,  # noqa: F401
    engine,  # noqa: F401
    sesion,  # noqa: F401
)

INDICADORES = "/api/v1/indicadores"


def _cliente(usuario, db=None) -> TestClient:
    app = FastAPI()
    registrar_manejadores(app)
    for modulo in (
        auditoria_router,
        consultas_router,
        conocimiento_router,
        documentacion_router,
        reportes_router,
    ):
        app.include_router(modulo.router, prefix="/api/v1")
    if usuario is not None:
        app.dependency_overrides[deps.require_sesion] = lambda: usuario
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app, raise_server_exceptions=False)


# ============================================================================ permisos (sin base)
def test_sin_sesion_401():
    c = _cliente(None)
    for ruta in (INDICADORES, f"{INDICADORES}/faltantes", "/api/v1/auditoria/usuarios"):
        assert c.get(ruta).status_code == 401
    assert c.post(f"/api/v1/versiones/{uuid.uuid4()}/reintento", headers=CSRF).status_code == 401


@pytest.mark.parametrize("perfil", ["OPERADOR", "SUPERVISOR", "REFERENTE", "ADMIN", "AUDITOR"])
def test_cada_endpoint_nuevo_es_solo_de_su_perfil(monkeypatch, perfil):
    auditados: list[str] = []
    monkeypatch.setattr(deps.service, "registrar_acceso_denegado", lambda *a, **k: auditados.append(perfil))
    c = _cliente(_usuario(perfil))
    pedidos = {
        "SUPERVISOR": [lambda: c.get(INDICADORES), lambda: c.get(f"{INDICADORES}/faltantes")],
        "AUDITOR": [lambda: c.get("/api/v1/auditoria/usuarios")],
        "REFERENTE": [lambda: c.post(f"/api/v1/versiones/{uuid.uuid4()}/reintento", headers=CSRF)],
    }
    ajenos = [p for duenio, lista in pedidos.items() if duenio != perfil for p in lista]
    assert {p().status_code for p in ajenos} == {403}
    assert len(auditados) == len(ajenos)


# ============================================================================ tablero
@pytest.fixture
def limpia(conn):  # noqa: F811
    """El tablero cuenta toda la base: se parte de cero dentro de la transacción del test."""
    conn.execute(text("DELETE FROM fuentes_citadas"))
    for tabla in (
        "controles_posteriores",
        "conocimiento",
        "respuestas_finales",
        "sugerencias",
        "derivaciones",
    ):
        conn.execute(text(f"DELETE FROM {tabla}"))
    conn.execute(text("DELETE FROM consultas"))


def test_tablero_sin_consultas_no_divide_por_cero(limpia, sesion, datos):  # noqa: F811
    r = _cliente(datos.supervisor, sesion).get(INDICADORES)
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["total"] == 0 and cuerpo["minutos_medios_respuesta"] is None
    assert cuerpo["aceptadas"] == cuerpo["derivadas"] == {"cantidad": 0, "porcentaje": None}
    assert set(cuerpo["por_estado"].values()) == {0}


def test_tablero_cuenta_estados_origen_tiempo_y_derivadas(limpia, conn, sesion, datos):  # noqa: F811
    ids = [_consulta(sesion, datos) for _ in range(4)]
    for cid, origen, minutos in ((ids[0], "ACEPTADA", 10), (ids[1], "CORREGIDA", 20)):
        conn.execute(
            text(
                "INSERT INTO respuestas_finales (consulta_id, texto, origen, operador_id, fecha_envio) "
                "SELECT id, 'r', CAST(:o AS origen_respuesta), operador_id, "
                "fecha_registro + make_interval(mins => :m) FROM consultas WHERE id = :i"
            ),
            {"o": origen, "m": minutos, "i": cid},
        )
        conn.execute(text("UPDATE consultas SET estado = 'RESPONDIDA' WHERE id = :i"), {"i": cid})
    for _ in range(2):  # dos derivaciones de la misma consulta cuentan una vez
        conn.execute(
            text("INSERT INTO derivaciones (consulta_id, area_destino_id, motivo) VALUES (:i, :a, 'm')"),
            {"i": ids[2], "a": datos.sistemas},
        )
    r = reportes_service.indicadores(sesion, None, None)
    assert (r.total, r.respondidas, r.minutos_medios_respuesta) == (4, 2, 15.0)
    assert r.por_estado["RESPONDIDA"] == 2 and r.por_estado["EN_ANALISIS"] == 2
    assert (r.aceptadas.cantidad, r.aceptadas.porcentaje) == (1, 50.0)
    assert (r.derivadas.cantidad, r.derivadas.porcentaje) == (1, 25.0)


def test_tablero_periodo_en_dias_completos_de_argentina(limpia, conn, sesion, datos):  # noqa: F811
    cid = _consulta(sesion, datos)
    # 10/12 a las 23:30 de Argentina (ya es 11/12 en UTC).
    conn.execute(
        text("UPDATE consultas SET fecha_registro = '2026-12-10T23:30:00-03:00' WHERE id = :i"), {"i": cid}
    )
    dia = reportes_service.indicadores
    assert dia(sesion, date(2026, 12, 10), date(2026, 12, 10)).total == 1
    assert dia(sesion, date(2026, 12, 11), None).total == 0
    assert dia(sesion, None, date(2026, 12, 9)).total == 0
    assert dia(sesion, None, date.max).total == 1


def test_tablero_fechas_invertidas_o_invalidas_422(sesion, datos):  # noqa: F811
    c = _cliente(datos.supervisor, sesion)
    for ruta in (INDICADORES, f"{INDICADORES}/faltantes"):
        r = c.get(ruta, params={"desde": "2026-12-10", "hasta": "2026-12-01"})
        assert r.status_code == 422 and r.json()["error"]["campo"] == "hasta"
        assert c.get(ruta, params={"desde": "ayer"}).status_code == 422


def test_faltantes_usa_la_ultima_sugerencia_y_no_expone_textos(limpia, conn, sesion, datos):  # noqa: F811
    sin_doc, baja, resuelta, buena = (_consulta(sesion, datos) for _ in range(4))
    _sugerencia(conn, sin_doc, None, sin_informacion=True)
    _sugerencia(conn, baja, avisos=["BAJA_CONFIANZA"])
    _sugerencia(conn, buena)
    vieja = _sugerencia(conn, resuelta, None, sin_informacion=True)
    conn.execute(
        text("UPDATE sugerencias SET creado_en = creado_en - interval '1 hour' WHERE id = :i"), {"i": vieja}
    )
    _sugerencia(conn, resuelta)  # al volver a pedir, encontró
    r = _cliente(datos.supervisor, sesion).get(f"{INDICADORES}/faltantes")
    assert r.status_code == 200
    assert r.json()["total"] == 2
    motivos = {i["consulta_id"]: i["motivo"] for i in r.json()["items"]}
    assert motivos == {str(sin_doc): "SIN_DOCUMENTACION", str(baja): "BAJA_CONFIANZA"}
    assert DNI_SINTETICO not in r.text and "B-412" not in r.text


# ============================================================================ auditoría con nombres
def test_auditoria_trae_nombre_y_lista_de_usuarios(sesion, datos):  # noqa: F811
    auditoria_service.registrar(sesion, accion=Accion.LOGOUT, usuario_id=datos.operador1.id)
    auditoria_service.registrar(sesion, accion=Accion.VERSION_PROCESADA)
    c = _cliente(_usuario("AUDITOR"), sesion)
    items = c.get("/api/v1/auditoria", params={"tamano": 2}).json()["items"]
    assert [i["usuario_nombre"] for i in items] == [None, "Usuario ficticio"]
    usuarios = c.get("/api/v1/auditoria/usuarios").json()
    assert {"id": str(datos.operador1.id), "nombre": "Usuario ficticio"} in usuarios


# ============================================================================ supervisor: solo las suyas
def _alta(datos):  # noqa: F811
    return {
        "fecha_problema": "2026-01-10",
        "canal_id": datos.canal,
        "area_id": datos.area,
        "modulo_id": datos.modulo,
        "solicitante": "Delegación 99 (ficticia)",
        "asunto": "Error al autorizar",
        "texto": "Error B-412 al autorizar.",
    }


def test_supervisor_registra_y_resuelve_su_consulta(conn, sesion, datos):  # noqa: F811
    c = _cliente(datos.supervisor, sesion)
    r = c.post(URL, json=_alta(datos), headers=CSRF)
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    assert r.json()["operador_id"] == str(datos.supervisor.id)
    conn.execute(text("UPDATE consultas SET estado = 'EN_ANALISIS' WHERE id = :i"), {"i": cid})
    cuerpo = {
        "texto": "Adjuntar el formulario F-60.",
        "origen": "MANUAL",
        "marca_codigo": "RESOLUCION_MANUAL",
        "motivo": "Lo resolví a mano.",
    }
    r = c.post(f"{URL}/{cid}/respuesta", json=cuerpo, headers=CSRF)
    assert r.status_code == 201, r.text
    assert c.post(f"{URL}/{cid}/cierre", headers=CSRF).status_code == 200
    assert _estado(conn, uuid.UUID(cid)) == "CERRADA"
    # Principio 8: el caso que propuso él no lo puede aprobar él.
    caso = conn.scalar(
        text("SELECT c.id FROM conocimiento c WHERE c.autor_id = :u"), {"u": datos.supervisor.id}
    )
    if caso is not None:
        r = c.post(f"/api/v1/conocimiento/{caso}/aprobar", headers=CSRF)
        assert r.status_code == 403
    else:
        pytest.fail("la resolución manual tenía que proponer un caso")


def test_supervisor_no_actua_sobre_la_de_otro_y_se_audita(conn, sesion, datos):  # noqa: F811
    cid = _consulta(sesion, datos)
    c = _cliente(datos.supervisor, sesion)
    assert c.get(f"{URL}/{cid}").status_code == 200  # la sigue viendo
    pedidos = [
        c.patch(f"{URL}/{cid}", json={"asunto": "Otro asunto"}, headers=CSRF),
        c.post(f"{URL}/{cid}/cierre", headers=CSRF),
        c.post(
            f"{URL}/{cid}/derivaciones",
            json={"area_destino_id": datos.sistemas, "motivo": "m"},
            headers=CSRF,
        ),
    ]
    assert [r.status_code for r in pedidos] == [403] * 3
    assert _estado(conn, cid) == "EN_ANALISIS"
    assert [a[0] for a in _acciones(conn)[-3:]] == ["ACCESO_DENEGADO"] * 3


def test_operador_sigue_actuando_sobre_la_del_supervisor(sesion, datos):  # noqa: F811
    cid = _cliente(datos.supervisor, sesion).post(URL, json=_alta(datos), headers=CSRF).json()["id"]
    r = _cliente(datos.operador1, sesion).patch(f"{URL}/{cid}", json={"asunto": "Otro asunto"}, headers=CSRF)
    assert r.status_code == 200


# ============================================================================ reintento de la indexación
@pytest.fixture
def version(conn, datos):  # noqa: F811
    """Versión `PARA_REVISION` de un documento ficticio."""
    sec = conn.scalar(
        text("INSERT INTO secciones (modulo_id, nombre) VALUES (:m, 'S') RETURNING id"), {"m": datos.modulo}
    )
    tipo = conn.scalar(
        text("INSERT INTO catalogos (tipo, codigo, nombre) VALUES ('TIPO_DOCUMENTO', :c, 'M') RETURNING id"),
        {"c": f"T{uuid.uuid4().hex[:8]}"},
    )
    doc = conn.scalar(
        text(
            "INSERT INTO documentos (seccion_id, tipo_documento_id, titulo) VALUES (:s, :t, 'Manual') RETURNING id"
        ),
        {"s": sec, "t": tipo},
    )
    vid = conn.scalar(
        text(
            "INSERT INTO documento_versiones "
            "(documento_id, numero, vigencia_desde, formato, ruta_archivo, hash_sha256, estado, motivo_revision) "
            "VALUES (:d, 1, '2026-01-01', 'pdf', 'a/b.pdf', :h, 'PARA_REVISION', 'Se cortó.') RETURNING id"
        ),
        {"d": doc, "h": uuid.uuid4().hex * 2},
    )
    return SimpleNamespace(id=vid, referente=_referente(conn))


def _referente(conexion):
    from tests.test_consultas_api import _usuario_db

    return _usuario_db(conexion, "REFERENTE")


def _trabajos(conexion, version_id) -> int:
    return conexion.scalar(
        text("SELECT count(*) FROM trabajos WHERE ref_id = :v AND estado = 'PENDIENTE'"), {"v": version_id}
    )


def test_reintento_encola_una_sola_vez_y_audita(conn, sesion, version):  # noqa: F811
    c = _cliente(version.referente, sesion)
    url = f"/api/v1/versiones/{version.id}/reintento"
    r = c.post(url, headers=CSRF)
    assert r.status_code == 200, r.text
    assert (r.json()["estado"], r.json()["motivo_revision"]) == ("CARGADA", None)
    assert _trabajos(conn, version.id) == 1
    accion, entidad_id, detalle = _acciones(conn)[-1]
    assert (accion, entidad_id, detalle["estado_nuevo"]) == (
        "VERSION_REINTENTADA",
        str(version.id),
        "CARGADA",
    )
    r = c.post(url, headers=CSRF)  # doble clic
    assert (r.status_code, r.json()["error"]["codigo"]) == (409, "VERSION_NO_REINTENTABLE")
    assert _trabajos(conn, version.id) == 1


@pytest.mark.parametrize("estado", [e for e in EstadoVersion if e is not EstadoVersion.PARA_REVISION])
def test_reintento_solo_desde_para_revision(conn, sesion, version, estado):  # noqa: F811
    conn.execute(
        text("UPDATE documento_versiones SET estado = CAST(:e AS estado_version) WHERE id = :i"),
        {"e": estado.value, "i": version.id},
    )
    with pytest.raises(AppError) as exc:
        documentacion_service.reintentar_ingesta(sesion, version.id, version.referente.id)
    assert (exc.value.status_code, exc.value.codigo) == (409, "VERSION_NO_REINTENTABLE")
    assert _trabajos(conn, version.id) == 0


def test_reintento_inexistente_404(sesion, datos):  # noqa: F811
    r = _cliente(_usuario("REFERENTE"), sesion).post(
        f"/api/v1/versiones/{uuid.uuid4()}/reintento", headers=CSRF
    )
    assert r.status_code == 404
