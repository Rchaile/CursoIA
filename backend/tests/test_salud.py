import httpx
import pytest

from app.core import salud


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
    assert r.json() == {"estado": "ok", "db": "ok", "ia": "ok", "circuito": "desconocido"}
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
    assert r.json() == {"estado": "degradado", "db": "error", "ia": "ok", "circuito": "desconocido"}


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


def _transporte(handler):
    def fabrica():
        return httpx.AsyncClient(base_url="http://ollama-test:11434", transport=httpx.MockTransport(handler))

    return fabrica


@pytest.mark.parametrize(
    ("modelos", "esperado"),
    [
        (["qwen2.5:3b-instruct", "bge-m3:latest"], True),
        (["qwen2.5:3b-instruct"], False),
        ([], False),
    ],
)
async def test_verificar_ia_segun_modelos(monkeypatch, modelos, esperado):
    def handler(request):
        assert request.url.path == "/api/tags"
        return httpx.Response(200, json={"models": [{"name": m} for m in modelos]})

    monkeypatch.setattr(salud, "_cliente_ia", _transporte(handler))
    assert await salud.verificar_ia() is esperado


async def test_verificar_ia_ollama_caido(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("sin conexión", request=request)

    monkeypatch.setattr(salud, "_cliente_ia", _transporte(handler))
    assert await salud.verificar_ia() is False


async def test_verificar_ia_error_http(monkeypatch):
    monkeypatch.setattr(salud, "_cliente_ia", _transporte(lambda r: httpx.Response(500)))
    assert await salud.verificar_ia() is False
