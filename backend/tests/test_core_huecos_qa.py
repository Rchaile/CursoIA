"""Huecos de T-03 cubiertos por qa-pruebas: 405, request_id largo, datos en query/body/cabeceras,
DATABASE_URL no postgres y arranque bloqueado con configuración insegura."""

import json
import logging

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.config import ConfigError, cargar_settings, get_settings
from app.core.logging import JsonFormatter
from app.main import app

DNI = "30111222"
EMAIL = "afiliada.sintetica@example.org"
CLAVE = "ClaveSintetica#9871"

router = APIRouter()


class Login(BaseModel):
    email: str
    clave: str
    edad: int


@router.post("/_qa/login")
def login(entrada: Login) -> dict:
    return {"ok": True}


app.include_router(router, prefix="/api/v1")


def _todo_el_log(caplog) -> str:
    fmt = JsonFormatter()
    return caplog.text + "\n".join(fmt.format(r) for r in caplog.records)


def test_405_formato_unico_en_espanol(client):
    r = client.delete("/api/v1/salud")
    assert r.status_code == 405
    assert r.json() == {
        "error": {
            "codigo": "METODO_NO_PERMITIDO",
            "mensaje": "Método no permitido para este recurso.",
            "campo": None,
        }
    }


@pytest.mark.parametrize("rid", ["a" * 200, "abc def", "abc\r\nX-Inyectada: 1", "../../etc", "ñandú"])
def test_request_id_invalido_se_reemplaza_por_uuid(client, rid):
    import uuid

    try:
        r = client.get("/api/v1/no-existe", headers={"X-Request-ID": rid})
    except Exception:  # httpx puede rechazar cabeceras con CR/LF antes de enviarlas
        pytest.skip("el cliente no permite enviar la cabecera")
    devuelto = r.headers["X-Request-ID"]
    assert devuelto != rid
    assert str(uuid.UUID(devuelto)) == devuelto and uuid.UUID(devuelto).version == 4


def test_request_id_de_64_validos_se_respeta_y_65_no(client):
    assert (
        client.get("/api/v1/no-existe", headers={"X-Request-ID": "a" * 64}).headers["X-Request-ID"]
        == "a" * 64
    )
    assert (
        client.get("/api/v1/no-existe", headers={"X-Request-ID": "a" * 65}).headers["X-Request-ID"]
        != "a" * 65
    )


@pytest.mark.parametrize("edad", [30, "no-numero"])
def test_ni_body_ni_query_ni_cabeceras_llegan_al_log(client, caplog, edad):
    caplog.set_level(logging.DEBUG)
    r = client.post(
        f"/api/v1/_qa/login?dni={DNI}&email={EMAIL}",
        json={"email": EMAIL, "clave": CLAVE, "edad": edad},
        headers={"Authorization": f"Bearer {CLAVE}", "Cookie": f"sesion={CLAVE}", "X-Dni": DNI},
    )
    assert r.status_code in (200, 422)
    log = _todo_el_log(caplog)
    for dato in (DNI, EMAIL, CLAVE):
        assert dato not in log
        assert dato not in r.text


def test_422_no_repite_input_ni_mensajes_en_ingles(client):
    r = client.post("/api/v1/_qa/login", json={"email": EMAIL, "clave": CLAVE, "edad": "x"})
    assert r.status_code == 422
    assert set(r.json()) == {"error"}
    assert set(r.json()["error"]) == {"codigo", "mensaje", "campo"}
    for prohibido in (EMAIL, CLAVE, "Input should", "loc", "detail", "type"):
        assert prohibido not in r.text


def test_422_body_no_json(client):
    r = client.post("/api/v1/_qa/login", content=f"dni={DNI}", headers={"Content-Type": "application/json"})
    assert r.status_code == 422
    assert r.json()["error"]["codigo"] == "DATOS_INVALIDOS"
    assert DNI not in r.text


@pytest.mark.parametrize(
    "url",
    ["mysql://u:secreto_qa@db/aima", "sqlite:///aima.db", "http://db:5432/aima", ""],
)
def test_database_url_no_postgres_se_rechaza_sin_valor(url):
    with pytest.raises(ConfigError) as exc:
        cargar_settings(_env_file=None, database_url=url, secret_key="k" * 32)
    msg = str(exc.value)
    assert "DATABASE_URL" in msg
    if url:
        assert url not in msg
    assert "secreto_qa" not in msg


def test_secret_key_vacia_rechazada():
    with pytest.raises(ConfigError) as exc:
        cargar_settings(_env_file=None, database_url="postgresql://u:p@db/a", secret_key="")
    assert "SECRET_KEY" in str(exc.value)


@pytest.mark.parametrize(
    ("var", "valor"),
    [
        ("SECRET_KEY", "CAMBIAR"),
        ("SECRET_KEY", "corta-qa-123"),
        ("SECRET_KEY", None),
        ("DATABASE_URL", None),
        ("DATABASE_URL", "mysql://u:secreto_qa@db/aima"),
    ],
)
def test_app_no_arranca_con_config_invalida(monkeypatch, caplog, var, valor):
    if valor is None:
        monkeypatch.delenv(var, raising=False)
    else:
        monkeypatch.setenv(var, valor)
    monkeypatch.chdir(__import__("tempfile").gettempdir())  # sin .env local
    get_settings.cache_clear()
    caplog.set_level(logging.INFO)
    with pytest.raises(ConfigError):
        with TestClient(app):
            pass
    log = _todo_el_log(caplog)
    assert var in log
    assert "no puede arrancar" in log
    assert "secreto_qa" not in log
    if valor and valor != "CAMBIAR":
        assert valor not in log
    # el log crítico es JSON válido
    fmt = JsonFormatter()
    criticos = [json.loads(fmt.format(r)) for r in caplog.records if r.levelno >= logging.CRITICAL]
    assert criticos and all(c["nivel"] == "CRITICAL" for c in criticos)
