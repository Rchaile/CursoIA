# ruff: noqa: F811 — las fixtures importadas de otros tests se reciben como parámetros
"""QA independiente de los ajustes del 2026-12-05 (ADR-018, re-pedir en EN_ANALISIS, PATCH /consultas/{id}).

No reescribe los tests del autor: agrega casos borde adversariales. Con base real (pgvector) vía
`AIMA_TEST_DATABASE_URL`; se saltean sin ella. Todos los datos son sintéticos (docs/10).
"""

import json
import logging
import uuid
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.gateway_ia import IATimeout
from app.modules.anonimizacion.service import anonimizar
from app.modules.asistente import service as asistente
from app.modules.consultas import service as consultas
from app.modules.consultas.schemas import ConsultaModificar
from tests.test_asistente import (  # noqa: F401 — fixtures `engine`, `conn`, `sesion`, `mundo`
    CTX,
    SENSIBLES,
    TEXTO_C08,
    Embeddings,
    Generador,
    _auditorias,
    _consulta,
    _estado,
    _pedir,
    conn,
    engine,
    mundo,
    sesion,
)
from tests.test_consultas_api import CSRF, URL, _app
from tests.test_ingesta import EmbeddingsFalsos, Escenario, _palabras, esc  # noqa: F401

DNI = "30.111.222"
CUIL = "20-30111222-0"
EMAIL = "maria.gomez@ejemplo.test"
CTX_PATCH = consultas.ContextoPedido("PATCH", "/api/v1/consultas/x")


# ------------------------------------------------------------------------------------ utilidades
def _cliente(sesion: Session, usuario) -> TestClient:
    return TestClient(_app(lambda: usuario, sesion), raise_server_exceptions=False)


def _patch(c: TestClient, cid, cuerpo: dict):
    return c.patch(f"{URL}/{cid}", json=cuerpo, headers=CSRF)


def _version(conn, cid) -> int:
    return conn.scalar(text("SELECT version FROM consultas WHERE id = :i"), {"i": cid})


def _sugs(conn, cid) -> list[tuple[str, bool, str | None, bool]]:
    return [
        tuple(f)
        for f in conn.execute(
            text(
                "SELECT estado::text, sin_informacion, motivo_descarte, texto IS NOT NULL FROM sugerencias "
                "WHERE consulta_id = :i ORDER BY creado_en, estado::text"
            ),
            {"i": cid},
        )
    ]


def _todas_las_auditorias(conn) -> str:
    filas = conn.execute(text("SELECT accion, valor_anterior, valor_nuevo FROM auditoria")).all()
    return json.dumps([[str(c) for c in f] for f in filas], default=str)


def _sin_valores(*textos: str) -> None:
    for t in textos:
        for s in (*SENSIBLES, EMAIL, "María Gómez", "Maria Gomez"):
            assert s not in t, s


# =========================================================================== 1. ADR-018 (ingesta)
DOC_MIXTO = (
    "NORMATIVA MIXTA\n" + _palabras(60) + f"\nLa afiliada con DNI {DNI} y CUIL {CUIL} escribió a {EMAIL}. "
    "El circuito cumple ISO 9001-2015 y la norma ISO 27001-2022 vigentes.\n" + _palabras(60, "otra") + "\n"
)


async def test_adr018_dni_cuil_email_con_residuales_no_quedan_en_fragmentos_embeddings_ni_logs(
    esc, caplog
) -> None:
    caplog.set_level(logging.DEBUG)
    v = esc.version(DOC_MIXTO.encode(), "txt")
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(anonimizar=anonimizar, embeddings=emb))

    estado = esc.estado(v)
    assert (estado.estado, estado.motivo_revision) == ("INDEXADA", None)
    frags = esc.fragmentos(v)
    guardado = " ".join([f.texto for f in frags] + [f.titulo_seccion or "" for f in frags])
    enviados = " ".join(t for lote in emb.lotes for t in lote)
    for valor in (DNI, "30111222", CUIL, "20301112220", EMAIL):
        assert valor not in guardado and valor not in enviados and valor not in caplog.text, valor
    for marcador in ("<DNI>", "<CUIL>", "<EMAIL>"):
        assert marcador in guardado and marcador in enviados
    # Los residuales (normas) no son datos personales: quedan, pero nunca en logs ni auditoría.
    assert "ISO 9001-2015" in guardado
    assert "9001" not in caplog.text and "27001" not in caplog.text
    with esc.engine.connect() as c:
        aud = c.execute(text("SELECT valor_nuevo FROM auditoria WHERE entidad_id = :v"), {"v": str(v)}).all()
    volcado = json.dumps([a[0] for a in aud])
    assert "9001" not in volcado and DNI not in volcado and EMAIL not in volcado


@pytest.mark.parametrize("variante", ["30,111,222", "3.0111.222"], ids=["coma", "punto-mal-ubicado"])
async def test_adr018_dni_mal_formateado_en_documento_se_indexa_sin_valor_en_log_ni_auditoria(
    esc, variante, caplog
) -> None:
    """Riesgo aceptado por la desarrolladora (ADR-018, 2026-12-05): "La anonimización tiene que estar en la
    consulta, no en el documento estrictamente". Un DNI con disparador y formato no estándar en un
    documento institucional da `CONTEXTO_SIN_MARCAR`/`NUMERO_RESIDUAL`, no se reemplaza y **se indexa**;
    lo que no puede pasar es que el valor llegue al log ni a la auditoría (solo códigos y cantidades)."""
    caplog.set_level(logging.DEBUG)
    contenido = f"MANUAL\n{_palabras(60)}\nEl afiliado con DNI {variante} pide turno.\n".encode()
    v = esc.version(contenido, "txt")
    await esc.correr(esc.deps(anonimizar=anonimizar, embeddings=EmbeddingsFalsos()))
    assert esc.estado(v).estado == "INDEXADA"
    assert any(variante in f.texto for f in esc.fragmentos(v))  # comportamiento aceptado
    digitos = variante.replace(",", "").replace(".", "")
    assert variante not in caplog.text and digitos not in caplog.text
    with esc.engine.connect() as c:
        auditoria = json.dumps(
            [
                list(map(str, f))
                for f in c.execute(
                    text("SELECT valor_anterior, valor_nuevo FROM auditoria WHERE entidad_id = :v"),
                    {"v": str(v)},
                ).all()
            ]
        )
    assert variante not in auditoria and digitos not in auditoria
    assert "CONTEXTO_SIN_MARCAR" in auditoria or "NUMERO_RESIDUAL" in auditoria


async def test_adr018_motivo_de_texto_excedido_es_simple_con_pagina_y_sin_valores(esc) -> None:
    def excedido(texto: str, modo: str):
        return SimpleNamespace(texto="", completo=False, motivos=("TEXTO_EXCEDIDO",))

    v = esc.sintetico("manual_circuitos_sia_v1.pdf")  # el PDF trae número de página (el txt no)
    await esc.correr(esc.deps(anonimizar=excedido, embeddings=EmbeddingsFalsos()))
    e = esc.estado(v)
    assert e.estado == "PARA_REVISION"
    assert e.motivo_revision.startswith("Página 1: ")
    for jerga in ("TEXTO_EXCEDIDO", "NUMERO_RESIDUAL", "_", DNI):
        assert jerga not in e.motivo_revision


async def test_adr018_anonimizador_que_falla_sin_motivos_sigue_cerrado(esc) -> None:
    """`completo=False` sin motivos = anonimizador que no explica: falla cerrada, no indexa."""

    def mudo(texto: str, modo: str):
        return SimpleNamespace(texto=texto, completo=False)

    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(anonimizar=mudo, embeddings=emb))
    e = esc.estado(v)
    assert e.estado == "PARA_REVISION" and e.motivo_revision.startswith("Página ")
    assert esc.fragmentos(v) == [] and emb.lotes == []


async def test_adr018_el_motivo_de_pagina_no_inventa_numero_si_no_se_conoce(esc) -> None:
    from app.workers import ingesta

    assert ingesta.motivo_con_pagina("TEXTO_EXCEDIDO", None) == ingesta.MOTIVOS["TEXTO_EXCEDIDO"]
    assert ingesta.motivo_con_pagina("TEXTO_EXCEDIDO", 7).startswith("Página 7: una parte")


# ----- sin regresión de ADR-018 fuera de la ingesta (fail-closed) -----
@pytest.mark.parametrize(
    "residual",
    ["Aplica ISO 9001-2015 al trámite.", "No valida el CUIL 20-30111222-7."],
    ids=["iso", "cuil-dv"],
)
def test_adr018_consulta_con_residual_sigue_marcada_incompleta(conn, sesion, mundo, residual) -> None:
    cid = _consulta(sesion, mundo, residual)
    ent = conn.scalar(text("SELECT entidades_detectadas FROM consultas WHERE id = :i"), {"i": cid})
    assert ent["completo"] is False and ent["motivos"]


def test_adr018_asunto_con_residual_sigue_rechazado_422(conn, sesion, mundo) -> None:
    cid = _consulta(sesion, mundo)
    with _cliente(sesion, mundo.operador) as c:
        r = _patch(c, cid, {"asunto": "Falla con ISO 9001-2015 en el trámite"})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "ASUNTO_CON_DATOS_PERSONALES"
    assert "9001" not in r.text


async def test_adr018_salida_del_llm_con_residual_sigue_en_ex08(conn, sesion, mundo) -> None:
    mundo.manual_dos_versiones()
    cid = _consulta(sesion, mundo)
    r = await _pedir(sesion, mundo, cid, Generador("Aplicá la norma ISO 9001-2015 y el F-60 [F1]."))
    assert r.estado_consulta == "REVISION_ANONIMIZACION" and not r.anonimizacion.ok
    # El texto marcado ⟦…⟧ queda solo para la revisión humana (diseño EX-08); la respuesta no se libera.
    assert "⟦" in (r.texto_sugerido or "")


def test_adr018_conocimiento_con_residual_sigue_descartado(conn, sesion, mundo) -> None:
    from app.recuperador import Hallazgo

    caso = Hallazgo("conocimiento", uuid.uuid4(), "Cumplir ISO 9001-2015 antes de reenviar.", 0.8, {})
    frag = Hallazgo("fragmento", uuid.uuid4(), "Texto", 0.9, {"titulo": "Manual", "version": 1})
    assert [f.ref for f in asistente._fuentes([frag, caso])] == ["F1"]


# ======================================================================= 2. re-pedir en EN_ANALISIS
async def test_repedir_dos_veces_seguidas_la_segunda_es_409_y_no_llama_a_la_ia(conn, sesion, mundo) -> None:
    mundo.manual_dos_versiones()
    cid = _consulta(sesion, mundo)
    await _pedir(sesion, mundo, cid, Generador("SIN_INFORMACION"))  # EX-01 -> EN_ANALISIS
    v0 = _version(conn, cid)
    r = await _pedir(sesion, mundo, cid, Generador())
    assert r.texto_sugerido and _version(conn, cid) == v0 + 1
    gen = Generador()
    with pytest.raises(Exception) as exc:
        await _pedir(sesion, mundo, cid, gen)
    assert (exc.value.status_code, exc.value.codigo) == (409, "ESTADO_NO_ADMITE_SUGERENCIA")
    assert gen.mensajes == [] and _version(conn, cid) == v0 + 1
    assert [s[0] for s in _sugs(conn, cid)] == ["DESCARTADA", "GENERADA"]


async def test_repedir_ex01_dos_veces_encadena_descartes_y_solo_queda_una_generada(
    conn, sesion, mundo
) -> None:
    mundo.manual_dos_versiones()
    cid = _consulta(sesion, mundo)
    for _ in range(3):
        r = await _pedir(sesion, mundo, cid, Generador("SIN_INFORMACION"))
        assert r.sin_informacion
    estados = [s[0] for s in _sugs(conn, cid)]
    assert sorted(estados) == ["DESCARTADA", "DESCARTADA", "GENERADA"]
    descartes = [a for a, _ in _auditorias(conn, cid) if a == "CONSULTA_ESTADO_CAMBIADO"]
    assert len(descartes) == 1  # una sola transición ABIERTA -> EN_ANALISIS


async def test_repedir_con_ia_caida_no_descarta_ni_sube_version_ni_audita_descarte(
    conn, sesion, mundo
) -> None:
    mundo.manual_dos_versiones()
    cid = _consulta(sesion, mundo)
    await _pedir(sesion, mundo, cid, Generador("SIN_INFORMACION"))
    v0 = _version(conn, cid)
    antes = len(_todas_las_auditorias(conn))
    r = await _pedir(sesion, mundo, cid, Generador(error=IATimeout()))
    assert r.avisos == ["IA_NO_DISPONIBLE"] and _estado(conn, cid) == "EN_ANALISIS"
    assert [s[0] for s in _sugs(conn, cid)] == ["GENERADA"] and _version(conn, cid) == v0
    assert "SUGERENCIA_DESCARTADA" not in _todas_las_auditorias(conn)
    assert antes <= len(_todas_las_auditorias(conn))


async def test_repedir_con_embeddings_caidos_tambien_conserva_la_anterior(conn, sesion, mundo) -> None:
    mundo.manual_dos_versiones()
    cid = _consulta(sesion, mundo)
    await _pedir(sesion, mundo, cid, Generador("SIN_INFORMACION"))
    await _pedir(sesion, mundo, cid, Generador(), Embeddings(error=IATimeout()))
    assert [s[0] for s in _sugs(conn, cid)] == ["GENERADA"]
    assert _estado(conn, cid) == "EN_ANALISIS"


async def test_repedir_con_texto_sin_revisar_en_la_anterior_no_deja_el_texto_marcado(
    conn, sesion, mundo
) -> None:
    """Fail-closed: una GENERADA con `anonimizacion_ok=false` no es utilizable; al reemplazarla su texto
    (que el anonimizador marcó inseguro) no debería conservarse en la fila DESCARTADA."""
    mundo.manual_dos_versiones()
    cid = _consulta(sesion, mundo)
    await _pedir(sesion, mundo, cid, Generador("SIN_INFORMACION"))
    conn.execute(
        text(
            "UPDATE sugerencias SET sin_informacion = false, anonimizacion_ok = false, "
            "texto = 'Llamá a María Gómez, DNI 30.111.222 [F1]' WHERE consulta_id = :i"
        ),
        {"i": cid},
    )
    await _pedir(sesion, mundo, cid, Generador())
    conservado = conn.scalar(
        text("SELECT texto FROM sugerencias WHERE consulta_id = :i AND estado = 'DESCARTADA'"), {"i": cid}
    )
    assert conservado is None or "30.111.222" not in conservado


# ============================================================================ 3. PATCH /consultas/{id}
def test_patch_texto_con_espacios_distintos_en_los_bordes_no_cambia_nada(conn, sesion, mundo) -> None:
    cid = _consulta(sesion, mundo, "Error B-412 al autorizar.")
    with _cliente(sesion, mundo.operador) as c:
        v = _version(conn, cid)
        r = _patch(c, cid, {"texto": "   Error B-412 al autorizar.\n\t "})
    assert r.status_code == 200 and r.json()["version"] == v == _version(conn, cid)
    assert "CONSULTA_MODIFICADA" not in _todas_las_auditorias(conn)


def test_patch_texto_con_espacios_internos_distintos_es_coherente(conn, sesion, mundo) -> None:
    """Texto igual con espacios internos distintos: o es 'sin cambios' o es un cambio completo; nunca a
    medias (versión subida sin auditoría, o sugerencia descartada sin versión)."""
    mundo.manual_dos_versiones()
    cid = _consulta(sesion, mundo, "Error B-412 al autorizar.")
    conn.execute(text("UPDATE consultas SET estado = 'EN_ANALISIS' WHERE id = :i"), {"i": cid})
    conn.execute(
        text(
            "INSERT INTO sugerencias (consulta_id, texto, confianza, sin_informacion, anonimizacion_ok, avisos, "
            "estado) VALUES (:c, 't [F1]', 0.8, false, true, '[]'::jsonb, 'GENERADA')"
        ),
        {"c": cid},
    )
    v = _version(conn, cid)
    with _cliente(sesion, mundo.operador) as c:
        r = _patch(c, cid, {"texto": "Error  B-412   al autorizar."})
    assert r.status_code == 200
    hubo_cambio = "CONSULTA_MODIFICADA" in _todas_las_auditorias(conn)
    assert (_version(conn, cid) == v + 1) == hubo_cambio
    assert (_sugs(conn, cid)[0][0] == "DESCARTADA") == hubo_cambio


async def test_patch_fecha_fuera_de_la_vigencia_de_la_sugerencia_la_descarta_y_el_repedido_cita_la_vigente(
    conn, sesion, mundo
) -> None:
    mundo.manual_dos_versiones()
    cid = _consulta(sesion, mundo, fecha="2025-08-10")  # vigente: v1 (F-60)
    r1 = await _pedir(sesion, mundo, cid, Generador("Adjuntá el Formulario F-60 [F1]."))
    assert r1.estado_consulta == "EN_ANALISIS"
    with _cliente(sesion, mundo.operador) as c:
        r = _patch(c, cid, {"fecha_problema": "2026-03-01", "version_esperada": _version(conn, cid)})
    assert r.status_code == 200 and [s["estado"] for s in r.json()["sugerencias"]] == ["DESCARTADA"]
    gen = Generador("Adjuntá el Formulario F-80 [F1].")
    r2 = await _pedir(sesion, mundo, cid, gen)
    prompt = json.dumps([m.__dict__ if hasattr(m, "__dict__") else str(m) for m in gen.mensajes[0]])
    assert "F-80" in prompt and "F-60" not in prompt
    assert r2.estado_consulta == "EN_ANALISIS" and r2.texto_sugerido


async def test_patch_solo_asunto_no_descarta_y_el_repedido_sigue_siendo_409(conn, sesion, mundo) -> None:
    mundo.manual_dos_versiones()
    cid = _consulta(sesion, mundo)
    await _pedir(sesion, mundo, cid, Generador())
    with _cliente(sesion, mundo.operador) as c:
        assert _patch(c, cid, {"asunto": "Rechazo en autorización"}).status_code == 200
    assert [s[0] for s in _sugs(conn, cid)] == ["GENERADA"]
    with pytest.raises(Exception) as exc:
        await _pedir(sesion, mundo, cid, Generador())
    assert exc.value.status_code == 409


async def test_patch_mientras_se_genera_la_sugerencia_409_y_no_guarda_la_vieja(conn, sesion, mundo) -> None:
    """Carrera de versión: el operador edita el texto mientras el LLM redacta sobre el texto viejo. La
    sugerencia redactada con el texto viejo NO debe guardarse."""
    mundo.manual_dos_versiones()
    cid = _consulta(sesion, mundo, "Error B-412 al autorizar.")
    gen = Generador()

    def editor_en_paralelo() -> None:
        otra = Session(bind=conn, join_transaction_mode="create_savepoint", autoflush=False)
        try:
            consultas.modificar_consulta(
                otra,
                cid,
                ConsultaModificar(texto="Ahora falla otra cosa distinta B-999."),
                mundo.operador2,
                CTX_PATCH,
            )
        finally:
            otra.close()

    gen.antes = editor_en_paralelo
    with pytest.raises(Exception) as exc:
        await _pedir(sesion, mundo, cid, gen)
    assert getattr(exc.value, "codigo", None) == "CONFLICTO_CONCURRENTE"
    assert _sugs(conn, cid) == []
    assert _estado(conn, cid) == "ABIERTA"
    # (la edición del hook queda dentro del savepoint de `sesion`, que el rollback del error deshace: en
    # producción son transacciones independientes; lo que importa acá es que la vieja NO se guardó.)


def test_patch_dos_ediciones_con_la_misma_version_esperada_la_segunda_409(conn, sesion, mundo) -> None:
    cid = _consulta(sesion, mundo)
    v = _version(conn, cid)
    with _cliente(sesion, mundo.operador) as c:
        assert _patch(c, cid, {"asunto": "Primera edición", "version_esperada": v}).status_code == 200
        r = _patch(c, cid, {"asunto": "Segunda edición", "version_esperada": v})
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "CONFLICTO_CONCURRENTE"
    assert conn.scalar(text("SELECT asunto FROM consultas WHERE id = :i"), {"i": cid}) == "Primera edición"


def test_patch_atomico_asunto_invalido_no_guarda_el_texto_nuevo(conn, sesion, mundo) -> None:
    cid = _consulta(sesion, mundo, "Error B-412 al autorizar.")
    v = _version(conn, cid)
    with _cliente(sesion, mundo.operador) as c:
        r = _patch(c, cid, {"texto": "Texto nuevo B-777.", "asunto": f"DNI {DNI} no puede"})
    assert r.status_code == 422
    assert conn.scalar(text("SELECT texto_original FROM consultas WHERE id = :i"), {"i": cid}) == (
        "Error B-412 al autorizar."
    )
    assert _version(conn, cid) == v


def test_patch_cuerpo_vacio_es_200_sin_tocar_nada(conn, sesion, mundo) -> None:
    cid = _consulta(sesion, mundo)
    v = _version(conn, cid)
    with _cliente(sesion, mundo.operador) as c:
        r = _patch(c, cid, {})
    assert r.status_code == 200 and _version(conn, cid) == v


def test_patch_modulo_en_pendiente_sugerencia_descarta_y_no_cambia_estado(conn, sesion, mundo) -> None:
    cid = _consulta(sesion, mundo)
    conn.execute(text("UPDATE consultas SET estado = 'PENDIENTE_SUGERENCIA' WHERE id = :i"), {"i": cid})
    with _cliente(sesion, mundo.operador) as c:
        r = _patch(c, cid, {"modulo_id": mundo.modulo_fuera})
    assert r.status_code == 200 and r.json()["estado"] == "PENDIENTE_SUGERENCIA"


def test_patch_texto_con_dni_y_email_se_guarda_anonimizado_y_nada_se_filtra(
    conn, sesion, mundo, caplog
) -> None:
    caplog.set_level(logging.DEBUG)
    cid = _consulta(sesion, mundo)
    texto = f"La afiliada María Gómez, DNI {DNI}, CUIL {CUIL}, mail {EMAIL}, no autoriza."
    with _cliente(sesion, mundo.operador) as c:
        r = _patch(c, cid, {"texto": texto})
    assert r.status_code == 200
    anon = r.json()["texto_anonimizado"]
    for valor in (DNI, CUIL, EMAIL):
        assert valor not in anon
    _sin_valores(caplog.text, _todas_las_auditorias(conn))
    ent = conn.scalar(text("SELECT entidades_detectadas FROM consultas WHERE id = :i"), {"i": cid})
    _sin_valores(json.dumps(ent))


def test_patch_auditoria_solo_nombres_de_campo_nunca_valores(conn, sesion, mundo) -> None:
    cid = _consulta(sesion, mundo)
    nuevo_texto = f"Texto sentinela ZZQ-4471 con DNI {DNI}."
    with _cliente(sesion, mundo.operador) as c:
        r = _patch(
            c,
            cid,
            {
                "texto": nuevo_texto,
                "asunto": "Asunto sentinela distinto",
                "solicitante": "Sentinela Ficticia",
            },
        )
    assert r.status_code == 200
    filas = conn.execute(
        text("SELECT valor_anterior, valor_nuevo FROM auditoria WHERE entidad_id = :i"), {"i": str(cid)}
    ).all()
    volcado = json.dumps([[f[0], f[1]] for f in filas])
    for valor in ("sentinela", "Sentinela", "ZZQ", DNI, "Error al autorizar"):
        assert valor not in volcado, valor
    (mod,) = [f[1] for f in filas if f[1] and f[1].get("campo")]
    assert mod["campo"] == ["asunto", "solicitante", "texto"]


@pytest.mark.parametrize(
    ("cuerpo", "estado"),
    [
        ({"fecha_problema": "30.111.222"}, 422),
        ({"fecha_problema": f"2025-13-45 DNI {DNI}"}, 422),
        ({"modulo_id": f"DNI {DNI}"}, 422),
        ({"asunto": f"DNI {DNI}"}, 422),
        ({"texto": f"DNI {DNI} \x00"}, 422),
        ({"texto": [f"DNI {DNI}"]}, 422),
    ],
    ids=["fecha-dni", "fecha-imposible", "modulo-str", "asunto-dni", "texto-nul", "texto-lista"],
)
def test_patch_ningun_422_hace_eco_del_texto(sesion, mundo, cuerpo, estado) -> None:
    cid = _consulta(sesion, mundo)
    with _cliente(sesion, mundo.operador) as c:
        r = _patch(c, cid, cuerpo)
    assert r.status_code == estado
    assert DNI not in r.text and "30111222" not in r.text


@pytest.mark.parametrize("estado", ["DERIVADA", "RESPONDIDA", "CERRADA", "REVISION_ANONIMIZACION"], ids=str)
def test_patch_409_y_404_no_hacen_eco_del_texto_enviado(conn, sesion, mundo, estado) -> None:
    cid = _consulta(sesion, mundo)
    conn.execute(
        text("UPDATE consultas SET estado = CAST(:e AS estado_consulta) WHERE id = :i"),
        {"e": estado, "i": cid},
    )
    with _cliente(sesion, mundo.operador) as c:
        r = _patch(c, cid, {"texto": f"DNI {DNI} y {EMAIL}"})
        r404 = _patch(c, uuid.uuid4(), {"texto": f"DNI {DNI}"})
    assert r.status_code == 409 and r404.status_code == 404
    for resp in (r, r404):
        assert DNI not in resp.text and EMAIL not in resp.text


def test_patch_supervisor_y_otros_perfiles_no_editan_y_no_cambian_nada(conn, sesion, mundo) -> None:
    cid = _consulta(sesion, mundo)
    v = _version(conn, cid)
    with _cliente(sesion, mundo.supervisor) as c:
        r = _patch(c, cid, {"asunto": "Intento de supervisor"})
    assert r.status_code == 403 and _version(conn, cid) == v


def test_patch_texto_no_cambia_vigencia_del_filtro_sql_solo_descarta(conn, sesion, mundo) -> None:
    """Editar la fecha en ABIERTA no toca sugerencias inexistentes ni cambia el estado."""
    cid = _consulta(sesion, mundo)
    with _cliente(sesion, mundo.operador) as c:
        r = _patch(c, cid, {"fecha_problema": date(2026, 1, 2).isoformat()})
    assert r.status_code == 200 and r.json()["estado"] == "ABIERTA" and r.json()["sugerencias"] == []


def test_patch_texto_incompleto_con_c08_no_filtra_en_la_respuesta(conn, sesion, mundo, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    cid = _consulta(sesion, mundo)
    with _cliente(sesion, mundo.operador) as c:
        r = _patch(c, cid, {"texto": TEXTO_C08})
    assert r.status_code == 200
    assert r.json()["estado"] in {"ABIERTA", "REVISION_ANONIMIZACION"}
    assert "30.111.222" not in r.json()["texto_anonimizado"]
    _sin_valores(caplog.text, _todas_las_auditorias(conn))


def test_patch_campo_desconocido_con_dato_personal_no_hace_eco(sesion, mundo) -> None:
    """El 422 por campo desconocido no devuelve el nombre enviado (`campo: null`, mensaje genérico)."""
    cid = _consulta(sesion, mundo)
    with _cliente(sesion, mundo.operador) as c:
        r = _patch(c, cid, {f"DNI {DNI}": 1})
    assert r.status_code == 422 and DNI not in r.text
    assert r.json()["error"]["campo"] is None
