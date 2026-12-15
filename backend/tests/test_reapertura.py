"""`POST /consultas/{id}/reapertura`: "No se resolvió" (pedido de la desarrolladora, 2026-12-14)."""

import uuid

import pytest
from sqlalchemy import text

from app.modules.conocimiento import service as conocimiento_service
from app.modules.reportes import service as reportes_service
from tests.test_consultas_api import (
    CSRF,
    URL,
    _acciones,
    _Cliente,
    _consulta,
    _estado,
    _fila,
    _sugerencia,
    _usuario_db,
    conn,  # noqa: F401
    datos,  # noqa: F401
    engine,  # noqa: F401
    http,  # noqa: F401
    sesion,  # noqa: F401
)

MOTIVO = "La afiliada con DNI 30.111.222 sigue sin poder cargar la orden."


def _responder(http, cid, **cambios):  # noqa: F811
    cuerpo = {
        "texto": "Cargar el F-60.",
        "origen": "MANUAL",
        "marca_codigo": "RESOLUCION_MANUAL",
        "motivo": "m",
    }
    r = http.post(f"{cid}/respuesta", cuerpo | cambios)
    assert r.status_code == 201, r.text
    return r.json()


def _reabrir(http, cid, **cambios):  # noqa: F811
    return http.post(f"{cid}/reapertura", {"motivo": MOTIVO} | cambios)


def test_vuelve_a_analisis_conserva_la_respuesta_y_admite_otra(http, conn, sesion, datos):  # noqa: F811
    cid = _consulta(sesion, datos)
    primera = _responder(http, cid)["respuesta"]
    r = _reabrir(http, cid)
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d["estado"], d["respuesta"]) == ("EN_ANALISIS", None)
    (vieja,) = d["respuestas_descartadas"]
    assert (vieja["id"], vieja["texto"], vieja["motivo_descarte"]) == (
        primera["id"],
        "Cargar el F-60.",
        MOTIVO,
    )
    assert vieja["descartada_por"] == str(datos.operador1.id)

    d = _responder(http, cid, texto="Usar el F-61.")
    assert (d["estado"], d["respuesta"]["texto"]) == ("RESPONDIDA", "Usar el F-61.")
    assert len(d["respuestas_descartadas"]) == 1
    bandeja = http.c.get(URL, params={"tamano": 100}).json()["items"]
    assert [i["id"] for i in bandeja].count(str(cid)) == 1  # la descartada no duplica la fila


@pytest.mark.parametrize("origen", ["ACEPTADA", "CORREGIDA"])
def test_descarta_la_sugerencia_usada(http, conn, sesion, datos, origen):  # noqa: F811
    cid = _consulta(sesion, datos)
    sid = _sugerencia(conn, cid, "Cargar el F-60 [F1].")
    texto = "Cargar el F-60 [F1]." if origen == "ACEPTADA" else "Cargar el F-60 y avisar."
    _responder(http, cid, origen=origen, sugerencia_id=str(sid), texto=texto, marca_codigo=None, motivo=None)
    assert _reabrir(http, cid).status_code == 200
    assert _fila(conn, "SELECT estado::text FROM sugerencias WHERE id = :i", i=sid)[0] == "DESCARTADA"


@pytest.mark.parametrize("aprobado", [False, True])
def test_da_de_baja_el_caso_propuesto(http, conn, sesion, datos, aprobado):  # noqa: F811
    cid = _consulta(sesion, datos)
    rid = _responder(http, cid)["respuesta"]["id"]
    caso = _fila(conn, "SELECT id FROM conocimiento WHERE respuesta_id = :r", r=rid)[0]
    if aprobado:
        conn.execute(
            text("UPDATE conocimiento SET estado='APROBADA', indexado=true, aprobador_id=:s WHERE id=:i"),
            {"s": datos.supervisor.id, "i": caso},
        )
    r = _reabrir(http, cid)
    assert r.json()["respuestas_descartadas"][0]["conocimiento_estado"] == "DADA_DE_BAJA"
    assert tuple(_fila(conn, "SELECT estado::text, indexado FROM conocimiento WHERE id = :i", i=caso)) == (
        "DADA_DE_BAJA",
        False,
    )
    # Un trabajo de indexación que ya estaba en la cola no lo revive.
    assert not conocimiento_service.guardar_indice(sesion, caso, [0.0] * 1024, "bge-m3")


def test_audita_sin_el_motivo(http, conn, sesion, datos):  # noqa: F811
    cid = _consulta(sesion, datos)
    _responder(http, cid)
    _reabrir(http, cid)
    nuevas = [a for a in _acciones(conn) if a[0] in ("CONSULTA_REABIERTA", "CONOCIMIENTO_DADO_DE_BAJA")]
    assert [a[0] for a in nuevas] == ["CONSULTA_REABIERTA", "CONOCIMIENTO_DADO_DE_BAJA"]
    assert nuevas[0][2]["estado_nuevo"] == "EN_ANALISIS"
    assert "30.111.222" not in str(_acciones(conn)) and "F-60" not in str(_acciones(conn))


@pytest.mark.parametrize(
    "estado",
    ["ABIERTA", "PENDIENTE_SUGERENCIA", "EN_ANALISIS", "REVISION_ANONIMIZACION", "DERIVADA", "CERRADA"],
)
def test_solo_desde_respondida(http, conn, sesion, datos, estado):  # noqa: F811
    cid = _consulta(sesion, datos)
    conn.execute(
        text("UPDATE consultas SET estado = CAST(:e AS estado_consulta) WHERE id=:i"), {"e": estado, "i": cid}
    )
    r = _reabrir(http, cid)
    assert (r.status_code, r.json()["error"]["codigo"]) == (409, "TRANSICION_INVALIDA")
    assert _estado(conn, cid) == estado


def test_motivo_obligatorio_y_version(http, conn, sesion, datos):  # noqa: F811
    cid = _consulta(sesion, datos)
    version = _responder(http, cid)["version"]
    for malo in ({}, {"motivo": "   "}, {"motivo": "x" * 2001}):
        assert http.post(f"{cid}/reapertura", malo).status_code == 422
    r = _reabrir(http, cid, version_esperada=version - 1)
    assert r.json()["error"]["codigo"] == "CONFLICTO_CONCURRENTE"
    assert _estado(conn, cid) == "RESPONDIDA"
    assert _reabrir(http, cid, version_esperada=version).status_code == 200


def test_permisos(http, conn, sesion, datos):  # noqa: F811
    cid = _consulta(sesion, datos)
    _responder(http, cid)
    for usuario in (datos.supervisor, _usuario_db(conn, "REFERENTE"), _usuario_db(conn, "AUDITOR")):
        with _Cliente(sesion, usuario).c as c:  # el supervisor, porque no la registró
            assert c.post(f"{URL}/{cid}/reapertura", json={"motivo": "m"}, headers=CSRF).status_code == 403
    assert _reabrir(http, uuid.uuid4()).status_code == 404
    assert _estado(conn, cid) == "RESPONDIDA"


def test_tablero_cuenta_reabiertas_una_vez_y_solo_la_respuesta_vigente(http, sesion, datos):  # noqa: F811
    antes = reportes_service.indicadores(sesion, None, None)
    cid = _consulta(sesion, datos)
    for _ in range(2):
        _responder(http, cid)
        _reabrir(http, cid)
    d = reportes_service.indicadores(sesion, None, None)
    assert d.reabiertas.cantidad == antes.reabiertas.cantidad + 1
    assert d.respondidas == antes.respondidas


def test_bandeja_avisa_retorno_de_nivel_2(http, sesion, datos):  # noqa: F811
    cid = _consulta(sesion, datos)

    def marca() -> bool:
        items = http.c.get(URL, params={"tamano": 100}).json()["items"]
        return next(i["con_retorno_nivel2"] for i in items if i["id"] == str(cid))

    d = http.post(f"{cid}/derivaciones", {"area_destino_id": datos.sistemas, "motivo": "m"}).json()
    assert marca() is False
    http.patch(f"{cid}/derivaciones/{d['derivaciones'][0]['id']}", {"respuesta_nivel_2": "Listo."})
    assert marca() is True
