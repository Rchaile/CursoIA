# ruff: noqa: F811
"""QA independiente de T-23 (conocimiento): casos borde sobre CP-07, CP-10, HU-06, docs/04-07.

Reutiliza los helpers del autor (`test_conocimiento_api`) solo para armar datos; las aserciones salen de
los documentos. Con base: `AIMA_TEST_DATABASE_URL` (nombre con "test"). Datos sintéticos.
"""

import threading
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.conocimiento import service
from tests.test_conocimiento_api import (  # noqa: F401  (fixtures y helpers reutilizados)
    CSRF,
    DNI_SIN_PUNTOS,
    DNI_SINTETICO,
    Embeddings,
    Generador,
    _app,
    _auditoria,
    _caso,
    _catalogo,
    _consulta,
    _deps,
    _estado,
    _sin_sensibles,
    _sugerir,
    _tomar,
    _trabajos,
    _usuario,
    _usuario_db,
    cliente,
    conn,
    engine,
    mundo,
    sesion,
)

CUIL_SINTETICO = "20-30111222-3"
PREGUNTA_PII = (
    f"Afiliada con DNI {DNI_SINTETICO} y CUIL {CUIL_SINTETICO} no autoriza el error B-412. "
    f"Reintentó con el documento {DNI_SIN_PUNTOS}."
)
SENS = (DNI_SINTETICO, DNI_SIN_PUNTOS, CUIL_SINTETICO, "30111222")


def _limpio(*textos: str) -> None:
    for t in textos:
        for s in SENS:
            assert s not in t, "dato personal sintético filtrado"


# ============================================================================ sin base
@pytest.mark.parametrize(
    "ruta",
    ["conocimiento/no-es-uuid", "conocimiento/123", "conocimiento/no-es-uuid/aprobar"],
    ids=["detalle", "numerico", "aprobar"],
)
def test_uuid_mal_formado_422_sin_eco(ruta):
    with TestClient(_app(lambda: _usuario("SUPERVISOR")), raise_server_exceptions=False) as c:
        r = c.post(f"/api/v1/{ruta}", headers=CSRF) if ruta.endswith("aprobar") else c.get(f"/api/v1/{ruta}")
    assert r.status_code == 422, r.text
    assert "no-es-uuid" not in r.text


def test_rechazar_uuid_mal_formado_422():
    with TestClient(_app(lambda: _usuario("SUPERVISOR")), raise_server_exceptions=False) as c:
        r = c.post("/api/v1/conocimiento/xx/rechazar", json={"motivo": "ok"}, headers=CSRF)
    assert r.status_code == 422


@pytest.mark.parametrize(
    "query",
    [
        "?estado=pendiente",
        "?estado=",
        "?estado=BORRADO",
        "?pagina=0",
        "?pagina=-1",
        "?pagina=x",
        "?tamano=0",
        "?tamano=101",
        f"?pagina={2**63}",
    ],
    ids=["minuscula", "vacio", "desconocido", "pagina0", "negativa", "texto", "tam0", "tam101", "desborda"],
)
def test_parametros_invalidos_422(query):
    with TestClient(_app(lambda: _usuario("SUPERVISOR")), raise_server_exceptions=False) as c:
        r = c.get(f"/api/v1/bandejas/aprobacion{query}")
    assert r.status_code == 422, r.text


def test_motivo_rechazo_espacios_unicode_422():
    with TestClient(_app(lambda: _usuario("SUPERVISOR")), raise_server_exceptions=False) as c:
        for motivo in (" \t\n ", "  ", " "):
            r = c.post(f"/api/v1/conocimiento/{uuid.uuid4()}/rechazar", json={"motivo": motivo}, headers=CSRF)
            assert r.status_code == 422, repr(motivo)


@pytest.mark.parametrize("invisibles", ["​​", "‌‍", "⁠ ﻿", "­‎"])
def test_motivo_rechazo_solo_invisibles_422(invisibles):
    with TestClient(_app(lambda: _usuario("SUPERVISOR")), raise_server_exceptions=False) as c:
        r = c.post(f"/api/v1/conocimiento/{uuid.uuid4()}/rechazar", json={"motivo": invisibles}, headers=CSRF)
    assert r.status_code == 422


# ============================================================================ con base
def test_bandeja_pagina_fuera_de_rango_vacia(conn, sesion, mundo, cliente):
    _caso(conn, sesion, mundo)
    sup = cliente(mundo.supervisor)
    r = sup.bandeja("?pagina=99999&tamano=100")
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["items"] == [] and cuerpo["total"] >= 1 and cuerpo["pagina"] == 99999
    r = sup.bandeja(f"?pagina={(2**63 - 1) // 100}&tamano=100")
    assert r.status_code == 200 and r.json()["items"] == []


@pytest.mark.parametrize("estado", ["PROPUESTA", "RECHAZADA", "DADA_DE_BAJA", "APROBADA"])
def test_bandeja_filtra_por_cada_estado(conn, sesion, mundo, cliente, estado):
    sup = cliente(mundo.supervisor)
    r = sup.bandeja(f"?estado={estado}")
    assert r.status_code == 200
    assert all(i["estado"] == estado for i in r.json()["items"])


def test_motivo_con_dni_no_llega_a_auditoria_ni_logs(conn, sesion, mundo, cliente, caplog):
    """docs/05/07 (decisión 2026-12-05): el motivo se anonimiza antes de guardarse, no se audita ni se
    loguea."""
    caplog.set_level("DEBUG")
    caso = _caso(conn, sesion, mundo)
    motivo = f"Está mal, el afiliado {DNI_SINTETICO} no corresponde."
    r = cliente(mundo.supervisor).rechazar(caso.id, motivo)
    assert r.status_code == 200
    # Junto a "afiliado" el anonimizador lo marca como <AFILIADO>; lo que importa es que no quede en claro.
    assert DNI_SINTETICO not in r.text and "<AFILIADO>" in r.json()["motivo_rechazo"]
    guardado = conn.scalar(text("SELECT motivo_rechazo FROM conocimiento WHERE id = :i"), {"i": caso.id})
    assert DNI_SINTETICO not in guardado and guardado == r.json()["motivo_rechazo"]
    _limpio(str(_auditoria(conn, caso.id)), caplog.text)
    assert _estado(conn, caso.id) == "RECHAZADA"


def test_rechazo_motivo_con_espacios_se_recorta(conn, sesion, mundo, cliente):
    caso = _caso(conn, sesion, mundo)
    r = cliente(mundo.supervisor).rechazar(caso.id, "   No aplica   ")
    assert r.status_code == 200 and r.json()["motivo_rechazo"] == "No aplica"


def test_rechazo_motivo_solo_espacios_no_cambia_estado(conn, sesion, mundo, cliente):
    caso = _caso(conn, sesion, mundo)
    r = cliente(mundo.supervisor).rechazar(caso.id, "    ")
    assert r.status_code == 422
    assert _estado(conn, caso.id) == "PENDIENTE_APROBACION"
    assert [a[0] for a in _auditoria(conn, caso.id)] == ["CONOCIMIENTO_PROPUESTO"]


def test_supervisor_redactor_de_la_respuesta_no_aprueba_ni_rechaza(conn, sesion, mundo, cliente):
    caso = _caso(conn, sesion, mundo, autor=mundo.operador, redactor=mundo.supervisor)
    sup = cliente(mundo.supervisor)
    for r in (sup.aprobar(caso.id), sup.rechazar(caso.id)):
        assert r.status_code == 403 and r.json()["error"]["codigo"] == "SEGREGACION_FUNCIONES"
    assert _estado(conn, caso.id) == "PENDIENTE_APROBACION" and _trabajos(conn, caso.id) == []
    assert sum(a[0] == "ACCESO_DENEGADO" for a in _auditoria(conn, caso.id)) == 2
    item = next(i for i in sup.bandeja().json()["items"] if i["id"] == str(caso.id))
    assert item["es_propia"] is True
    assert sup.detalle(caso.id).json()["es_propia"] is True


def test_detalle_y_bandeja_de_estado_ajeno_no_audita_ni_cambia(conn, sesion, mundo, cliente):
    caso = _caso(conn, sesion, mundo)
    ref = cliente(mundo.referente)
    ref.detalle(caso.id)
    ref.bandeja()
    assert [a[0] for a in _auditoria(conn, caso.id)] == ["CONOCIMIENTO_PROPUESTO"]


def test_errores_no_filtran_texto_del_caso(conn, sesion, mundo, cliente):
    caso = _caso(conn, sesion, mundo, respuesta="Adjuntar el Formulario F-60 SECRETO-QA.")
    sup, ref = cliente(mundo.supervisor), cliente(mundo.referente)
    sup.aprobar(caso.id)
    respuestas = [
        ref.aprobar(caso.id),  # 409
        ref.rechazar(caso.id),  # 409
        ref.aprobar(uuid.uuid4()),  # 404
        cliente(mundo.operador).aprobar(caso.id),  # 403 perfil
        cliente(mundo.operador).detalle(caso.id),
        cliente(mundo.operador).bandeja(),
    ]
    assert [r.status_code for r in respuestas] == [409, 409, 404, 403, 403, 403]
    for r in respuestas:
        assert "SECRETO-QA" not in r.text and "F-60" not in r.text and "B-412" not in r.text
        assert "Traceback" not in r.text and "sqlalchemy" not in r.text.lower()
        _limpio(r.text)


def test_operador_no_puede_ver_el_detalle_ni_la_bandeja(conn, sesion, mundo, cliente):
    caso = _caso(conn, sesion, mundo)
    op = cliente(mundo.operador)
    assert op.detalle(caso.id).status_code == 403
    assert op.bandeja().status_code == 403


# --- privacidad de lo indexado -----------------------------------------------------------------------
async def test_pregunta_indexada_y_caso_sin_datos_personales(conn, sesion, mundo, cliente):
    caso = _caso(
        conn,
        sesion,
        mundo,
        texto=PREGUNTA_PII,
        respuesta=f"Verificar el DNI {DNI_SINTETICO} del afiliado y reenviar con F-60.",
    )
    fila = conn.execute(
        text("SELECT pregunta_anonimizada, respuesta FROM conocimiento WHERE id = :i"), {"i": caso.id}
    ).one()
    _limpio(fila.pregunta_anonimizada, fila.respuesta)
    assert cliente(mundo.supervisor).aprobar(caso.id).status_code == 200
    emb = Embeddings()
    assert await _procesar(conn, caso, emb) == "indexado"
    _limpio(*emb.textos)
    assert len(emb.textos) == 1 and emb.textos[0] == fila.pregunta_anonimizada
    # Todo lo que ve el revisor y lo que quedó auditado.
    sup = cliente(mundo.supervisor)
    _limpio(sup.detalle(caso.id).text, sup.bandeja("?estado=APROBADA").text, str(_auditoria(conn, caso.id)))


async def _procesar(conn, caso, emb):
    from app.workers import conocimiento as indexacion

    return await indexacion.procesar(_tomar(conn, caso.id), _deps(conn, emb))


async def test_worker_no_embebe_pregunta_manipulada_con_dni(conn, sesion, mundo, cliente):
    """Defensa en profundidad: si la fila tuviera un DNI (alta indebida), el worker no lo envía crudo."""
    caso = _caso(conn, sesion, mundo)
    assert cliente(mundo.supervisor).aprobar(caso.id).status_code == 200
    conn.execute(
        text("UPDATE conocimiento SET pregunta_anonimizada = :p WHERE id = :i"),
        {"p": f"Error con DNI {DNI_SINTETICO} al autorizar", "i": caso.id},
    )
    emb = Embeddings()
    await _procesar(conn, caso, emb)
    _limpio(*emb.textos)


# --- contaminación entre módulos ---------------------------------------------------------------------
async def test_caso_aprobado_de_otro_modulo_no_contamina_la_sugerencia(conn, sesion, mundo, cliente):
    otro_modulo = conn.execute(
        text("INSERT INTO modulos (codigo, nombre, en_piloto) VALUES (:c, 'OTRO', true) RETURNING id"),
        {"c": "Z" + uuid.uuid4().hex[:6].translate(str.maketrans("0123456789", "ghijklmnop"))},
    ).scalar_one()
    caso = _caso(conn, sesion, mundo)
    conn.execute(
        text("UPDATE conocimiento SET modulo_id = :m WHERE id = :i"), {"m": otro_modulo, "i": caso.id}
    )
    assert cliente(mundo.supervisor).aprobar(caso.id).status_code == 200
    assert await _procesar(conn, caso, Embeddings()) == "indexado"
    gen = Generador("Adjuntá F-60 [C1].")
    _, sug = await _sugerir(sesion, mundo, gen)
    assert sug.sin_informacion is True and sug.fuentes == [] and gen.mensajes == []


async def test_caso_dado_de_baja_no_se_recupera(conn, sesion, mundo, cliente):
    caso = _caso(conn, sesion, mundo)
    assert cliente(mundo.supervisor).aprobar(caso.id).status_code == 200
    assert await _procesar(conn, caso, Embeddings()) == "indexado"
    conn.execute(text("UPDATE conocimiento SET estado = 'DADA_DE_BAJA' WHERE id = :i"), {"i": caso.id})
    gen = Generador("Adjuntá F-60 [C1].")
    _, sug = await _sugerir(sesion, mundo, gen)
    assert sug.sin_informacion is True and gen.mensajes == []


async def test_cita_c1_queda_en_el_texto_persistido_de_la_sugerencia(conn, sesion, mundo, cliente):
    from app.modules.asistente import service as asistente

    caso = _caso(conn, sesion, mundo)
    assert cliente(mundo.supervisor).aprobar(caso.id).status_code == 200
    assert await _procesar(conn, caso, Embeddings()) == "indexado"
    cid, sug = await _sugerir(sesion, mundo, Generador("Adjuntá el Formulario F-60 [C1]."))
    det = asistente.sugerencias_de_consulta(sesion, cid)
    assert "[C1]" in (det[0].texto or "")
    assert [f.ref for f in det[0].fuentes] == ["C1"] and det[0].fuentes[0].tipo == "CONOCIMIENTO"
    assert det[0].fuentes[0].consulta_origen_numero == caso.numero


# ============================================================================ concurrencia real


@pytest.fixture(scope="module")
def engine_aislado(engine):
    """Base descartable propia (datos confirmados que no deben contaminar a otros tests)."""
    import os

    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    nombre = f"aima_test_qa_{uuid.uuid4().hex[:8]}"
    url = make_url(os.environ["AIMA_TEST_DATABASE_URL"])
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text(f'CREATE DATABASE "{nombre}"'))
    eng = create_engine(url.set(database=nombre), hide_parameters=True)
    from alembic import command
    from alembic.config import Config
    from pathlib import Path

    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.attributes["configurar_logging"] = False
    with eng.begin() as conn_:
        cfg.attributes["connection"] = conn_
        command.upgrade(cfg, "head")
    yield eng
    eng.dispose()
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text(f'DROP DATABASE "{nombre}" WITH (FORCE)'))


def test_doble_aprobacion_concurrente_una_sola_gana(engine_aislado):
    """Dos revisores aprueban a la vez, con conexiones propias y datos confirmados."""
    from sqlalchemy import Connection

    from app.modules.conocimiento.service import ContextoPedido

    base: Connection = engine_aislado.connect()
    try:
        from types import SimpleNamespace

        suf = uuid.uuid4().hex[:8].translate(str.maketrans("0123456789", "ghijklmnop"))
        mundo = SimpleNamespace(
            modulo=base.execute(
                text("INSERT INTO modulos (codigo, nombre, en_piloto) VALUES (:c, 'SIA', true) RETURNING id"),
                {"c": f"C{suf}"},
            ).scalar_one(),
            canal=_catalogo(base, "CANAL", "TELEFONO"),
            area=_catalogo(base, "AREA", "FILIALES"),
            marca=_catalogo(base, "MARCA_RESOLUCION", "RESOLUCION_MANUAL"),
            operador=_usuario_db(base, "OPERADOR"),
            supervisor=_usuario_db(base, "SUPERVISOR"),
            referente=_usuario_db(base, "REFERENTE"),
        )
        base.commit()
        s0 = Session(bind=base, autoflush=False)
        caso = _caso(base, s0, mundo)
        s0.close()
        base.commit()
    finally:
        base.close()

    resultados: list[str] = []
    barrera = threading.Barrier(2)

    def aprobar(usuario):
        with Session(engine_aislado) as s:
            barrera.wait(timeout=10)
            try:
                service.aprobar(s, caso.id, usuario, ContextoPedido("POST", "/x"))
                resultados.append("OK")
            except Exception as exc:  # noqa: BLE001
                resultados.append(getattr(exc, "codigo", type(exc).__name__))

    hilos = [threading.Thread(target=aprobar, args=(u,)) for u in (mundo.supervisor, mundo.referente)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=30)
    assert resultados.count("OK") == 1, resultados
    # El perdedor puede ver el estado viejo (carrera en el UPDATE) o el nuevo (ya aprobado).
    assert [r for r in resultados if r != "OK"][0] in {
        "CONFLICTO_CONCURRENTE",
        "TRANSICION_INVALIDA",
    }, resultados
    with engine_aislado.connect() as c:
        assert _estado(c, caso.id) == "APROBADA"
        assert len(_trabajos(c, caso.id)) == 1
        aprobados = [a for a in _auditoria(c, caso.id) if a[0] == "CONOCIMIENTO_APROBADO"]
        assert len(aprobados) == 1


def test_aprobar_y_rechazar_concurrente_termina_en_un_solo_estado(engine_aislado):
    from types import SimpleNamespace

    from app.modules.conocimiento.service import ContextoPedido

    with engine_aislado.connect() as base:
        suf = uuid.uuid4().hex[:8].translate(str.maketrans("0123456789", "ghijklmnop"))
        mundo = SimpleNamespace(
            modulo=base.execute(
                text("INSERT INTO modulos (codigo, nombre, en_piloto) VALUES (:c, 'SIA', true) RETURNING id"),
                {"c": f"D{suf}"},
            ).scalar_one(),
            canal=_catalogo(base, "CANAL", "TELEFONO"),
            area=_catalogo(base, "AREA", "FILIALES"),
            marca=_catalogo(base, "MARCA_RESOLUCION", "RESOLUCION_MANUAL"),
            operador=_usuario_db(base, "OPERADOR"),
            supervisor=_usuario_db(base, "SUPERVISOR"),
            referente=_usuario_db(base, "REFERENTE"),
        )
        base.commit()
        s0 = Session(bind=base, autoflush=False)
        caso = _caso(base, s0, mundo)
        s0.close()
        base.commit()

    resultados: list[str] = []
    barrera = threading.Barrier(2)

    def accion(usuario, aprobar: bool):
        with Session(engine_aislado) as s:
            barrera.wait(timeout=10)
            try:
                ctx = ContextoPedido("POST", "/x")
                if aprobar:
                    service.aprobar(s, caso.id, usuario, ctx)
                else:
                    service.rechazar(s, caso.id, usuario, ctx, "No aplica")
                resultados.append("OK")
            except Exception as exc:  # noqa: BLE001
                resultados.append(getattr(exc, "codigo", type(exc).__name__))

    hilos = [
        threading.Thread(target=accion, args=(mundo.supervisor, True)),
        threading.Thread(target=accion, args=(mundo.referente, False)),
    ]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=30)
    assert resultados.count("OK") == 1, resultados
    with engine_aislado.connect() as c:
        estado = _estado(c, caso.id)
        assert estado in {"APROBADA", "RECHAZADA"}
        assert len(_trabajos(c, caso.id)) == (1 if estado == "APROBADA" else 0)
