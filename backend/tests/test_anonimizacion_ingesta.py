"""Integración del anonimizador real con la ingesta del worker (T-15 + T-13; CP-11, docs/06 paso 6).

Reusa las fixtures de `tests/test_ingesta.py` sin modificarlas. Se saltean sin `AIMA_TEST_DATABASE_URL`.
Todos los datos son sintéticos.
"""

import logging
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.modules.anonimizacion.service import TIPOS, anonimizar
from tests.test_ingesta import (  # noqa: F401 — fixtures `engine` y `esc` reutilizadas
    EmbeddingsFalsos,
    Escenario,
    _palabras,
    engine,
    esc,
)

SENSIBLES = (
    "30.111.222",
    "30111222",
    "32.444.555",
    "20-30111222-0",
    "20301112220",
    "27-35666777-3",
    "maria.gomez@ejemplo.test",
    "381-4556677",
    "María Gómez",
    "Juan Pérez",
)


def _documento_con_datos() -> bytes:
    return (
        "NORMATIVA DE PRUEBA DE ANONIMIZACION\n"
        + _palabras(60)
        + "\nLlama la afiliada María Gómez, DNI 30.111.222, CUIL 20-30111222-0, "
        "correo maria.gomez@ejemplo.test, teléfono 381-4556677.\n"
        "2.1 Caso del Sr. Juan Pérez DNI 32.444.555\n"
        + _palabras(60, "otra")
        + "\nCUIL 27-35666777-3 y documento 30111222 (sin puntos).\n"
    ).encode()


async def test_ningun_dato_sintetico_llega_a_embeddings_ni_a_fragmentos(esc: Escenario) -> None:  # noqa: F811
    v = esc.version(_documento_con_datos(), "txt")
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(anonimizar=anonimizar, embeddings=emb))

    assert esc.estado(v).estado == "INDEXADA"
    enviados = [t for lote in emb.lotes for t in lote]
    frags = esc.fragmentos(v)
    assert enviados and frags
    guardado = " ".join([f.texto for f in frags] + [f.titulo_seccion or "" for f in frags])
    for valor in SENSIBLES:
        assert all(valor not in t for t in enviados), valor
        assert valor not in guardado, valor
    todo = " ".join(enviados)
    for m in ("<DNI>", "<CUIL>", "<EMAIL>", "<TELEFONO>", "<NOMBRE>"):
        assert m in todo
    assert any(f.titulo_seccion and "<DNI>" in f.titulo_seccion for f in frags)  # título anonimizado


async def test_documento_con_cuil_dv_invalido_se_indexa_con_marcador(esc: Escenario) -> None:  # noqa: F811
    """ADR-018: antes iba a PARA_REVISION. El CUIL con DV inválido se reemplaza igual por `<CUIL>`, así
    que el motivo residual `CUIL_DV_INVALIDO` ya no frena la ingesta de un documento."""
    contenido = ("NORMATIVA DUDOSA\n" + _palabras(60) + "\nCUIL 20-30111222-5 mal cargado.\n").encode()
    v = esc.version(contenido, "txt")
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(anonimizar=anonimizar, embeddings=emb))
    assert esc.estado(v).estado == "INDEXADA"
    enviados = " ".join(t for lote in emb.lotes for t in lote)
    assert "20-30111222-5" not in enviados and "<CUIL>" in enviados
    assert all("20-30111222-5" not in f.texto for f in esc.fragmentos(v))
    assert _auditoria_indexada(esc, v) == ["CUIL_DV_INVALIDO"]


async def test_norma_iso_con_numero_largo_se_indexa(esc: Escenario, caplog) -> None:  # noqa: F811
    """El caso de "Autorizaciones": "ISO 9001-2015" da NUMERO_RESIDUAL y antes trababa el documento."""
    contenido = (
        "AUTORIZACIONES\n" + _palabras(60) + "\nEl circuito cumple la norma ISO 9001-2015 vigente.\n"
    ).encode()
    v = esc.version(contenido, "txt")
    emb = EmbeddingsFalsos()
    caplog.set_level(logging.INFO, logger="aima.worker.ingesta")
    await esc.correr(esc.deps(anonimizar=anonimizar, embeddings=emb))
    estado = esc.estado(v)
    assert (estado.estado, estado.motivo_revision) == ("INDEXADA", None)
    frags = esc.fragmentos(v)
    assert frags and any("ISO 9001-2015" in f.texto for f in frags)  # no es un dato personal: queda
    assert _auditoria_indexada(esc, v) == ["NUMERO_RESIDUAL"]
    residual = [r.getMessage() for r in caplog.records if "anonimizacion_residual" in r.getMessage()]
    assert residual and "NUMERO_RESIDUAL:" in residual[0]
    assert all("9001" not in r.getMessage() for r in caplog.records)  # solo códigos, nunca el valor


async def test_dni_con_formato_se_indexa_con_marcador(esc: Escenario) -> None:  # noqa: F811
    contenido = (
        "PROCEDIMIENTO\n" + _palabras(60) + "\nEjemplo: el afiliado con DNI 30.111.222 pide el turno.\n"
    ).encode()
    v = esc.version(contenido, "txt")
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(anonimizar=anonimizar, embeddings=emb))
    assert esc.estado(v).estado == "INDEXADA"
    frags = esc.fragmentos(v)
    assert any("<DNI>" in f.texto for f in frags)
    assert all("30.111.222" not in f.texto for f in frags)
    assert all("30.111.222" not in t for lote in emb.lotes for t in lote)


async def test_documento_vacio_sigue_en_para_revision(esc: Escenario) -> None:  # noqa: F811
    v = esc.version(b"   \n  ", "txt")
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(anonimizar=anonimizar, embeddings=emb))
    estado = esc.estado(v)
    assert estado.estado == "PARA_REVISION" and estado.motivo_revision
    assert emb.lotes == [] and esc.fragmentos(v) == []


async def test_texto_excedido_bloquea_con_motivo_simple_y_pagina(esc: Escenario) -> None:  # noqa: F811
    """`TEXTO_EXCEDIDO` sigue bloqueando; el motivo dice el porqué y la página, sin ningún valor."""

    def excedido(texto: str, modo: str) -> SimpleNamespace:
        return SimpleNamespace(texto="", completo=False, motivos=("TEXTO_EXCEDIDO",))

    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(anonimizar=excedido, embeddings=emb))
    estado = esc.estado(v)
    assert estado.estado == "PARA_REVISION"
    assert estado.motivo_revision.startswith("Página 1: ")
    assert "demasiado larga" in estado.motivo_revision
    assert emb.lotes == [] and esc.fragmentos(v) == []


async def test_residual_informado_por_el_anonimizador_no_bloquea(esc: Escenario) -> None:  # noqa: F811
    def residual(texto: str, modo: str) -> SimpleNamespace:
        return SimpleNamespace(
            texto=texto, completo=False, motivos=("CONTEXTO_SIN_MARCAR", "NUMERO_RESIDUAL")
        )

    v = esc.version(("DOC\n" + _palabras(80)).encode(), "txt")
    await esc.correr(esc.deps(anonimizar=residual))
    assert esc.estado(v).estado == "INDEXADA"
    assert _auditoria_indexada(esc, v) == ["CONTEXTO_SIN_MARCAR", "NUMERO_RESIDUAL"]


def _auditoria_indexada(esc: Escenario, version_id) -> list[str] | None:  # noqa: F811
    with esc.engine.connect() as c:
        detalle = c.execute(
            text(
                "SELECT valor_nuevo FROM auditoria WHERE accion = 'VERSION_PROCESADA' AND entidad_id = :v "
                "ORDER BY id DESC LIMIT 1"
            ),
            {"v": str(version_id)},
        ).scalar_one()
    assert detalle["estado"] == "INDEXADA"
    return detalle["motivo_codigo"]


@pytest.mark.parametrize(
    "archivo",
    [
        "manual_circuitos_sia_v1.pdf",
        "guia_errores_frecuentes_sia_v1.pdf",
        "normativa_internacion_domiciliaria_v2.txt",
        "planilla_prestaciones_v1.csv",
    ],
)
async def test_documentos_sinteticos_se_indexan_con_el_anonimizador_real(
    esc: Escenario,  # noqa: F811
    archivo: str,
) -> None:
    v = esc.sintetico(archivo)
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(anonimizar=anonimizar, embeddings=emb))
    assert esc.estado(v).estado == "INDEXADA"
    enviados = [t for lote in emb.lotes for t in lote]
    assert enviados and not any(f"<{tipo}>" in t for tipo in TIPOS for t in enviados)  # sin falsos positivos
