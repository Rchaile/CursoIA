# ruff: noqa: F811
"""QA de `consultas` (T-16): casos borde y de abuso, escritos contra el contrato (docs/04, 05, 07, 10).

Reutiliza los fixtures de `test_consultas.py`. Los tests con base se saltean sin `AIMA_TEST_DATABASE_URL`.
Los bugs reales se marcan `xfail(strict=True)`. Datos sintéticos únicamente.
"""

import json
import logging
import threading
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import text

from app.core.errors import AppError
from app.modules.consultas import service
from app.modules.consultas.models import EstadoConsulta
from app.modules.consultas.schemas import PAGINA_MAX
from tests.test_consultas import (  # noqa: F401  (fixtures reutilizados)
    ARCHIVO_CONSULTAS,
    CSRF,
    CUIL_SINTETICO,
    DNI_SINTETICO,
    SENSIBLES,
    URL,
    _app,
    _auditorias,
    _Captura,
    _catalogo,
    _json_alta,
    _registrar,
    _usuario,
    conn,
    datos,
    datos_confirmados,
    engine,
    http,
    sesion,
)

E = EstadoConsulta
CENTINELA_TEXTO = "ZXQ-TEXTO-LIBRE-QA-7781"
CENTINELA_SOLICITANTE = "ZXQ-SOLICITANTE-QA-7782"


# ============================================================================ sin base
@pytest.mark.parametrize(
    "valor",
    [
        "no-es-uuid",
        "1",
        "00000000-0000-0000-0000-00000000000g",
        "%00",
        "..%2F..%2Fetc",
        "x" * 5000,
        "ñandú",
        "{}",
    ],
)
def test_uuid_mal_formado_nunca_es_500(valor):
    from fastapi.testclient import TestClient

    for perfil in ("OPERADOR", "SUPERVISOR"):
        with TestClient(_app(_usuario(perfil)), raise_server_exceptions=False) as c:
            r = c.get(f"{URL}/{valor}")
        assert r.status_code in (404, 422), (perfil, valor[:20], r.status_code)
        assert r.json()["error"]["codigo"] in {"NO_ENCONTRADO", "DATOS_INVALIDOS"}


# `PATCH /consultas/{id}` existe desde el ajuste 2026-12-05 (edición de la consulta).
@pytest.mark.parametrize("metodo", ["put", "delete"])
def test_metodos_no_soportados_no_son_500(metodo):
    from fastapi.testclient import TestClient

    with TestClient(_app(_usuario("OPERADOR")), raise_server_exceptions=False) as c:
        r = getattr(c, metodo)(f"{URL}/{uuid.uuid4()}", headers=CSRF)
    assert r.status_code in (404, 405)


@pytest.mark.parametrize("contenido", [b"", b"[]", b"null", b"{no json", b'"texto"'])
def test_cuerpo_que_no_es_objeto_es_422(contenido):
    from fastapi.testclient import TestClient

    with TestClient(_app(_usuario("OPERADOR")), raise_server_exceptions=False) as c:
        r = c.post(URL, content=contenido, headers={**CSRF, "Content-Type": "application/json"})
    assert r.status_code == 422


@pytest.mark.parametrize(
    "cambios",
    [
        {"texto": "\t\n\r  "},
        {"texto": ""},
        {"texto": None},
        {"texto": 12345},
        {"solicitante": "   "},
        {"solicitante": "s" * 201},
        {"solicitante": "nul\x00"},
        {"fecha_problema": "2026-02-30"},
        {"fecha_problema": "9999-12-31"},  # futura: 422 sin tocar la base
        {"fecha_problema": None},
        {"canal_id": "uno"},
        {"canal_id": 1.5},
        {"canal_id": -1},
        {"canal_id": 2**40},
        {"modulo_id": 0},
    ],
)
def test_alta_invalida_es_422_nunca_500(cambios):
    from fastapi.testclient import TestClient

    cuerpo = {
        "fecha_problema": "2026-01-10",
        "canal_id": 1,
        "area_id": 2,
        "modulo_id": 1,
        "solicitante": "Delegación 99 (ficticia)",
        "asunto": "Error al autorizar práctica",
        "texto": f"Error B-412, DNI {DNI_SINTETICO}.",
        **cambios,
    }
    with TestClient(_app(_usuario("OPERADOR")), raise_server_exceptions=False) as c:
        r = c.post(URL, json=cuerpo, headers=CSRF)
    assert r.status_code == 422, r.text
    assert DNI_SINTETICO not in r.text


def test_surrogate_suelto_en_json_no_es_500():
    from fastapi.testclient import TestClient

    crudo = (
        '{"fecha_problema":"2026-01-10","canal_id":1,"area_id":2,"modulo_id":1,'
        '"solicitante":"x","asunto":"Asunto ok","texto":"hola \\ud800 mundo"}'
    ).encode()
    with TestClient(_app(_usuario("OPERADOR")), raise_server_exceptions=False) as c:
        r = c.post(URL, content=crudo, headers={**CSRF, "Content-Type": "application/json"})
    assert r.status_code != 500, r.text


def test_hoy_argentina_medianoche_contra_utc():
    # 00:00 UTC del 5/12 son las 21:00 del 4/12 en Argentina; 03:00 UTC ya es el 5/12 a las 00:00.
    assert service.hoy_argentina(datetime(2026, 12, 5, 0, 0, tzinfo=UTC)) == date(2026, 12, 4)
    assert service.hoy_argentina(datetime(2026, 12, 5, 2, 59, 59, tzinfo=UTC)) == date(2026, 12, 4)
    assert service.hoy_argentina(datetime(2026, 12, 5, 3, 0, 0, tzinfo=UTC)) == date(2026, 12, 5)
    assert service.hoy_argentina(datetime(2026, 12, 31, 23, 59, tzinfo=UTC)) == date(2026, 12, 31)
    assert service.hoy_argentina(datetime(2027, 1, 1, 2, 59, tzinfo=UTC)) == date(2026, 12, 31)


# ============================================================================ con base
def _reloj(monkeypatch, instante: datetime) -> None:
    """Fija `datetime.now` dentro de `service` (para el borde de la fecha)."""

    class Falso(datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[override]
            return instante.astimezone(tz) if tz else instante.replace(tzinfo=None)

    monkeypatch.setattr(service, "datetime", Falso)


def test_fecha_hoy_y_manana_contra_el_reloj_real(http, datos):
    hoy = service.hoy_argentina()
    assert http.c.post(URL, json=_json_alta(datos, fecha_problema=hoy), headers=CSRF).status_code == 201
    r = http.c.post(URL, json=_json_alta(datos, fecha_problema=hoy + timedelta(days=1)), headers=CSRF)
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "FECHA_PROBLEMA_FUTURA"


def test_fecha_medianoche_argentina_22_30_local_no_acepta_el_dia_utc_siguiente(http, datos, monkeypatch):
    # 01:30 UTC del 10/01 = 22:30 del 9/01 en Argentina: el 10/01 todavía es "mañana" para la mesa.
    _reloj(monkeypatch, datetime(2026, 1, 10, 1, 30, tzinfo=UTC))
    r = http.c.post(URL, json=_json_alta(datos, fecha_problema=date(2026, 1, 10)), headers=CSRF)
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "FECHA_PROBLEMA_FUTURA"
    ok = http.c.post(URL, json=_json_alta(datos, fecha_problema=date(2026, 1, 9)), headers=CSRF)
    assert ok.status_code == 201, ok.text


def test_fecha_pasada_la_medianoche_argentina_se_acepta(http, datos, monkeypatch):
    # 03:00 UTC del 10/01 = 00:00 del 10/01 en Argentina: el 10/01 ya es hoy.
    _reloj(monkeypatch, datetime(2026, 1, 10, 3, 0, tzinfo=UTC))
    r = http.c.post(URL, json=_json_alta(datos, fecha_problema=date(2026, 1, 10)), headers=CSRF)
    assert r.status_code == 201, r.text
    r = http.c.post(URL, json=_json_alta(datos, fecha_problema=date(2026, 1, 11)), headers=CSRF)
    assert r.status_code == 422


def test_fecha_muy_antigua_no_es_500(http, datos):
    r = http.c.post(URL, json=_json_alta(datos, fecha_problema=date(1, 1, 1)), headers=CSRF)
    assert r.status_code in (201, 422), r.text


def _crudo(datos, **cambios) -> dict:
    """Cuerpo sin validar por el schema (para mandar valores que el schema rechaza)."""
    return {**_json_alta(datos), **cambios}


def _texto_ok(http, datos, texto: str):
    return http.c.post(URL, json=_crudo(datos, texto=texto), headers=CSRF)


def test_texto_en_el_maximo_de_longitud(conn, http, datos):
    texto = ("a" * 9_980) + f" DNI {DNI_SINTETICO}"[:20]
    assert len(texto) <= 10_000
    r = _texto_ok(http, datos, texto)
    assert r.status_code == 201, r.text
    assert len(r.json()["texto_original"]) == len(texto)
    texto = "b" * 10_000
    r = _texto_ok(http, datos, texto)
    assert r.status_code == 201, r.text
    assert _texto_ok(http, datos, "b" * 10_001).status_code == 422


def test_texto_con_dni_al_final_del_maximo_se_anonimiza(http, datos):
    relleno = "x " * 4_990  # 9.980 caracteres
    texto = relleno + f"DNI {DNI_SINTETICO}"
    assert len(texto) <= 10_000
    r = _texto_ok(http, datos, texto)
    assert r.status_code == 201, r.text
    assert DNI_SINTETICO not in r.json()["texto_anonimizado"]


@pytest.mark.parametrize(
    "texto",
    [
        "Ñandú con acentos: áéíóú ü ç — “comillas” ¿qué pasa?",
        "Emoji 😀🏥 y CJK 漢字 y árabe مرحبا",
        "é combinante y ​cero-ancho​",
        "línea1\nlínea2\r\n\ttabulado",
        "<script>alert(1)</script> ' OR 1=1 -- ; DROP TABLE consultas;",
        "‮dni invertido‬",
    ],
)
def test_texto_unicode_y_caracteres_raros(conn, http, datos, texto):
    r = _texto_ok(http, datos, texto)
    assert r.status_code == 201, r.text
    cuerpo = r.json()
    assert cuerpo["texto_original"] == texto.strip()
    assert conn.scalar(text("SELECT count(*) FROM consultas WHERE id = :i"), {"i": cuerpo["id"]}) == 1


def test_texto_solo_con_espacios_o_nul_no_se_guarda(conn, http, datos):
    antes = conn.scalar(text("SELECT count(*) FROM consultas"))
    for malo in ("   \n\t ", "ab\x00cd", "\x00"):
        assert _texto_ok(http, datos, malo).status_code == 422
    r = http.c.post(URL, json=_crudo(datos, solicitante="a\x00b"), headers=CSRF)
    assert r.status_code == 422
    assert conn.scalar(text("SELECT count(*) FROM consultas")) == antes


def test_ids_de_catalogo_de_otro_tipo(conn, http, datos):
    marca = _catalogo(conn, "MARCA", f"QA_{uuid.uuid4().hex[:6]}")
    for campo, valor, codigo in [
        ("canal_id", marca, "CANAL_INVALIDO"),
        ("area_id", marca, "AREA_INVALIDA"),
        ("canal_id", datos.areas["CASA_CENTRAL"], "CANAL_INVALIDO"),
        ("area_id", datos.canales["CORREO"], "AREA_INVALIDA"),
    ]:
        r = http.c.post(URL, json=_json_alta(datos, **{campo: valor}), headers=CSRF)
        assert r.status_code == 422, (campo, r.text)
        assert r.json()["error"]["codigo"] == codigo


def test_catalogo_inactivo_de_area_es_422(conn, http, datos):
    conn.execute(text("UPDATE catalogos SET activo = false WHERE id = :i"), {"i": datos.areas["AFILIADOS"]})
    r = http.c.post(URL, json=_json_alta(datos, area_id=datos.areas["AFILIADOS"]), headers=CSRF)
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "AREA_INVALIDA"


# ---------------------------------------------------------------------------- mesa compartida (decisión 2026-12-04)
def test_detalle_de_otro_operador_es_200_e_inexistente_404(http, sesion, datos):
    otra = _registrar(sesion, datos, datos.operador2, texto=f"DNI {DNI_SINTETICO} {CENTINELA_TEXTO}")
    r_otra = http.c.get(f"{URL}/{otra.id}")
    r_nula = http.c.get(f"{URL}/{uuid.uuid4()}")
    assert r_otra.status_code == 200 and r_otra.json()["id"] == str(otra.id)
    assert r_nula.status_code == 404
    # El UUID en mayúsculas es el mismo recurso.
    r_mayus = http.c.get(f"{URL}/{str(otra.id).upper()}")
    assert r_mayus.status_code == 200 and r_mayus.json()["id"] == str(otra.id)
    assert CENTINELA_TEXTO not in r_nula.text


def test_detalle_de_otro_operador_no_audita_acceso_denegado(conn, http, sesion, datos):
    otra = _registrar(sesion, datos, datos.operador2)
    assert http.c.get(f"{URL}/{str(otra.id).upper()}").status_code == 200
    assert _auditorias(conn, otra.id, "ACCESO_DENEGADO") == []


def test_inexistente_no_audita_acceso_denegado(conn, http, datos):
    antes = conn.scalar(text("SELECT count(*) FROM auditoria WHERE accion = 'ACCESO_DENEGADO'"))
    assert http.c.get(f"{URL}/{uuid.uuid4()}").status_code == 404
    assert conn.scalar(text("SELECT count(*) FROM auditoria WHERE accion = 'ACCESO_DENEGADO'")) == antes


def test_supervisor_ve_detalle_de_cualquiera_sin_auditar_denegado(conn, http, sesion, datos):
    d = _registrar(sesion, datos, datos.operador2)
    http.usuario = datos.supervisor
    assert http.c.get(f"{URL}/{d.id}").status_code == 200
    assert _auditorias(conn, d.id, "ACCESO_DENEGADO") == []


# ---------------------------------------------------------------------------- bandeja compartida
def test_operador_ve_todas_incluso_con_filtros(http, sesion, datos):
    mia = _registrar(sesion, datos, datos.operador1, canal_id=datos.canales["CORREO"]).id
    otra = _registrar(sesion, datos, datos.operador2, canal_id=datos.canales["CORREO"]).id
    hoy = service.hoy_argentina()
    variantes = [
        {},
        {"canal": datos.canales["CORREO"]},
        {"estado": "ABIERTA"},
        {"desde": hoy.isoformat(), "hasta": hoy.isoformat()},
        {"canal": datos.canales["CORREO"], "estado": "ABIERTA", "desde": hoy.isoformat()},
        {"tamano": 100, "pagina": 1},
    ]
    for usuario in (datos.operador1, datos.operador2):
        http.usuario = usuario
        for params in variantes:
            r = http.c.get(URL, params=params)
            assert r.status_code == 200, (params, r.text)
            ids = {i["id"] for i in r.json()["items"]}
            assert {str(mia), str(otra)} <= ids, params
            assert r.json()["total"] >= 2, params
    # Un parámetro desconocido (operador_id) no filtra ni rompe.
    r = http.c.get(URL, params={"operador_id": str(datos.operador2.id)})
    assert r.status_code in (200, 422)
    if r.status_code == 200:
        assert {str(mia), str(otra)} <= {i["id"] for i in r.json()["items"]}


# ---------------------------------------------------------------------------- paginación
def test_paginacion_fuera_de_rango(http, sesion, datos):
    _registrar(sesion, datos)
    r = http.c.get(URL, params={"pagina": PAGINA_MAX})
    assert r.status_code == 200, r.text
    assert r.json()["items"] == [] and r.json()["total"] == 1
    for params in (
        {"pagina": PAGINA_MAX + 1},
        {"pagina": 2**63},
        {"pagina": 2**200},
        {"pagina": -1},
        {"pagina": "x"},
        {"tamano": -5},
        {"tamano": 101},
        {"tamano": 2**70},
        {"canal": 0},
        {"canal": 40000},
        {"canal": "x"},
    ):
        assert http.c.get(URL, params=params).status_code == 422, params


def test_pagina_enorme_con_tamano_maximo_es_200(http, sesion, datos):
    r = http.c.get(URL, params={"pagina": PAGINA_MAX, "tamano": 100})
    assert r.status_code == 200, r.text


def test_filtro_hasta_en_fecha_maxima_no_es_500(http, datos):
    # `hasta + timedelta(days=1)` desborda con date.max (OverflowError).
    r = http.c.get(URL, params={"hasta": "9999-12-31"})
    assert r.status_code in (200, 422), r.text


def test_filtro_desde_en_fecha_minima_no_es_500(http, datos):
    r = http.c.get(URL, params={"desde": "0001-01-01"})
    assert r.status_code in (200, 422), r.text


def test_filtros_de_fecha_borde_de_dia_argentina(http, sesion, conn, datos):
    d = _registrar(sesion, datos)
    # Registrada a las 23:30 hora Argentina del 3/01 (02:30 UTC del 4/01): pertenece al 3/01.
    conn.execute(
        text("UPDATE consultas SET fecha_registro = :f WHERE id = :i"),
        {"f": datetime(2026, 1, 4, 2, 30, tzinfo=UTC), "i": d.id},
    )

    def ids(**p):
        return {i["id"] for i in http.c.get(URL, params=p).json()["items"]}

    assert str(d.id) in ids(desde="2026-01-03", hasta="2026-01-03")
    assert str(d.id) not in ids(desde="2026-01-04", hasta="2026-01-04")
    assert str(d.id) not in ids(hasta="2026-01-02")


# ---------------------------------------------------------------------------- texto_original
def test_ninguna_respuesta_expone_texto_original_donde_no_corresponde(http, sesion, datos):
    texto = f"{CENTINELA_TEXTO} DNI {DNI_SINTETICO}"
    d = _registrar(sesion, datos, datos.operador2, texto=texto, solicitante=CENTINELA_SOLICITANTE)
    # Otro operador (mesa compartida): la bandeja muestra el solicitante (docs/08) pero nunca el texto;
    # el detalle sí lo trae (200); los errores, nada.
    bandeja_op = http.c.get(URL, params={"tamano": 100})
    assert CENTINELA_TEXTO not in bandeja_op.text and "texto_original" not in bandeja_op.text
    detalle_op = http.c.get(f"{URL}/{d.id}")
    assert detalle_op.status_code == 200 and detalle_op.json()["texto_original"] == texto
    error = http.c.get(URL, params={"pagina": 0})
    assert CENTINELA_TEXTO not in error.text and CENTINELA_SOLICITANTE not in error.text
    # Supervisor: la bandeja nunca lleva texto (el detalle sí, por docs/07).
    http.usuario = datos.supervisor
    bandeja = http.c.get(URL, params={"tamano": 100})
    assert CENTINELA_TEXTO not in bandeja.text and "texto_anonimizado" not in bandeja.text
    assert "texto_original" not in bandeja.text
    # Perfiles sin permiso: 403 sin texto.
    http.usuario = datos.referente
    for r in (
        http.c.get(URL),
        http.c.get(f"{URL}/{d.id}"),
        http.c.post(URL, json=_json_alta(datos), headers=CSRF),
    ):
        assert r.status_code == 403
        assert CENTINELA_TEXTO not in r.text and "texto_original" not in r.text


def test_detalle_anonimizacion_no_expone_valores(http, sesion, datos):
    d = _registrar(sesion, datos, texto=f"DNI {DNI_SINTETICO} y CUIL {CUIL_SINTETICO}")
    r = http.c.get(f"{URL}/{d.id}").json()
    assert DNI_SINTETICO not in json.dumps(r["anonimizacion"])
    assert CUIL_SINTETICO not in json.dumps(r["anonimizacion"])
    assert all(s not in r["texto_anonimizado"] for s in SENSIBLES)


# ---------------------------------------------------------------------------- auditoría
def _filas_auditoria_json(conn, entidad_id) -> str:
    filas = conn.execute(
        text("SELECT row_to_json(a)::text AS j FROM auditoria a WHERE entidad_id = :e"),
        {"e": str(entidad_id)},
    ).all()
    return "\n".join(f.j for f in filas)


def test_auditoria_sin_texto_libre_ni_dni(conn, http, sesion, datos):
    from app.modules.consultas import service as s

    texto = f"{CENTINELA_TEXTO} DNI {DNI_SINTETICO} CUIL {CUIL_SINTETICO}"
    d = _registrar(sesion, datos, texto=texto, solicitante=CENTINELA_SOLICITANTE)
    s.transicionar(sesion, d.id, E.EN_ANALISIS, usuario_id=datos.operador1.id)
    sesion.commit()
    with pytest.raises(AppError):  # supervisor no actúa: ACCESO_DENEGADO con ruta
        s.obtener_para_actuar(
            sesion, d.id, datos.supervisor, s.ContextoPedido("POST", f"{URL}/{d.id}/cierre")
        )
    volcado = _filas_auditoria_json(conn, d.id)
    assert "CONSULTA_REGISTRADA" in volcado and "ACCESO_DENEGADO" in volcado
    for prohibido in (CENTINELA_TEXTO, CENTINELA_SOLICITANTE, DNI_SINTETICO, "30111222", CUIL_SINTETICO):
        assert prohibido not in volcado, prohibido


def test_auditoria_de_alta_invalida_no_se_crea(conn, http, datos):
    antes = conn.scalar(text("SELECT count(*) FROM auditoria WHERE accion = 'CONSULTA_REGISTRADA'"))
    http.c.post(URL, json=_json_alta(datos, fecha_problema=date.today() + timedelta(days=2)), headers=CSRF)
    http.c.post(URL, json=_json_alta(datos, canal_id=32000), headers=CSRF)
    assert conn.scalar(text("SELECT count(*) FROM auditoria WHERE accion = 'CONSULTA_REGISTRADA'")) == antes


# ---------------------------------------------------------------------------- transiciones
def test_todas_las_transiciones_invalidas_son_409(conn, sesion, datos):
    for origen in EstadoConsulta:
        for destino in EstadoConsulta:
            if service.transicion_valida(origen, destino):
                continue
            d = _registrar(sesion, datos)
            conn.execute(
                text("UPDATE consultas SET estado = :e WHERE id = :i"), {"e": origen.value, "i": d.id}
            )
            sesion.expire_all()
            with pytest.raises(AppError) as exc:
                service.transicionar(sesion, d.id, destino, usuario_id=datos.operador1.id)
            assert (exc.value.status_code, exc.value.codigo) == (409, "TRANSICION_INVALIDA"), (
                origen,
                destino,
            )
            assert _auditorias(conn, d.id, "CONSULTA_ESTADO_CAMBIADO") == []


def test_cerrada_es_terminal_y_no_cambia_version(conn, sesion, datos):
    d = _registrar(sesion, datos)
    for destino in (E.EN_ANALISIS, E.RESPONDIDA, E.CERRADA):
        service.transicionar(sesion, d.id, destino, usuario_id=datos.operador1.id)
    sesion.commit()
    version = conn.scalar(text("SELECT version FROM consultas WHERE id = :i"), {"i": d.id})
    for destino in EstadoConsulta:
        with pytest.raises(AppError):
            service.transicionar(sesion, d.id, destino, usuario_id=datos.operador1.id)
    assert conn.scalar(text("SELECT version FROM consultas WHERE id = :i"), {"i": d.id}) == version


def _dos_transiciones_simultaneas(engine, consulta_id, usuario_id, destinos):
    """A transiciona sin confirmar; B intenta lo mismo y queda esperando el lock; luego A confirma."""
    from sqlalchemy.orm import Session

    resultados: dict[str, object] = {}
    a_listo = threading.Event()

    def hilo_a() -> None:
        with Session(engine, autoflush=False) as s:
            try:
                service.transicionar(s, consulta_id, destinos[0], usuario_id=usuario_id)
                a_listo.set()
                threading.Event().wait(1.0)  # B se bloquea en el UPDATE mientras A retiene la fila
                s.commit()
                resultados["A"] = "ok"
            except AppError as exc:
                s.rollback()
                resultados["A"] = exc.codigo
                a_listo.set()

    def hilo_b() -> None:
        a_listo.wait(10)
        with Session(engine, autoflush=False) as s:
            try:
                service.transicionar(s, consulta_id, destinos[1], usuario_id=usuario_id)
                s.commit()
                resultados["B"] = "ok"
            except AppError as exc:
                s.rollback()
                resultados["B"] = exc.codigo

    hilos = [threading.Thread(target=hilo_a), threading.Thread(target=hilo_b)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=30)
    return resultados


@pytest.mark.parametrize(
    "destinos",
    [
        (E.EN_ANALISIS, E.EN_ANALISIS),
        (E.EN_ANALISIS, E.PENDIENTE_SUGERENCIA),
        (E.REVISION_ANONIMIZACION, E.EN_ANALISIS),
    ],
)
def test_transiciones_concurrentes_gana_una_sola(engine, datos_confirmados, destinos):
    from sqlalchemy.orm import Session

    with Session(engine, autoflush=False) as s:
        d = _registrar(s, datos_confirmados)
    res = _dos_transiciones_simultaneas(engine, d.id, datos_confirmados.operador1.id, destinos)
    assert res["A"] == "ok"
    assert res["B"] in {"CONFLICTO_CONCURRENTE", "TRANSICION_INVALIDA"}, res
    with engine.connect() as c:
        fila = c.execute(text("SELECT estado::text, version FROM consultas WHERE id = :i"), {"i": d.id}).one()
        n_audit = c.scalar(
            text(
                "SELECT count(*) FROM auditoria WHERE entidad_id = :e AND accion = 'CONSULTA_ESTADO_CAMBIADO'"
            ),
            {"e": str(d.id)},
        )
    assert fila.estado == destinos[0].value
    assert fila.version == 2  # una sola transición aplicada
    assert n_audit == 1


# ---------------------------------------------------------------------------- grep de datos personales
def test_grep_dni_cuil_sinteticos_c01_c17_en_toda_la_salida(conn, http, sesion, datos):
    casos = [json.loads(x) for x in ARCHIVO_CONSULTAS.read_text(encoding="utf-8").splitlines() if x]
    valores = [
        p["valor"]
        for c in casos
        for p in c["datos_personales"]
        if p["tipo"] in {"DNI", "CUIL", "CUIT", "NRO_AFILIADO"}
    ]
    assert valores, "el set sintético debería traer identificadores"
    captura = _Captura()
    raiz = logging.getLogger()
    nivel = raiz.level
    raiz.addHandler(captura)
    raiz.setLevel(logging.DEBUG)
    salidas: list[str] = []
    ids: list[str] = []
    try:
        for c in casos:
            cuerpo = {
                "fecha_problema": c["fecha_problema"],
                "canal_id": datos.canales[c["canal"]],
                "area_id": datos.areas[c["area"]],
                "modulo_id": datos.modulos[c["modulo"]],
                "solicitante": c["solicitante"],
                "asunto": "Consulta sintética de prueba",
                "texto": c["texto"],
            }
            r = http.c.post(URL, json=cuerpo, headers=CSRF)
            assert r.status_code == 201
            ids.append(r.json()["id"])
            salidas.append(r.json()["texto_anonimizado"])
            salidas.append(json.dumps(r.json()["anonimizacion"]))
        salidas.append(http.c.get(URL, params={"tamano": 100}).text)
        http.usuario = datos.operador2
        salidas.append(http.c.get(URL, params={"tamano": 100}).text)
        # Mesa compartida: el detalle de otro operador trae el texto original (por diseño); se revisa
        # todo lo demás del detalle.
        for i in ids:
            det = http.c.get(f"{URL}/{i}").json()
            det.pop("texto_original")
            salidas.append(json.dumps(det, ensure_ascii=False))
    finally:
        raiz.removeHandler(captura)
        raiz.setLevel(nivel)
    auditoria = "\n".join(_filas_auditoria_json(conn, i) for i in ids)
    entidades = "\n".join(
        str(x)
        for x in conn.scalars(
            text("SELECT entidades_detectadas::text FROM consultas WHERE id = ANY(:ids)"), {"ids": ids}
        )
    )
    todo = "\n".join(salidas + captura.textos + [auditoria, entidades])
    for v in valores:
        assert v not in todo, v
