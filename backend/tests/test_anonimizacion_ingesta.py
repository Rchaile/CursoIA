"""Integración del anonimizador real con la ingesta del worker (T-15 + T-13; CP-11, docs/06 paso 6).

Reusa las fixtures de `tests/test_ingesta.py` sin modificarlas. Se saltean sin `AIMA_TEST_DATABASE_URL`.
Todos los datos son sintéticos.
"""

import pytest

from app.modules.anonimizacion.service import TIPOS, anonimizar
from app.workers import ingesta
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


async def test_documento_con_dato_dudoso_va_a_revision_sin_embeddings(esc: Escenario) -> None:  # noqa: F811
    contenido = ("NORMATIVA DUDOSA\n" + _palabras(60) + "\nCUIL 20-30111222-5 mal cargado.\n").encode()
    v = esc.version(contenido, "txt")
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(anonimizar=anonimizar, embeddings=emb))
    estado = esc.estado(v)
    assert (estado.estado, estado.motivo_revision) == ("PARA_REVISION", ingesta.MOTIVO_ANONIMIZACION)
    assert emb.lotes == [] and esc.fragmentos(v) == []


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
