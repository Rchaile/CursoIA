import httpx
import pytest

from app import gateway_ia
from app.core import salud


@pytest.fixture(autouse=True)
def _gateway_limpio():
    gateway_ia.establecer_gateway(None)
    yield
    gateway_ia.establecer_gateway(None)


def _mock_salud(monkeypatch, db_ok: bool, ia_ok: bool):
    async def fake_db():
        return db_ok

    async def fake_ia():
        return ia_ok

    monkeypatch.setattr(salud, "verificar_db", fake_db)
    monkeypatch.setattr(salud, "verificar_ia", fake_ia)


def test_salud_ok(client, monkeypatch):
    _mock_salud(monkeypatch, db_ok=True, ia_ok=True)
    r = client.get("/api/v1/salud")
    assert r.status_code == 200
    assert r.json() == {"estado": "ok", "db": "ok", "ia": "ok", "circuito": "cerrado"}
    assert r.headers.get("X-Request-ID")


def test_salud_ia_caida_es_degradado_con_200(client, monkeypatch):
    _mock_salud(monkeypatch, db_ok=True, ia_ok=False)
    r = client.get("/api/v1/salud")
    assert r.status_code == 200
    assert r.json()["estado"] == "degradado"
    assert r.json()["ia"] == "error"


def test_salud_db_caida_es_503(client, monkeypatch):
    _mock_salud(monkeypatch, db_ok=False, ia_ok=True)
    r = client.get("/api/v1/salud")
    assert r.status_code == 503
    assert r.json() == {"estado": "degradado", "db": "error", "ia": "ok", "circuito": "cerrado"}


def test_salud_db_real_inalcanzable_responde_rapido(client, monkeypatch):
    # DATABASE_URL de test apunta a 127.0.0.1:1 (cerrado): ping_db devuelve False sin colgarse.
    async def fake_ia():
        return True

    monkeypatch.setattr(salud, "verificar_ia", fake_ia)
    r = client.get("/api/v1/salud")
    assert r.status_code == 503
    assert r.json()["db"] == "error"


def test_salud_chequeo_lento_se_corta_por_timeout(client, monkeypatch):
    import asyncio

    async def lento():
        await asyncio.sleep(10)
        return True

    async def rapido():
        return True

    monkeypatch.setattr(salud, "TIMEOUT_CHEQUEO_S", 0.1)
    monkeypatch.setattr(salud, "verificar_ia", lento)
    monkeypatch.setattr(salud, "verificar_db", rapido)
    r = client.get("/api/v1/salud")
    assert r.status_code == 200
    assert r.json()["ia"] == "error"


def test_salud_no_expone_datos_internos(client, monkeypatch):
    _mock_salud(monkeypatch, db_ok=True, ia_ok=True)
    texto = client.get("/api/v1/salud").text
    for prohibido in ("qwen", "bge", "ollama", "postgres", "version", "11434"):
        assert prohibido not in texto.lower()


def _usar_gateway(handler) -> None:
    gateway_ia.establecer_gateway(gateway_ia.GatewayIA(transport=httpx.MockTransport(handler)))


def test_salud_informa_circuito_abierto_del_gateway(client, monkeypatch):
    _mock_salud(monkeypatch, db_ok=True, ia_ok=False)
    monkeypatch.setattr(gateway_ia, "estado_circuito", lambda: "abierto")
    r = client.get("/api/v1/salud")
    assert r.status_code == 200
    assert r.json()["circuito"] == "abierto"


def test_salud_circuito_ilegible_es_desconocido(client, monkeypatch):
    def falla():
        raise RuntimeError("sin gateway")

    _mock_salud(monkeypatch, db_ok=True, ia_ok=True)
    monkeypatch.setattr(gateway_ia, "estado_circuito", falla)
    r = client.get("/api/v1/salud")
    assert r.status_code == 200
    assert r.json()["circuito"] == "desconocido"


@pytest.mark.parametrize(
    ("modelos", "esperado"),
    [
        (["qwen2.5:3b-instruct", "bge-m3:latest"], True),
        (["qwen2.5:3b-instruct"], False),
        ([], False),
    ],
)
async def test_verificar_ia_usa_ping_del_gateway(monkeypatch, modelos, esperado):
    def handler(request):
        assert request.url.path == "/api/tags"
        return httpx.Response(200, json={"models": [{"name": m} for m in modelos]})

    _usar_gateway(handler)
    assert await salud.verificar_ia() is esperado


async def test_verificar_ia_ollama_caido():
    def handler(request):
        raise httpx.ConnectError("sin conexión", request=request)

    _usar_gateway(handler)
    assert await salud.verificar_ia() is False


async def test_verificar_ia_error_http():
    _usar_gateway(lambda r: httpx.Response(500))
    assert await salud.verificar_ia() is False


async def test_verificar_ia_no_lanza_si_el_gateway_falla(monkeypatch):
    async def explota():
        raise RuntimeError("inesperado")

    monkeypatch.setattr(gateway_ia, "ping", explota)
    assert await salud.verificar_ia() is False


async def test_verificar_ia_no_cuenta_como_falla_del_circuito():
    _usar_gateway(lambda r: httpx.Response(500))
    for _ in range(5):
        await salud.verificar_ia()
    assert gateway_ia.estado_circuito() == "cerrado"


def test_lifespan_cierra_el_gateway_al_apagar(monkeypatch):
    from fastapi.testclient import TestClient

    import app.main as modulo_main

    llamadas = []

    async def fake_cerrar():
        llamadas.append(True)

    monkeypatch.setattr(modulo_main, "cerrar_gateway", fake_cerrar)
    with TestClient(modulo_main.app):
        assert llamadas == []
    assert llamadas == [True]


def test_log_emite_campos_del_gateway():
    import json
    import logging

    from app.core.logging import JsonFormatter

    registro = logging.LogRecord("aima.gateway_ia", logging.INFO, __file__, 1, "ia", None, None)
    extra = {
        "evento": "ia.generar",
        "modelo": "modelo-test",
        "tokens_in": 10,
        "tokens_out": 5,
        "resultado": "ok",
        "circuito": "cerrado",
        "texto_original": "no debe salir",
    }
    for k, v in extra.items():
        setattr(registro, k, v)
    datos = json.loads(JsonFormatter().format(registro))
    assert {k: datos[k] for k in list(extra)[:-1]} == {
        k: v for k, v in extra.items() if k != "texto_original"
    }
    assert "texto_original" not in datos


def test_log_no_emite_operacion():
    # `operacion` salió de la lista blanca: el gateway la informa en `evento`.
    import json
    import logging

    from app.core.logging import CAMPOS_PERMITIDOS, JsonFormatter

    assert "operacion" not in CAMPOS_PERMITIDOS
    registro = logging.LogRecord("aima.gateway_ia", logging.INFO, __file__, 1, "ia", None, None)
    registro.operacion = "generar"
    assert "operacion" not in json.loads(JsonFormatter().format(registro))


def test_salud_circuito_abierto_con_ia_ok_es_degradado_200(client, monkeypatch):
    _mock_salud(monkeypatch, db_ok=True, ia_ok=True)
    monkeypatch.setattr(gateway_ia, "estado_circuito", lambda: "abierto")
    r = client.get("/api/v1/salud")
    assert r.status_code == 200
    assert r.json() == {"estado": "degradado", "db": "ok", "ia": "ok", "circuito": "abierto"}


@pytest.mark.parametrize("circuito", ["semiabierto", "cerrado"])
def test_salud_circuito_no_abierto_con_todo_ok_es_ok(client, monkeypatch, circuito):
    _mock_salud(monkeypatch, db_ok=True, ia_ok=True)
    monkeypatch.setattr(gateway_ia, "estado_circuito", lambda: circuito)
    assert client.get("/api/v1/salud").json()["estado"] == "ok"


def test_lifespan_falla_al_cerrar_gateway_no_rompe_el_apagado(monkeypatch, caplog):
    import logging

    from fastapi.testclient import TestClient

    import app.main as modulo_main

    async def cerrar_que_falla():
        raise RuntimeError("detalle interno 30111222")

    monkeypatch.setattr(modulo_main, "cerrar_gateway", cerrar_que_falla)
    caplog.set_level(logging.WARNING, logger="aima")
    with TestClient(modulo_main.app):
        pass
    assert "RuntimeError" in caplog.text
    assert "detalle interno" not in caplog.text and "30111222" not in caplog.text
