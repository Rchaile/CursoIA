"""QA de T-21 (agente qa-pruebas): intenta romper respuesta final, marcas, cierre, derivación, retorno y EX-08.

Comportamiento esperado según docs/04, docs/05 ("Resolución, derivación y cierre"), docs/06, docs/07 y docs/10
(CP-05, CP-06, CP-10). Solo datos sintéticos. Sin `AIMA_TEST_DATABASE_URL` los tests con base se saltean.
"""

# ruff: noqa: F811, F401  (los fixtures de test_consultas_api se importan por nombre)

import json
import logging
import threading
import uuid
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import registrar_manejadores
from app.modules.conocimiento import service as conocimiento_service
from app.modules.consultas import router as modulo_router
from app.modules.consultas import service
from app.modules.seguridad import deps
from app.modules.seguridad.cookie import NOMBRE_COOKIE
from tests.test_consultas_api import (  # noqa: F401  (fixtures reutilizadas)
    CSRF,
    CUIL_SINTETICO,
    DNI_SIN_PUNTOS,
    DNI_SINTETICO,
    SENSIBLES,
    RAIZ_BACKEND,
    URL,
    E,
    _acciones,
    _app,
    _catalogo,
    _consulta,
    _error,
    _estado,
    _fila,
    _sin_sensibles,
    _sugerencia,
    _usuario,
    _usuario_db,
    _version,
    conn,
    datos,
    engine,
    http,
    sesion,
)

NOMBRE_SINTETICO = "María Gómez"
TEXTO_CON_NOMBRE = (
    f"Error B-412 para la afiliada {NOMBRE_SINTETICO} con DNI {DNI_SINTETICO} y CUIL {CUIL_SINTETICO}."
)
MARCA_UNICA = "ZZTEXTOLIBREUNICO"


def _n(conn, sql, **p):
    return conn.scalar(text(sql), p)


def _cant_acc(conn, accion):
    return _n(conn, "SELECT count(*) FROM auditoria WHERE accion = :a", a=accion)


def _manual(**extra):
    return {
        "texto": "Se resolvió.",
        "origen": "MANUAL",
        "marca_codigo": "RESOLUCION_MANUAL",
        "motivo": "m",
        **extra,
    }


def _derivar(http, datos, cid, **extra):
    return http.post(f"{cid}/derivaciones", {"area_destino_id": datos.sistemas, "motivo": "m", **extra})


def _sin_cambios(conn, cid, estado):
    assert _estado(conn, cid) == estado
    assert _n(conn, "SELECT count(*) FROM respuestas_finales WHERE consulta_id = :c", c=cid) == 0


# ============================================================================ saltos de estado ilegales
@pytest.mark.parametrize(
    "estado", [E.ABIERTA, E.EN_ANALISIS, E.PENDIENTE_SUGERENCIA, E.DERIVADA, E.REVISION_ANONIMIZACION]
)
def test_cerrar_sin_responder_409(conn, sesion, http, datos, estado):
    cid = _consulta(sesion, datos, estado)
    v = _version(conn, cid)
    antes = _cant_acc(conn, "CONSULTA_CERRADA")
    r = http.post(f"{cid}/cierre")
    assert r.status_code == 409 and _error(r) == "TRANSICION_INVALIDA"
    assert _estado(conn, cid) == estado.value and _version(conn, cid) == v
    assert _n(conn, "SELECT fecha_cierre FROM consultas WHERE id = :c", c=cid) is None
    assert _cant_acc(conn, "CONSULTA_CERRADA") == antes


def test_cerrar_dos_veces_y_responder_cerrada(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    assert http.post(f"{cid}/respuesta", _manual()).status_code == 201
    assert http.post(f"{cid}/cierre").status_code == 200
    r = http.post(f"{cid}/cierre")
    assert r.status_code == 409 and _error(r) == "TRANSICION_INVALIDA"
    r = http.post(f"{cid}/respuesta", _manual())
    assert r.status_code == 409
    assert _n(conn, "SELECT count(*) FROM respuestas_finales WHERE consulta_id = :c", c=cid) == 1
    # Una sola fila CONSULTA_CERRADA por consulta y sin CONSULTA_ESTADO_CAMBIADO duplicado para el cierre.
    filas = conn.execute(
        text(
            "SELECT accion, valor_nuevo FROM auditoria WHERE entidad_id = :c AND accion = 'CONSULTA_CERRADA'"
        ),
        {"c": str(cid)},
    ).all()
    assert len(filas) == 1


@pytest.mark.parametrize("estado", [E.ABIERTA, E.DERIVADA, E.RESPONDIDA, E.CERRADA, E.REVISION_ANONIMIZACION])
@pytest.mark.parametrize("origen", ["MANUAL", "NIVEL_2"])
def test_responder_en_estado_prohibido_409(conn, sesion, http, datos, estado, origen):
    cid = _consulta(sesion, datos, estado)
    cuerpo = _manual() if origen == "MANUAL" else {"texto": "t", "origen": "NIVEL_2"}
    antes = _cant_acc(conn, "RESPUESTA_REGISTRADA")
    r = http.post(f"{cid}/respuesta", cuerpo)
    assert r.status_code == 409 and _error(r) == "TRANSICION_INVALIDA"
    assert _estado(conn, cid) == estado.value
    assert _n(conn, "SELECT count(*) FROM respuestas_finales WHERE consulta_id = :c", c=cid) == 0
    assert _cant_acc(conn, "RESPUESTA_REGISTRADA") == antes


def test_responder_estando_derivada_tras_derivar(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    assert _derivar(http, datos, cid).status_code == 201
    r = http.post(f"{cid}/respuesta", _manual())
    assert r.status_code == 409 and _error(r) == "TRANSICION_INVALIDA"
    _sin_cambios(conn, cid, "DERIVADA")


def test_retorno_sin_derivacion_404(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    r = http.patch(f"{cid}/derivaciones/{uuid.uuid4()}", {"respuesta_nivel_2": "r"})
    assert r.status_code == 404
    assert _estado(conn, cid) == "EN_ANALISIS"


def test_retorno_con_derivacion_de_otra_consulta_404(conn, sesion, http, datos):
    a = _consulta(sesion, datos)
    b = _consulta(sesion, datos)
    der_a = _derivar(http, datos, a).json()["derivaciones"][0]["id"]
    assert _derivar(http, datos, b).status_code == 201
    r = http.patch(f"{b}/derivaciones/{der_a}", {"respuesta_nivel_2": "r"})
    assert r.status_code == 404
    # Ninguna de las dos cambió: la derivación de A sigue sin retorno y B sigue DERIVADA.
    assert _estado(conn, a) == "DERIVADA" and _estado(conn, b) == "DERIVADA"
    assert _n(conn, "SELECT fecha_retorno FROM derivaciones WHERE id = :d", d=der_a) is None


def test_retorno_dos_veces_y_con_consulta_no_derivada(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    der = _derivar(http, datos, cid).json()["derivaciones"][0]["id"]
    assert http.patch(f"{cid}/derivaciones/{der}", {"respuesta_nivel_2": "uno"}).status_code == 200
    r = http.patch(f"{cid}/derivaciones/{der}", {"respuesta_nivel_2": "dos"})
    assert r.status_code == 409
    assert _n(conn, "SELECT respuesta_nivel_2 FROM derivaciones WHERE id = :d", d=der) == "uno"
    # Segunda derivación: el retorno de la primera no se puede pisar y el de la segunda sí funciona.
    r2 = _derivar(http, datos, cid)
    assert r2.status_code == 201 and len(r2.json()["derivaciones"]) == 2
    r = http.patch(f"{cid}/derivaciones/{der}", {"respuesta_nivel_2": "tres"})
    assert r.status_code == 409
    assert _estado(conn, cid) == "DERIVADA"


def test_retorno_con_consulta_fuera_de_derivada_409(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    der = _derivar(http, datos, cid).json()["derivaciones"][0]["id"]
    sesion.execute(text("UPDATE consultas SET estado = 'EN_ANALISIS' WHERE id = :c"), {"c": cid})
    sesion.commit()
    r = http.patch(f"{cid}/derivaciones/{der}", {"respuesta_nivel_2": "r"})
    assert r.status_code == 409 and _error(r) == "TRANSICION_INVALIDA"
    assert _n(conn, "SELECT fecha_retorno FROM derivaciones WHERE id = :d", d=der) is None


@pytest.mark.parametrize("estado", [E.ABIERTA, E.RESPONDIDA, E.CERRADA, E.REVISION_ANONIMIZACION])
def test_derivar_desde_estado_ilegal_409_sin_derivacion(conn, sesion, http, datos, estado):
    cid = _consulta(sesion, datos, estado)
    r = _derivar(http, datos, cid)
    assert r.status_code == 409
    assert _n(conn, "SELECT count(*) FROM derivaciones WHERE consulta_id = :c", c=cid) == 0


def test_derivar_dos_veces_seguidas_409(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    assert _derivar(http, datos, cid).status_code == 201
    assert _derivar(http, datos, cid).status_code == 409
    assert _n(conn, "SELECT count(*) FROM derivaciones WHERE consulta_id = :c", c=cid) == 1


def test_derivar_area_inexistente_o_inactiva(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    for area in (datos.area, datos.canal, 30_000):  # ítems de otro catálogo e inexistente
        r = http.post(f"{cid}/derivaciones", {"area_destino_id": area, "motivo": "m"})
        assert r.status_code == 422 and _error(r) == "AREA_DESTINO_INVALIDA"
    sesion.execute(text("UPDATE catalogos SET activo = false WHERE id = :i"), {"i": datos.sistemas})
    sesion.commit()
    r = _derivar(http, datos, cid)
    assert r.status_code == 422 and _error(r) == "AREA_DESTINO_INVALIDA"
    assert _estado(conn, cid) == "EN_ANALISIS"


def test_sugerencia_de_otra_consulta_404_en_patch_y_respuesta(conn, sesion, http, datos):
    a = _consulta(sesion, datos)
    b = _consulta(sesion, datos)
    sug_b = _sugerencia(conn, b)
    r = http.patch(f"{a}/sugerencias/{sug_b}", {"accion": "ACEPTAR"})
    assert r.status_code == 404
    r = http.patch(f"{a}/sugerencias/{sug_b}", {"accion": "DESCARTAR"})
    assert r.status_code == 404
    r = http.patch(f"{a}/sugerencias/{sug_b}/anonimizacion", {"texto_revisado": "x"})
    assert r.status_code in (404, 409)
    for origen in ("ACEPTADA", "CORREGIDA"):
        r = http.post(
            f"{a}/respuesta",
            {
                "texto": "Adjuntá el Formulario F-60 [F1]." + (" extra" if origen == "CORREGIDA" else ""),
                "origen": origen,
                "sugerencia_id": str(sug_b),
            },
        )
        assert r.status_code == 404, r.text
    _sin_cambios(conn, a, "EN_ANALISIS")
    assert _n(conn, "SELECT estado::text FROM sugerencias WHERE id = :s", s=sug_b) == "GENERADA"


def test_sugerencia_inexistente_404(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    assert http.patch(f"{cid}/sugerencias/{uuid.uuid4()}", {"accion": "ACEPTAR"}).status_code == 404
    r = http.post(
        f"{cid}/respuesta", {"texto": "t", "origen": "ACEPTADA", "sugerencia_id": str(uuid.uuid4())}
    )
    assert r.status_code == 404


# ============================================================================ origen / texto / marcas
def test_aceptada_texto_distinto_422_y_corregida_igual_422(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sug = _sugerencia(conn, cid, "Adjuntá el Formulario F-60 [F1].")
    r = http.post(
        f"{cid}/respuesta",
        {"texto": "Adjuntá el Formulario F-61 [F1].", "origen": "ACEPTADA", "sugerencia_id": str(sug)},
    )
    assert r.status_code == 422 and _error(r) == "ORIGEN_INCONSISTENTE"
    r = http.post(
        f"{cid}/respuesta",
        {"texto": "Adjuntá el Formulario F-60 [F1].", "origen": "CORREGIDA", "sugerencia_id": str(sug)},
    )
    assert r.status_code == 422 and _error(r) == "ORIGEN_INCONSISTENTE"
    # Solo espacios en los bordes cuentan como igual (strip) -> CORREGIDA igual sigue siendo 422.
    r = http.post(
        f"{cid}/respuesta",
        {"texto": "  Adjuntá el Formulario F-60 [F1].  ", "origen": "CORREGIDA", "sugerencia_id": str(sug)},
    )
    assert r.status_code == 422
    _sin_cambios(conn, cid, "EN_ANALISIS")
    assert _n(conn, "SELECT estado::text FROM sugerencias WHERE id = :s", s=sug) == "GENERADA"


def test_aceptada_y_corregida_sin_sugerencia_id_422(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    for origen in ("ACEPTADA", "CORREGIDA"):
        r = http.post(f"{cid}/respuesta", {"texto": "t", "origen": origen})
        assert r.status_code == 422 and _error(r) == "ORIGEN_INCONSISTENTE"
    _sin_cambios(conn, cid, "EN_ANALISIS")


@pytest.mark.parametrize("origen", ["MANUAL", "NIVEL_2"])
def test_manual_o_nivel2_con_sugerencia_id_422(conn, sesion, http, datos, origen):
    cid = _consulta(sesion, datos)
    sug = _sugerencia(conn, cid)
    cuerpo = _manual() if origen == "MANUAL" else {"texto": "t", "origen": "NIVEL_2"}
    r = http.post(f"{cid}/respuesta", {**cuerpo, "sugerencia_id": str(sug)})
    assert r.status_code == 422
    _sin_cambios(conn, cid, "EN_ANALISIS")


@pytest.mark.parametrize("estado_sug", ["DESCARTADA", "CORREGIDA"])
def test_usar_sugerencia_descartada_o_corregida_409(conn, sesion, http, datos, estado_sug):
    cid = _consulta(sesion, datos)
    sug = _sugerencia(conn, cid, estado=estado_sug)
    r = http.post(
        f"{cid}/respuesta",
        {"texto": "Adjuntá el Formulario F-60 [F1].", "origen": "ACEPTADA", "sugerencia_id": str(sug)},
    )
    assert r.status_code == 409
    _sin_cambios(conn, cid, "EN_ANALISIS")


def test_sugerencia_sin_texto_o_ex01_no_se_usa(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    s_ex01 = _sugerencia(
        conn, cid, "No encontré documentación que sustente una respuesta.", sin_informacion=True
    )
    s_nulo = _sugerencia(conn, cid, None)
    for s in (s_ex01, s_nulo):
        r = http.post(f"{cid}/respuesta", {"texto": "t", "origen": "CORREGIDA", "sugerencia_id": str(s)})
        assert r.status_code == 409 and _error(r) == "SUGERENCIA_SIN_TEXTO"
        assert http.patch(f"{cid}/sugerencias/{s}", {"accion": "ACEPTAR"}).status_code == 409
    _sin_cambios(conn, cid, "EN_ANALISIS")


def test_aceptada_borde_espacios_ok(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sug = _sugerencia(conn, cid, "Adjuntá el Formulario F-60 [F1].")
    r = http.post(
        f"{cid}/respuesta",
        {"texto": "  Adjuntá el Formulario F-60 [F1].\n", "origen": "ACEPTADA", "sugerencia_id": str(sug)},
    )
    assert r.status_code == 201, r.text
    assert _n(conn, "SELECT estado::text FROM sugerencias WHERE id = :s", s=sug) == "ACEPTADA"
    assert r.json()["respuesta"]["conocimiento_estado"] is None
    assert (
        _n(
            conn,
            "SELECT count(*) FROM conocimiento c JOIN respuestas_finales r ON r.id = c.respuesta_id WHERE r.consulta_id = :c",
            c=cid,
        )
        == 0
    )


def test_aceptar_patch_dos_veces_y_luego_descartar_aceptada(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sug = _sugerencia(conn, cid)
    assert http.patch(f"{cid}/sugerencias/{sug}", {"accion": "ACEPTAR"}).status_code == 200
    r = http.patch(f"{cid}/sugerencias/{sug}", {"accion": "ACEPTAR"})
    assert r.status_code == 409 and _error(r) == "SUGERENCIA_NO_DISPONIBLE"
    assert (
        http.patch(f"{cid}/sugerencias/{sug}", {"accion": "DESCARTAR", "motivo": "no aplica"}).status_code
        == 200
    )
    assert http.patch(f"{cid}/sugerencias/{sug}", {"accion": "DESCARTAR"}).status_code == 409
    r = http.patch(f"{cid}/sugerencias/{sug}", {"accion": "ACEPTAR", "motivo": "x"})
    assert r.status_code in (409, 422)


def test_aceptar_o_descartar_con_consulta_respondida_409(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sug = _sugerencia(conn, cid)
    assert http.post(f"{cid}/respuesta", _manual()).status_code == 201  # descarta pendientes
    for accion in ("ACEPTAR", "DESCARTAR"):
        sug2 = _sugerencia(conn, cid)  # el rollback del pedido anterior descarta lo no confirmado
        r = http.patch(f"{cid}/sugerencias/{sug2}", {"accion": accion})
        assert r.status_code == 409, accion
    assert _n(conn, "SELECT estado::text FROM sugerencias WHERE id = :s", s=sug) == "DESCARTADA"


def test_marca_manual_invalida(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    for marca in ("RESOLUCION_NIVEL_2", "CONTROL_SUPERVISOR", "NO_EXISTE", None):
        cuerpo = _manual()
        if marca is None:
            del cuerpo["marca_codigo"]
        else:
            cuerpo["marca_codigo"] = marca
        r = http.post(f"{cid}/respuesta", cuerpo)
        assert r.status_code == 422 and _error(r) == "MARCA_INVALIDA", (marca, r.text)
    cuerpo = _manual()
    del cuerpo["motivo"]
    r = http.post(f"{cid}/respuesta", cuerpo)
    assert r.status_code == 422 and _error(r) == "MOTIVO_OBLIGATORIO"
    r = http.post(f"{cid}/respuesta", _manual(motivo="   "))
    assert r.status_code == 422
    _sin_cambios(conn, cid, "EN_ANALISIS")


def test_marca_inactiva_en_catalogo_422(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sesion.execute(
        text("UPDATE catalogos SET activo = false WHERE id = :i"), {"i": datos.marcas["FUERA_DE_ALCANCE"]}
    )
    sesion.commit()
    r = http.post(f"{cid}/respuesta", _manual(marca_codigo="FUERA_DE_ALCANCE"))
    assert r.status_code == 422 and _error(r) == "MARCA_INVALIDA"
    _sin_cambios(conn, cid, "EN_ANALISIS")


def test_marca_del_cliente_no_corresponde_al_origen(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sug = _sugerencia(conn, cid)
    r = http.post(
        f"{cid}/respuesta",
        {
            "texto": "Adjuntá el Formulario F-60 [F1].",
            "origen": "ACEPTADA",
            "sugerencia_id": str(sug),
            "marca_codigo": "RESOLUCION_MANUAL",
        },
    )
    assert r.status_code == 422 and _error(r) == "MARCA_INVALIDA"
    _sin_cambios(conn, cid, "EN_ANALISIS")


def test_nivel2_sin_retorno_aunque_haya_derivacion_pendiente(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    assert _derivar(http, datos, cid).status_code == 201
    sesion.execute(text("UPDATE consultas SET estado = 'EN_ANALISIS' WHERE id = :c"), {"c": cid})
    sesion.commit()
    r = http.post(f"{cid}/respuesta", {"texto": "t", "origen": "NIVEL_2"})
    assert r.status_code == 422 and _error(r) == "ORIGEN_INCONSISTENTE"


# ============================================================================ EX-07 / CP-05
def test_ex07_sin_confirmar_422_con_corregida_y_aceptada(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sug = _sugerencia(conn, cid, avisos=["BAJA_CONFIANZA"])
    for origen, texto in (
        ("ACEPTADA", "Adjuntá el Formulario F-60 [F1]."),
        ("CORREGIDA", "Adjuntá F-60 [F1] y firmá."),
    ):
        r = http.post(f"{cid}/respuesta", {"texto": texto, "origen": origen, "sugerencia_id": str(sug)})
        assert r.status_code == 422 and _error(r) == "CONFIRMACION_REQUERIDA"
        r = http.post(
            f"{cid}/respuesta",
            {"texto": texto, "origen": origen, "sugerencia_id": str(sug), "confirmo_baja_confianza": False},
        )
        assert r.status_code == 422
    _sin_cambios(conn, cid, "EN_ANALISIS")
    assert _n(conn, "SELECT estado::text FROM sugerencias WHERE id = :s", s=sug) == "GENERADA"


def test_ex07_confirmada_marca_control_supervisor_en_corregida(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sug = _sugerencia(conn, cid, avisos=["BAJA_CONFIANZA"])
    r = http.post(
        f"{cid}/respuesta",
        {
            "texto": "Adjuntá F-60 [F1] y firmá.",
            "origen": "CORREGIDA",
            "sugerencia_id": str(sug),
            "confirmo_baja_confianza": True,
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["respuesta"]["marca_codigo"] == "CONTROL_SUPERVISOR"
    assert r.json()["respuesta"]["conocimiento_estado"] == "PENDIENTE_APROBACION"


def test_confirmo_baja_confianza_no_marca_si_la_sugerencia_es_confiable(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    sug = _sugerencia(conn, cid)
    r = http.post(
        f"{cid}/respuesta",
        {
            "texto": "Adjuntá el Formulario F-60 [F1].",
            "origen": "ACEPTADA",
            "sugerencia_id": str(sug),
            "confirmo_baja_confianza": True,
        },
    )
    assert r.status_code == 201
    assert r.json()["respuesta"]["marca_codigo"] is None


# ============================================================================ EX-08
def test_ex08_sin_revisar_no_se_acepta_ni_se_responde_con_ella(conn, sesion, http, datos):
    cid = _consulta(sesion, datos, E.REVISION_ANONIMIZACION)
    sug = _sugerencia(conn, cid, "Para ⟦NOMBRE⟧ adjuntá F-60 [F1].", ok=False)
    r = http.patch(f"{cid}/sugerencias/{sug}", {"accion": "ACEPTAR"})
    assert r.status_code == 409
    for origen in ("ACEPTADA", "CORREGIDA"):
        r = http.post(
            f"{cid}/respuesta",
            {"texto": "Para ⟦NOMBRE⟧ adjuntá F-60 [F1].x", "origen": origen, "sugerencia_id": str(sug)},
        )
        assert r.status_code == 409, r.text
    assert _estado(conn, cid) == "REVISION_ANONIMIZACION"
    # También con la consulta (inconsistentemente) en EN_ANALISIS: la sugerencia sin revisar no se usa.
    sesion.execute(text("UPDATE consultas SET estado = 'EN_ANALISIS' WHERE id = :c"), {"c": cid})
    sesion.commit()
    for origen in ("ACEPTADA", "CORREGIDA"):
        r = http.post(
            f"{cid}/respuesta",
            {"texto": "Para ⟦NOMBRE⟧ adjuntá F-60 [F1].x", "origen": origen, "sugerencia_id": str(sug)},
        )
        assert r.status_code == 409 and _error(r) == "SUGERENCIA_EN_REVISION"
    assert http.patch(f"{cid}/sugerencias/{sug}", {"accion": "ACEPTAR"}).status_code == 409
    assert _n(conn, "SELECT estado::text FROM sugerencias WHERE id = :s", s=sug) == "GENERADA"


@pytest.fixture
def ex08(conn, sesion, http, datos):
    cid = _consulta(sesion, datos, E.REVISION_ANONIMIZACION, texto=TEXTO_CON_NOMBRE)
    sug = _sugerencia(conn, cid, "Para ⟦NOMBRE⟧ con ⟦DNI⟧ adjuntá F-60 [F1].", ok=False)
    return SimpleNamespace(cid=cid, sug=sug)


def _revisar(http, ex08, texto, **extra):
    return http.patch(f"{ex08.cid}/sugerencias/{ex08.sug}/anonimizacion", {"texto_revisado": texto, **extra})


def _sigue_en_revision(conn, ex08):
    assert _estado(conn, ex08.cid) == "REVISION_ANONIMIZACION"
    fila = _fila(conn, "SELECT anonimizacion_ok, texto FROM sugerencias WHERE id = :s", s=ex08.sug)
    assert fila.anonimizacion_ok is False and "⟦" in fila.texto


@pytest.mark.parametrize("texto", ["Adjuntá F-60 ⟦NOMBRE⟧", "Adjuntá F-60 ⟦", "Adjuntá F-60 ⟧", "⟦⟧"])
def test_revision_con_marcas_residuales_422(conn, http, ex08, texto):
    r = _revisar(http, ex08, texto)
    assert r.status_code == 422 and _error(r) == "MARCAS_SIN_RESOLVER"
    _sigue_en_revision(conn, ex08)


@pytest.mark.parametrize(
    "texto",
    [
        f"Adjuntá F-60 para {NOMBRE_SINTETICO}.",
        "Adjuntá F-60 para Gómez.",
        f"Adjuntá F-60, DNI {DNI_SINTETICO}.",
        f"Adjuntá F-60, DNI {DNI_SIN_PUNTOS}.",
        "Adjuntá F-60, DNI 30 111 222.",
        f"CUIL {CUIL_SINTETICO}: adjuntá F-60.",
        "CUIL 20-30111222-7: adjuntá F-60.",  # dígito verificador inválido
    ],
    ids=["nombre", "apellido", "dni_puntos", "dni_sin_puntos", "dni_espacios", "cuil", "cuil_dv_invalido"],
)
def test_revision_que_reintroduce_datos_del_afiliado_no_guarda_nada_sensible(conn, http, ex08, texto):
    r = _revisar(http, ex08, texto)
    guardado = _fila(conn, "SELECT texto FROM sugerencias WHERE id = :s", s=ex08.sug).texto
    for s in (*SENSIBLES, NOMBRE_SINTETICO, "Gómez"):
        assert s not in guardado, f"quedó {s!r} en la sugerencia"
        assert s not in json.dumps(r.json().get("sugerencias", []), ensure_ascii=False)
    if r.status_code == 200:
        # Aceptable solo si el servicio lo re-anonimizó: el texto guardado trae marcadores, no el dato.
        assert "<" in guardado
    else:
        assert r.status_code == 422 and _error(r) == "ANONIMIZACION_INSEGURA"
        _sigue_en_revision(conn, ex08)


@pytest.mark.parametrize("texto", ["​", "​​ ", "﻿"])
def test_revision_con_texto_vacio_efectivo_rechazada(conn, http, ex08, texto):
    r = _revisar(http, ex08, texto)
    assert r.status_code == 422
    _sigue_en_revision(conn, ex08)


@pytest.mark.parametrize("texto", ["", "   ", "\n\t"])
def test_revision_con_texto_vacio_422(conn, http, ex08, texto):
    r = _revisar(http, ex08, texto)
    assert r.status_code == 422
    _sigue_en_revision(conn, ex08)


def test_revision_segura_libera_y_no_conserva_el_texto_marcado(conn, sesion, http, ex08, caplog):
    caplog.set_level(logging.DEBUG)
    r = _revisar(http, ex08, "Adjuntá el Formulario F-60 [F1] y reintentá.")
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "EN_ANALISIS"
    (s,) = r.json()["sugerencias"]
    assert s["anonimizacion_ok"] is True and "⟦" not in json.dumps(r.json(), ensure_ascii=False)
    assert (
        _n(conn, "SELECT count(*) FROM sugerencias WHERE consulta_id = :c AND texto LIKE '%⟦%'", c=ex08.cid)
        == 0
    )
    # Ahora sí se puede usar; una segunda revisión ya no corresponde.
    assert _revisar(http, ex08, "otro texto").status_code == 409
    r = http.patch(f"{ex08.cid}/sugerencias/{ex08.sug}", {"accion": "ACEPTAR"})
    assert r.status_code == 200
    _sin_sensibles(caplog.text, json.dumps([list(map(str, f)) for f in _acciones(conn)]))
    assert "F-60" not in json.dumps([list(map(str, f)) for f in _acciones(conn)])


def test_revision_de_sugerencia_ya_revisada_descartada_o_en_otro_estado(conn, sesion, http, datos):
    cid = _consulta(sesion, datos, E.EN_ANALISIS)
    ok = _sugerencia(conn, cid)
    r = http.patch(f"{cid}/sugerencias/{ok}/anonimizacion", {"texto_revisado": "x y z"})
    assert r.status_code == 409
    cid2 = _consulta(sesion, datos, E.REVISION_ANONIMIZACION)
    desc = _sugerencia(conn, cid2, "Para ⟦NOMBRE⟧", ok=False, estado="DESCARTADA")
    r = http.patch(f"{cid2}/sugerencias/{desc}/anonimizacion", {"texto_revisado": "x y z"})
    assert r.status_code == 409
    assert _estado(conn, cid2) == "REVISION_ANONIMIZACION"


# ============================================================================ conocimiento (docs/06, principio 3)
@pytest.mark.parametrize("origen", ["CORREGIDA", "MANUAL"])
def test_conocimiento_propuesto_nunca_trae_dni_cuil_ni_nombre(conn, sesion, http, datos, origen):
    cid = _consulta(sesion, datos, texto=TEXTO_CON_NOMBRE)
    texto = (
        f"Para {NOMBRE_SINTETICO} (DNI {DNI_SINTETICO}, CUIL {CUIL_SINTETICO}) reintentar la autorización."
    )
    if origen == "CORREGIDA":
        sug = _sugerencia(conn, cid, "Reintentá la autorización [F1].")
        cuerpo = {"texto": texto, "origen": "CORREGIDA", "sugerencia_id": str(sug)}
    else:
        cuerpo = _manual(texto=texto)
    r = http.post(f"{cid}/respuesta", cuerpo)
    assert r.status_code == 201, r.text
    filas = conn.execute(
        text(
            "SELECT c.pregunta_anonimizada, c.respuesta, c.estado::text AS estado FROM conocimiento c "
            "JOIN respuestas_finales r ON r.id = c.respuesta_id WHERE r.consulta_id = :c"
        ),
        {"c": cid},
    ).all()
    # Falla cerrada: o no se propone, o se propone limpio. Nunca con el dato.
    for f in filas:
        assert f.estado == "PENDIENTE_APROBACION"
        for s in (*SENSIBLES, NOMBRE_SINTETICO, "Gómez", "María"):
            assert s not in f.pregunta_anonimizada and s not in f.respuesta, s
    # La respuesta al solicitante conserva lo que escribió el operador (por diseño) y el detalle lo dice.
    assert r.json()["respuesta"]["texto"] == texto
    assert r.json()["respuesta"]["conocimiento_estado"] == (filas[0].estado if filas else None)
    # El caso de conocimiento nunca sale del mismo texto sin anonimizar de la consulta.
    assert (
        _n(
            conn,
            "SELECT count(*) FROM conocimiento WHERE pregunta_anonimizada LIKE '%' || :d || '%'",
            d=DNI_SINTETICO,
        )
        == 0
    )


def test_conocimiento_proponer_directo_no_confia_en_el_llamador(conn, sesion, datos):
    cid = _consulta(sesion, datos, texto=TEXTO_CON_NOMBRE)
    oper = datos.operador1
    resp_id = _n(
        conn,
        "INSERT INTO respuestas_finales (consulta_id, texto, origen, operador_id, creado_por) "
        "VALUES (:c, 't', 'MANUAL', :o, :o) RETURNING id",
        c=cid,
        o=oper.id,
    )
    p = conocimiento_service.proponer(
        sesion,
        respuesta_id=resp_id,
        modulo_id=datos.modulo,
        pregunta=f"La afiliada {NOMBRE_SINTETICO} con DNI {DNI_SINTETICO} no autoriza",
        respuesta=f"Cargar CUIL {CUIL_SINTETICO}",
        autor_id=oper.id,
        texto_original=TEXTO_CON_NOMBRE,
        codigo_origen="MANUAL",
    )
    fila = (
        None
        if p.id is None
        else _fila(conn, "SELECT pregunta_anonimizada, respuesta FROM conocimiento WHERE id = :i", i=p.id)
    )
    if fila is not None:
        for s in (*SENSIBLES, NOMBRE_SINTETICO, "Gómez"):
            assert s not in fila.pregunta_anonimizada and s not in fila.respuesta


def test_respuesta_inalcanzable_para_conocimiento_hace_rollback_total(conn, sesion, http, datos, monkeypatch):
    cid = _consulta(sesion, datos)
    sug = _sugerencia(conn, cid)

    def falla(*a, **k):
        raise RuntimeError("falla simulada del conocimiento")

    antes = (_cant_acc(conn, "RESPUESTA_REGISTRADA"), _cant_acc(conn, "CONSULTA_ESTADO_CAMBIADO"))
    monkeypatch.setattr(service.conocimiento, "proponer", falla)
    r = http.post(
        f"{cid}/respuesta",
        {"texto": "Adjuntá F-60 [F1] y reintentá.", "origen": "CORREGIDA", "sugerencia_id": str(sug)},
    )
    assert r.status_code == 500
    assert "falla simulada" not in r.text and "Traceback" not in r.text
    _sin_cambios(conn, cid, "EN_ANALISIS")
    assert _n(conn, "SELECT estado::text FROM sugerencias WHERE id = :s", s=sug) == "GENERADA"
    assert (_cant_acc(conn, "RESPUESTA_REGISTRADA"), _cant_acc(conn, "CONSULTA_ESTADO_CAMBIADO")) == antes


# ============================================================================ detalle GET, auditoría
def test_detalle_get_refleja_derivacion_retorno_y_respuesta(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    assert _derivar(http, datos, cid, motivo="Falla B-412").status_code == 201
    g = http.get(str(cid)).json()
    assert g["estado"] == "DERIVADA" and g["respuesta"] is None
    (d,) = g["derivaciones"]
    assert (
        d["area_destino_codigo"] == "SISTEMAS" and d["motivo"] == "Falla B-412" and d["fecha_retorno"] is None
    )
    assert (
        http.patch(
            f"{cid}/derivaciones/{d['id']}", {"respuesta_nivel_2": "Listo", "observacion": "obs"}
        ).status_code
        == 200
    )
    g = http.get(str(cid)).json()
    assert g["estado"] == "EN_ANALISIS" and g["derivaciones"][0]["respuesta_nivel_2"] == "Listo"
    assert http.post(f"{cid}/respuesta", {"texto": "Reintentá.", "origen": "NIVEL_2"}).status_code == 201
    # El supervisor (mesa compartida) ve el mismo detalle.
    http.usuario = datos.supervisor
    g = http.get(str(cid)).json()
    assert g["estado"] == "RESPONDIDA" and g["respuesta"]["texto"] == "Reintentá."
    assert g["respuesta"]["origen"] == "NIVEL_2" and g["respuesta"]["marca_codigo"] == "RESOLUCION_NIVEL_2"
    assert g["respuesta"]["operador_id"] == str(datos.operador1.id)
    # ... pero no puede actuar.
    for r in (
        http.post(f"{cid}/cierre"),
        _derivar(http, datos, cid),
        http.post(f"{cid}/respuesta", _manual()),
    ):
        assert r.status_code == 403
    assert _estado(conn, cid) == "RESPONDIDA"
    http.usuario = datos.operador1
    assert http.post(f"{cid}/cierre").json()["estado"] == "CERRADA"
    assert http.get(str(cid)).json()["fecha_cierre"] is not None


def test_auditoria_y_logs_sin_texto_libre(conn, sesion, http, datos, caplog):
    caplog.set_level(logging.DEBUG)
    cid = _consulta(sesion, datos, texto=TEXTO_CON_NOMBRE)
    sug = _sugerencia(conn, cid, f"Adjuntá {MARCA_UNICA}SUG [F1].")
    der = _derivar(http, datos, cid, motivo=f"{MARCA_UNICA}MOTIVO DNI {DNI_SINTETICO}").json()[
        "derivaciones"
    ][0]["id"]
    http.patch(
        f"{cid}/derivaciones/{der}",
        {"respuesta_nivel_2": f"{MARCA_UNICA}N2 {NOMBRE_SINTETICO}", "observacion": f"{MARCA_UNICA}OBS"},
    )
    http.patch(f"{cid}/sugerencias/{sug}", {"accion": "DESCARTAR", "motivo": f"{MARCA_UNICA}DESCARTE"})
    r = http.post(
        f"{cid}/respuesta",
        _manual(
            texto=f"{MARCA_UNICA}RESP {NOMBRE_SINTETICO} {DNI_SINTETICO} {CUIL_SINTETICO}",
            motivo=f"{MARCA_UNICA}MOTIVOMAN",
        ),
    )
    assert r.status_code == 201, r.text
    http.post(f"{cid}/cierre")
    volcado = json.dumps(
        [list(map(str, f)) for f in conn.execute(text("SELECT * FROM auditoria")).all()], ensure_ascii=False
    )
    for prohibido in (MARCA_UNICA, NOMBRE_SINTETICO, "Gómez", *SENSIBLES):
        assert prohibido not in volcado, prohibido
        assert prohibido not in caplog.text, prohibido


def test_errores_422_409_404_no_ecoan_texto(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    texto = f"{MARCA_UNICA} DNI {DNI_SINTETICO}"
    rs = [
        http.post(f"{cid}/respuesta", {"texto": texto, "origen": "ACEPTADA"}),
        http.post(f"{cid}/respuesta", {"texto": texto, "origen": "NIVEL_2"}),
        http.post(f"{cid}/respuesta", {"texto": texto, "origen": "MANUAL"}),
        http.patch(f"{cid}/derivaciones/{uuid.uuid4()}", {"respuesta_nivel_2": texto}),
        http.post(f"{cid}/derivaciones", {"area_destino_id": 2_000_000, "motivo": texto}),
        http.patch(f"{cid}/sugerencias/{uuid.uuid4()}/anonimizacion", {"texto_revisado": texto}),
    ]
    for r in rs:
        assert r.status_code in (404, 409, 422)
        assert MARCA_UNICA not in r.text and DNI_SINTETICO not in r.text


# ============================================================================ validación de entrada
@pytest.mark.parametrize("malo", ["no-es-uuid", "123", "00000000-0000-0000-0000-00000000000g", "%00", "../x"])
def test_uuid_invalido_en_ruta_422_para_operador(http, malo):
    for metodo, ruta, cuerpo in (
        ("patch", f"{malo}/sugerencias/{uuid.uuid4()}", {"accion": "ACEPTAR"}),
        ("patch", f"{uuid.uuid4()}/sugerencias/{malo}", {"accion": "ACEPTAR"}),
        ("patch", f"{uuid.uuid4()}/derivaciones/{malo}", {"respuesta_nivel_2": "r"}),
        ("post", f"{malo}/derivaciones", {"area_destino_id": 1, "motivo": "m"}),
        ("post", f"{malo}/respuesta", _manual()),
        ("post", f"{malo}/cierre", None),
    ):
        r = getattr(http, metodo)(ruta, cuerpo) if metodo == "patch" else http.post(ruta, cuerpo)
        assert r.status_code in (404, 422), (ruta, r.status_code)
        assert r.status_code != 500


def test_uuid_en_otro_formato_y_consulta_inexistente(http):
    assert http.post(f"{uuid.uuid4()}/cierre").status_code == 404
    assert http.post(f"{uuid.uuid4()}/respuesta", _manual()).status_code == 404
    assert http.post(f"{uuid.uuid4()}/derivaciones", {"area_destino_id": 1, "motivo": "m"}).status_code == 404
    assert http.patch(f"{uuid.uuid4()}/sugerencias/{uuid.uuid4()}", {"accion": "ACEPTAR"}).status_code == 404


@pytest.mark.parametrize(
    ("cuerpo", "codigo"),
    [
        ({"texto": "a" * 10_000}, 201),
        ({"texto": "a" * 10_001}, 422),
        ({"motivo": "m" * 2_000}, 201),
        ({"motivo": "m" * 2_001}, 422),
        ({"texto": "a\x00b"}, 422),
        ({"motivo": "a\x00b"}, 422),
        ({"version_esperada": 2_147_483_648}, 422),
        ({"version_esperada": -1}, 422),
        ({"version_esperada": "uno"}, 422),
        ({"version_esperada": 1.5}, 422),
        ({"origen": "manual"}, 422),
        ({"marca_codigo": "x" * 51}, 422),
        ({"confirmo_baja_confianza": "tal vez"}, 422),
        ({"campo_extra": 1}, 422),
    ],
)
def test_limites_de_respuesta(conn, sesion, http, datos, cuerpo, codigo):
    cid = _consulta(sesion, datos)
    r = http.post(f"{cid}/respuesta", _manual(**cuerpo))
    assert r.status_code == codigo, r.text
    if codigo == 422:
        _sin_cambios(conn, cid, "EN_ANALISIS")
    else:
        assert len(r.json()["respuesta"]["texto"]) <= 10_000


@pytest.mark.parametrize(
    ("cuerpo", "codigo"),
    [
        ({"area_destino_id": 2_147_483_648, "motivo": "m"}, 422),
        ({"area_destino_id": -1, "motivo": "m"}, 422),
        ({"area_destino_id": "x", "motivo": "m"}, 422),
        ({"area_destino_id": None, "motivo": "m"}, 422),
        ({"motivo": "m"}, 422),
        ({"area_destino_id": 1}, 422),
        ({"area_destino_id": 1, "motivo": "m" * 2_001}, 422),
        ({"area_destino_id": 1, "motivo": "\x00"}, 422),
    ],
)
def test_limites_de_derivacion(conn, sesion, http, datos, cuerpo, codigo):
    cid = _consulta(sesion, datos)
    r = http.post(f"{cid}/derivaciones", cuerpo)
    assert r.status_code == codigo
    assert _n(conn, "SELECT count(*) FROM derivaciones WHERE consulta_id = :c", c=cid) == 0


def test_limites_de_retorno_y_revision(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    der = _derivar(http, datos, cid).json()["derivaciones"][0]["id"]
    for cuerpo in (
        {"respuesta_nivel_2": "a" * 10_001},
        {"respuesta_nivel_2": "x", "observacion": "o" * 2_001},
        {"respuesta_nivel_2": "a\x00"},
        {"respuesta_nivel_2": ""},
        {},
    ):
        assert http.patch(f"{cid}/derivaciones/{der}", cuerpo).status_code == 422
    assert _estado(conn, cid) == "DERIVADA"
    assert (
        http.patch(
            f"{cid}/derivaciones/{der}", {"respuesta_nivel_2": "a" * 10_000, "observacion": "o" * 2_000}
        ).status_code
        == 200
    )
    cid2 = _consulta(sesion, datos, E.REVISION_ANONIMIZACION)
    sug = _sugerencia(conn, cid2, "Para ⟦NOMBRE⟧", ok=False)
    for texto in ("a" * 10_001, "a\x00b"):
        assert (
            http.patch(f"{cid2}/sugerencias/{sug}/anonimizacion", {"texto_revisado": texto}).status_code
            == 422
        )
    r = http.patch(f"{cid2}/sugerencias/{sug}/anonimizacion", {"texto_revisado": "a" * 10_000})
    assert r.status_code in (200, 422)
    assert r.status_code != 500


def test_cierre_con_cuerpos_raros(conn, sesion, http, datos):
    cid = _consulta(sesion, datos, E.RESPONDIDA)
    c = http.c
    h = {**CSRF, "Content-Type": "application/json"}
    assert c.post(f"{URL}/{cid}/cierre", content="{no es json", headers=h).status_code == 422
    assert c.post(f"{URL}/{cid}/cierre", content='{"x": 1}', headers=h).status_code == 422
    assert c.post(f"{URL}/{cid}/cierre", content="[]", headers=h).status_code == 422
    assert _estado(conn, cid) == "RESPONDIDA"
    assert c.post(f"{URL}/{cid}/cierre", content="{}", headers=h).status_code == 200


def test_version_esperada_vieja_en_cada_accion(conn, sesion, http, datos):
    cid = _consulta(sesion, datos)
    v = _version(conn, cid)
    sug = _sugerencia(conn, cid)
    sesion.execute(text("UPDATE consultas SET version = version + 1 WHERE id = :c"), {"c": cid})
    sesion.commit()
    for r in (
        http.patch(f"{cid}/sugerencias/{sug}", {"accion": "ACEPTAR", "version_esperada": v}),
        http.post(
            f"{cid}/derivaciones", {"area_destino_id": datos.sistemas, "motivo": "m", "version_esperada": v}
        ),
        http.post(f"{cid}/respuesta", _manual(version_esperada=v)),
        http.post(f"{cid}/cierre", {"version_esperada": v}),
    ):
        assert r.status_code == 409 and _error(r) == "CONFLICTO_CONCURRENTE"
    assert _estado(conn, cid) == "EN_ANALISIS"


# ============================================================================ perfiles y CSRF con base
@pytest.mark.parametrize("perfil", ["SUPERVISOR", "REFERENTE", "ADMIN", "AUDITOR"])
def test_otros_perfiles_no_cambian_nada_ni_ven_error_interno(conn, sesion, http, datos, perfil):
    cid = _consulta(sesion, datos)
    http.usuario = _usuario_db(conn, perfil) if perfil != "SUPERVISOR" else datos.supervisor
    sug = _sugerencia(conn, cid)
    v = _version(conn, cid)
    rs = [
        http.patch(f"{cid}/sugerencias/{sug}", {"accion": "ACEPTAR"}),
        http.post(f"{cid}/derivaciones", {"area_destino_id": datos.sistemas, "motivo": "m"}),
        http.post(f"{cid}/respuesta", _manual()),
        http.post(f"{cid}/cierre"),
    ]
    assert [r.status_code for r in rs] == [403] * 4
    assert _estado(conn, cid) == "EN_ANALISIS" and _version(conn, cid) == v
    assert _n(conn, "SELECT estado::text FROM sugerencias WHERE id = :s", s=sug) == "GENERADA"


def test_csrf_header_con_valor_incorrecto_403(client):
    cid, sid = uuid.uuid4(), uuid.uuid4()
    for h in ({"X-Requested-With": "fetch"}, {"X-Requested-With": ""}, {}):
        h = {"Cookie": f"{NOMBRE_COOKIE}=x", **h}
        r = client.post(f"{URL}/{cid}/cierre", headers=h)
        assert r.status_code == 403 and r.json()["error"]["codigo"] == "CSRF_INVALIDO"
        r = client.patch(f"{URL}/{cid}/sugerencias/{sid}", json={"accion": "ACEPTAR"}, headers=h)
        assert r.status_code == 403 and r.json()["error"]["codigo"] == "CSRF_INVALIDO"


# ============================================================================ concurrencia real (dos sesiones)
@pytest.fixture
def engine_aparte(engine):
    """Base descartable en el mismo servidor: la auditoría es de solo inserción, así que lo que se confirma de
    verdad (concurrencia) no puede ir a la base compartida sin ensuciar otros tests. Se crea y se borra acá."""
    base = make_url(engine.url.render_as_string(hide_password=False))
    nombre = f"aima_test_conc_{uuid.uuid4().hex[:8]}"
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            c.execute(text(f'CREATE DATABASE "{nombre}"'))
    except Exception:  # noqa: BLE001
        admin.dispose()
        pytest.skip("No se pudo crear una base descartable para los tests de concurrencia")
    eng = create_engine(base.set(database=nombre), hide_parameters=True)
    try:
        from alembic import command
        from alembic.config import Config

        cfg = Config(str(RAIZ_BACKEND / "alembic.ini"))
        cfg.attributes["configurar_logging"] = False
        with eng.begin() as conn:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
        yield eng
    finally:
        eng.dispose()
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{nombre}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def real(engine_aparte):
    """Datos confirmados de verdad (no en una transacción de test) para que dos sesiones compitan."""
    engine = engine_aparte
    ids: dict[str, object] = {}
    with Session(engine) as s:
        conn = s.connection()
        suf = uuid.uuid4().hex[:8].translate(str.maketrans("0123456789", "ghijklmnop"))
        ids["modulo"] = conn.scalar(
            text("INSERT INTO modulos (codigo, nombre, en_piloto) VALUES (:c, 'SIA', true) RETURNING id"),
            {"c": f"R{suf}"},
        )
        ids["canal"] = _catalogo(conn, "CANAL", "TELEFONO")
        ids["area"] = _catalogo(conn, "AREA", "FILIALES")
        ids["sistemas"] = _catalogo(conn, "AREA_NIVEL2", "SISTEMAS")
        for m in ("RESOLUCION_MANUAL", "RESOLUCION_NIVEL_2"):
            _catalogo(conn, "MARCA_RESOLUCION", m)
        ids["op1"] = _usuario_db(conn, "OPERADOR")
        ids["op2"] = _usuario_db(conn, "OPERADOR")
        s.commit()
    creadas: list[uuid.UUID] = []

    def nueva_consulta() -> uuid.UUID:
        from datetime import date

        from app.modules.consultas.schemas import ConsultaCrear

        with Session(engine) as s:
            cid = service.registrar_consulta(
                s,
                ConsultaCrear(
                    fecha_problema=date(2026, 1, 10),
                    canal_id=ids["canal"],
                    area_id=ids["area"],
                    modulo_id=ids["modulo"],
                    solicitante="Delegación 98 (ficticia)",
                    asunto="Error al autorizar",
                    texto="Error B-412 al autorizar una práctica.",
                ),
                ids["op1"].id,
                hoy=date(2026, 12, 4),
            ).id
            s.execute(text("UPDATE consultas SET estado = 'EN_ANALISIS' WHERE id = :i"), {"i": cid})
            s.commit()
        creadas.append(cid)
        return cid

    ids["nueva"] = nueva_consulta
    ids["engine"] = engine
    yield SimpleNamespace(**ids)


def _carrera(engine, usuarios, hacer):
    """Lanza `hacer(cliente, i)` en un hilo por usuario, todos soltados a la vez por una barrera."""
    barrera = threading.Barrier(len(usuarios))
    resultados: list[tuple[int, str]] = [(0, "")] * len(usuarios)

    def sesion_db():
        with Session(engine, autoflush=False) as s:
            yield s

    def hilo(i: int) -> None:
        app = FastAPI()
        registrar_manejadores(app)
        app.include_router(modulo_router.router, prefix="/api/v1")
        app.dependency_overrides[deps.require_sesion] = lambda: usuarios[i]
        app.dependency_overrides[get_db] = sesion_db
        with TestClient(app, raise_server_exceptions=False) as c:
            barrera.wait(10)
            r = hacer(c, i)
            resultados[i] = (r.status_code, r.text)

    hilos = [threading.Thread(target=hilo, args=(i,)) for i in range(len(usuarios))]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(60)
    return resultados


def _cuenta(engine, sql, **p):
    with engine.connect() as c:
        return c.scalar(text(sql), p)


@pytest.mark.parametrize("vuelta", range(4))
def test_concurrencia_dos_respuestas_simultaneas_una_sola_gana(real, vuelta):
    cid = real.nueva()
    res = _carrera(
        real.engine,
        [real.op1, real.op2],
        lambda c, i: c.post(f"{URL}/{cid}/respuesta", json=_manual(texto=f"Respuesta {i}"), headers=CSRF),
    )
    codigos = sorted(r[0] for r in res)
    assert codigos == [201, 409], res
    assert _cuenta(real.engine, "SELECT count(*) FROM respuestas_finales WHERE consulta_id = :c", c=cid) == 1
    assert _cuenta(real.engine, "SELECT estado::text FROM consultas WHERE id = :c", c=cid) == "RESPONDIDA"
    assert "CONFLICTO_CONCURRENTE" in next(r[1] for r in res if r[0] == 409) or "TRANSICION_INVALIDA" in next(
        r[1] for r in res if r[0] == 409
    )


@pytest.mark.parametrize("vuelta", range(3))
def test_concurrencia_derivar_y_responder_a_la_vez(real, vuelta):
    cid = real.nueva()

    def accion(c, i):
        if i == 0:
            return c.post(
                f"{URL}/{cid}/derivaciones",
                json={"area_destino_id": real.sistemas, "motivo": "m"},
                headers=CSRF,
            )
        return c.post(f"{URL}/{cid}/respuesta", json=_manual(), headers=CSRF)

    res = _carrera(real.engine, [real.op1, real.op2], accion)
    assert sorted(r[0] for r in res) in ([201, 409],), res
    estado = _cuenta(real.engine, "SELECT estado::text FROM consultas WHERE id = :c", c=cid)
    n_der = _cuenta(real.engine, "SELECT count(*) FROM derivaciones WHERE consulta_id = :c", c=cid)
    n_resp = _cuenta(real.engine, "SELECT count(*) FROM respuestas_finales WHERE consulta_id = :c", c=cid)
    # Exactamente una de las dos ocurrió y el estado es coherente con ella.
    assert (estado, n_der, n_resp) in (("DERIVADA", 1, 0), ("RESPONDIDA", 0, 1)), (estado, n_der, n_resp)


def test_concurrencia_cuatro_derivaciones_simultaneas(real):
    cid = real.nueva()
    res = _carrera(
        real.engine,
        [real.op1, real.op2, real.op1, real.op2],
        lambda c, i: c.post(
            f"{URL}/{cid}/derivaciones",
            json={"area_destino_id": real.sistemas, "motivo": f"m{i}"},
            headers=CSRF,
        ),
    )
    assert sorted(r[0] for r in res) == [201, 409, 409, 409], res
    assert _cuenta(real.engine, "SELECT count(*) FROM derivaciones WHERE consulta_id = :c", c=cid) == 1


def test_concurrencia_dos_retornos_simultaneos(real):
    cid = real.nueva()
    r0 = _carrera(
        real.engine,
        [real.op1],
        lambda c, i: c.post(
            f"{URL}/{cid}/derivaciones", json={"area_destino_id": real.sistemas, "motivo": "m"}, headers=CSRF
        ),
    )
    assert r0[0][0] == 201
    did = json.loads(r0[0][1])["derivaciones"][0]["id"]
    res = _carrera(
        real.engine,
        [real.op1, real.op2],
        lambda c, i: c.patch(
            f"{URL}/{cid}/derivaciones/{did}", json={"respuesta_nivel_2": f"retorno {i}"}, headers=CSRF
        ),
    )
    assert sorted(r[0] for r in res) == [200, 409], res
    assert _cuenta(real.engine, "SELECT estado::text FROM consultas WHERE id = :c", c=cid) == "EN_ANALISIS"
    assert (
        _cuenta(
            real.engine,
            "SELECT count(*) FROM auditoria WHERE accion = 'RETORNO_NIVEL2_REGISTRADO' AND entidad_id = :d",
            d=did,
        )
        == 1
    )


def test_concurrencia_dos_cierres_simultaneos(real):
    cid = real.nueva()
    assert (
        _carrera(
            real.engine,
            [real.op1],
            lambda c, i: c.post(f"{URL}/{cid}/respuesta", json=_manual(), headers=CSRF),
        )[0][0]
        == 201
    )
    res = _carrera(
        real.engine, [real.op1, real.op2], lambda c, i: c.post(f"{URL}/{cid}/cierre", headers=CSRF)
    )
    assert sorted(r[0] for r in res) == [200, 409], res
    assert (
        _cuenta(
            real.engine,
            "SELECT count(*) FROM auditoria WHERE accion = 'CONSULTA_CERRADA' AND entidad_id = :c",
            c=str(cid),
        )
        == 1
    )


def test_concurrencia_aceptar_y_descartar_la_misma_sugerencia(real):
    cid = real.nueva()
    with Session(real.engine) as s:
        sid = s.connection().scalar(
            text(
                "INSERT INTO sugerencias (consulta_id, texto, confianza, sin_informacion, anonimizacion_ok, avisos, estado) "
                "VALUES (:c, 'Adjuntá F-60 [F1].', 0.8, false, true, '[]'::jsonb, 'GENERADA') RETURNING id"
            ),
            {"c": cid},
        )
        s.commit()
    res = _carrera(
        real.engine,
        [real.op1, real.op2],
        lambda c, i: c.patch(
            f"{URL}/{cid}/sugerencias/{sid}",
            json={"accion": "ACEPTAR" if i == 0 else "DESCARTAR"},
            headers=CSRF,
        ),
    )
    estado = _cuenta(real.engine, "SELECT estado::text FROM sugerencias WHERE id = :s", s=sid)
    assert all(r[0] in (200, 409) for r in res), res
    assert estado in ("ACEPTADA", "DESCARTADA")
    # Auditoría coherente con el estado final.
    acc = (
        _cuenta(
            real.engine,
            "SELECT string_agg(accion, ',' ORDER BY id) FROM auditoria WHERE entidad_id = :s",
            s=str(sid),
        )
        or ""
    )
    if estado == "ACEPTADA":
        assert "SUGERENCIA_ACEPTADA" in acc and "SUGERENCIA_DESCARTADA" not in acc
    else:
        assert "SUGERENCIA_DESCARTADA" in acc
