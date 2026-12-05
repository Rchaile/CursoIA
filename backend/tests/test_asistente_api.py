# ruff: noqa: F811 — las fixtures importadas de tests/test_asistente.py se reciben como parámetros
"""Volver a pedir la sugerencia en `EN_ANALISIS` (ajuste pedido por la desarrolladora, 2026-12-05).

Regla (docs/05 "Contrato central"): en `EN_ANALISIS` se admite `POST /consultas/{id}/sugerencias` solo si
la anterior no sirvió: no hay sugerencia (EX-10 no guarda fila), la última fue EX-01, o está `DESCARTADA`.
Con una `ACEPTADA` o una `GENERADA` utilizable → 409 `ESTADO_NO_ADMITE_SUGERENCIA`. Al guardar la nueva,
la anterior `GENERADA` sin información pasa a `DESCARTADA` en la misma transacción, con auditoría.

Reusa las fixtures de `tests/test_asistente.py` (recuperador real con pgvector, generador falso). Se
saltean sin `AIMA_TEST_DATABASE_URL`. Todos los datos son sintéticos.
"""

import pytest
from sqlalchemy import text

from app.gateway_ia import IATimeout
from app.modules.asistente import service
from tests.test_asistente import (  # noqa: F401 — fixtures `engine`, `conn`, `sesion`, `mundo`
    TEXTO_C08,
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


def _sugerencias(conn, cid) -> list[tuple[str, bool, str | None]]:
    filas = conn.execute(
        text(
            "SELECT estado::text, sin_informacion, motivo_descarte FROM sugerencias "
            "WHERE consulta_id = :i ORDER BY estado::text"  # misma transacción: creado_en empata
        ),
        {"i": cid},
    ).all()
    return [(f[0], f[1], f[2]) for f in filas]


def _version(conn, cid) -> int:
    return conn.scalar(text("SELECT version FROM consultas WHERE id = :i"), {"i": cid})


async def _en_analisis_con_ex01(conn, sesion, mundo):
    mundo.manual_dos_versiones()
    cid = _consulta(sesion, mundo)
    r = await _pedir(sesion, mundo, cid, Generador("SIN_INFORMACION"))
    assert r.sin_informacion and r.estado_consulta == "EN_ANALISIS"
    return cid, r.sugerencia_id


async def test_repedir_tras_ex01_da_200_y_descarta_la_anterior(conn, sesion, mundo):
    cid, anterior = await _en_analisis_con_ex01(conn, sesion, mundo)
    version = _version(conn, cid)

    r = await _pedir(sesion, mundo, cid, Generador())

    assert r.estado_consulta == "EN_ANALISIS" and r.texto_sugerido and not r.sin_informacion
    assert _estado(conn, cid) == "EN_ANALISIS"
    assert _sugerencias(conn, cid) == [
        ("DESCARTADA", True, service.MOTIVO_DESCARTE_REEMPLAZO),
        ("GENERADA", False, None),
    ]
    assert _version(conn, cid) == version + 1  # bloqueo optimista aunque no haya transición
    assert (
        "SUGERENCIA_DESCARTADA",
        {
            "estado": "EN_ANALISIS",
            "estado_anterior": "GENERADA",
            "estado_nuevo": "DESCARTADA",
            "motivo_codigo": "SUGERENCIA_REEMPLAZADA",
        },
    ) in _auditorias(conn, anterior)
    # Secuencia de estados: una sola transición (ABIERTA → EN_ANALISIS); el re-pedido no transiciona.
    cambios = [d for a, d in _auditorias(conn, cid) if a == "CONSULTA_ESTADO_CAMBIADO"]
    assert [(c["estado_anterior"], c["estado_nuevo"]) for c in cambios] == [("ABIERTA", "EN_ANALISIS")]


@pytest.mark.parametrize("estado_sugerencia", ["ACEPTADA", "GENERADA"])
async def test_con_sugerencia_utilizable_da_409_sin_llamar_a_la_ia(conn, sesion, mundo, estado_sugerencia):
    mundo.manual_dos_versiones()
    cid = _consulta(sesion, mundo)
    r = await _pedir(sesion, mundo, cid, Generador())
    if estado_sugerencia == "ACEPTADA":
        conn.execute(text("UPDATE sugerencias SET estado = 'ACEPTADA' WHERE id = :i"), {"i": r.sugerencia_id})
    version = _version(conn, cid)
    gen = Generador()
    with pytest.raises(Exception) as exc:
        await _pedir(sesion, mundo, cid, gen)
    assert (getattr(exc.value, "status_code", None), getattr(exc.value, "codigo", None)) == (
        409,
        "ESTADO_NO_ADMITE_SUGERENCIA",
    )
    assert gen.mensajes == [] and _version(conn, cid) == version
    assert [s[0] for s in _sugerencias(conn, cid)] == [estado_sugerencia]


async def test_con_la_anterior_descartada_se_puede_volver_a_pedir(conn, sesion, mundo):
    mundo.manual_dos_versiones()
    cid = _consulta(sesion, mundo)
    r = await _pedir(sesion, mundo, cid, Generador())
    conn.execute(text("UPDATE sugerencias SET estado = 'DESCARTADA' WHERE id = :i"), {"i": r.sugerencia_id})
    r2 = await _pedir(sesion, mundo, cid, Generador())
    assert r2.estado_consulta == "EN_ANALISIS" and r2.sugerencia_id != r.sugerencia_id
    assert [s[0] for s in _sugerencias(conn, cid)] == ["DESCARTADA", "GENERADA"]


async def test_en_analisis_sin_ninguna_sugerencia_ex10_y_luego_otra(conn, sesion, mundo):
    """El caso de la n.º 9 de la base local: EX-10 deja `EN_ANALISIS` sin fila de sugerencia."""
    cid = _consulta(sesion, mundo, "La farmacia no puede validar una receta.", modulo=mundo.modulo_fuera)
    r = await _pedir(sesion, mundo, cid)
    assert r.estado_consulta == "EN_ANALISIS" and r.sugerencia_id is None
    version = _version(conn, cid)
    # Volver a pedir con el mismo módulo: otra vez EX-10, 200, sin fila y sin tocar la versión.
    r2 = await _pedir(sesion, mundo, cid)
    assert r2.avisos == ["FUERA_DE_ALCANCE"] and r2.sugerencia_id is None
    assert _sugerencias(conn, cid) == [] and _version(conn, cid) == version
    # Con el módulo en el piloto (p. ej. tras editar la consulta), la nueva sugerencia se genera.
    mundo.manual_dos_versiones()
    conn.execute(text("UPDATE consultas SET modulo_id = :m WHERE id = :i"), {"m": mundo.modulo_id, "i": cid})
    r3 = await _pedir(sesion, mundo, cid, Generador())
    assert r3.estado_consulta == "EN_ANALISIS" and r3.texto_sugerido and r3.sugerencia_id


async def test_ex03_al_volver_a_pedir_no_descarta_la_anterior(conn, sesion, mundo):
    cid, anterior = await _en_analisis_con_ex01(conn, sesion, mundo)
    r = await _pedir(sesion, mundo, cid, Generador(error=IATimeout()))
    assert r.estado_consulta == "EN_ANALISIS" and r.avisos == ["IA_NO_DISPONIBLE"]
    assert _sugerencias(conn, cid) == [("GENERADA", True, None)]


async def test_ex08_al_volver_a_pedir_pasa_a_revision(conn, sesion, mundo):
    mundo.manual_dos_versiones()
    cid = _consulta(sesion, mundo, TEXTO_C08)
    await _pedir(sesion, mundo, cid, Generador("SIN_INFORMACION"))
    r = await _pedir(sesion, mundo, cid, Generador("Llamá a María Gómez y adjuntá F-60 [F1]."))
    assert r.estado_consulta == "REVISION_ANONIMIZACION" and not r.anonimizacion.ok
    assert "María Gómez" not in (r.texto_sugerido or "")
    assert [s[0] for s in _sugerencias(conn, cid)] == ["DESCARTADA", "GENERADA"]


async def test_lock_optimista_dos_repedidos_revierte_todo(conn, sesion, mundo):
    cid, _ = await _en_analisis_con_ex01(conn, sesion, mundo)
    gen = Generador()
    gen.antes = lambda: conn.execute(
        text("UPDATE consultas SET version = version + 1 WHERE id = :i"), {"i": cid}
    )
    with pytest.raises(Exception) as exc:
        await _pedir(sesion, mundo, cid, gen)
    assert getattr(exc.value, "codigo", None) == "CONFLICTO_CONCURRENTE"
    assert _sugerencias(conn, cid) == [("GENERADA", True, None)]  # nada a medias


async def test_entrada_revisada_a_mano_sigue_sin_ia(conn, sesion, mundo):
    mundo.manual_dos_versiones()
    cid = _consulta(sesion, mundo)
    conn.execute(
        text(
            "UPDATE consultas SET estado = 'EN_ANALISIS', entidades_detectadas = "
            "entidades_detectadas || '{\"revisada_manualmente\": true}'::jsonb WHERE id = :i"
        ),
        {"i": cid},
    )
    gen = Generador()
    with pytest.raises(Exception) as exc:
        await _pedir(sesion, mundo, cid, gen)
    assert getattr(exc.value, "codigo", None) == "ESTADO_NO_ADMITE_SUGERENCIA"
    assert gen.mensajes == []


async def test_supervisor_403_al_volver_a_pedir(conn, sesion, mundo):
    cid, _ = await _en_analisis_con_ex01(conn, sesion, mundo)
    with pytest.raises(Exception) as exc:
        await _pedir(sesion, mundo, cid, usuario=mundo.supervisor)
    assert getattr(exc.value, "status_code", None) == 403
