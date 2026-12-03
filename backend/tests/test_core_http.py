"""Logging JSON, request_id y formato de error global."""

import json
import logging

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.errors import AppError
from app.core.logging import JsonFormatter
from app.main import app

DNI_SINTETICO = "30111222"

router = APIRouter()


class Entrada(BaseModel):
    texto: str
    edad: int


@router.post("/_test/eco")
def eco(entrada: Entrada) -> dict:
    return {"ok": True}


@router.get("/_test/explota")
def explota() -> dict:
    raise RuntimeError(f"fallo con dato {DNI_SINTETICO}")


@router.get("/_test/negocio")
def negocio() -> dict:
    raise AppError(
        "FECHA_PROBLEMA_FUTURA", "La fecha del problema no puede ser posterior a hoy.", 422, "fecha_problema"
    )


app.include_router(router, prefix="/api/v1")


def _lineas_json(caplog) -> list[dict]:
    fmt = JsonFormatter()
    return [json.loads(fmt.format(r)) for r in caplog.records]


def test_log_de_acceso_json_sin_cuerpo_ni_query(client, caplog):
    caplog.set_level(logging.INFO)
    r = client.post(
        f"/api/v1/_test/eco?dni={DNI_SINTETICO}",
        json={"texto": f"Afiliado DNI {DNI_SINTETICO} sin cobertura", "edad": 70},
        headers={"X-Request-ID": "abc-123"},
    )
    assert r.status_code == 200
    assert r.headers["X-Request-ID"] == "abc-123"
    acceso = [line for line in _lineas_json(caplog) if line["logger"] == "aima.http"]
    assert len(acceso) == 1
    linea = acceso[0]
    for campo in (
        "timestamp",
        "nivel",
        "logger",
        "mensaje",
        "request_id",
        "ruta",
        "metodo",
        "status",
        "duracion_ms",
    ):
        assert campo in linea
    assert linea["request_id"] == "abc-123"
    assert linea["ruta"] == "/api/v1/_test/eco"
    assert linea["metodo"] == "POST"
    assert linea["status"] == 200
    assert DNI_SINTETICO not in caplog.text
    assert all(DNI_SINTETICO not in json.dumps(line) for line in _lineas_json(caplog))


def test_request_id_entrante_invalido_se_reemplaza(client):
    r = client.get("/api/v1/salud", headers={"X-Request-ID": "malo\ninyectado"})
    assert r.headers["X-Request-ID"] != "malo\ninyectado"
    assert len(r.headers["X-Request-ID"]) == 36


def test_error_500_generico_con_request_id_y_sin_traza(client, caplog):
    caplog.set_level(logging.INFO)
    r = client.get("/api/v1/_test/explota")
    assert r.status_code == 500
    error = r.json()["error"]
    assert error["codigo"] == "ERROR_INTERNO"
    rid = r.headers["X-Request-ID"]
    assert rid in error["mensaje"]
    assert "RuntimeError" not in r.text and "Traceback" not in r.text and DNI_SINTETICO not in r.text
    # El log registra el tipo de excepción, pero no su mensaje (podría tener datos personales).
    lineas = _lineas_json(caplog)
    assert any(line.get("excepcion") == "RuntimeError" for line in lineas)
    assert all(DNI_SINTETICO not in json.dumps(line) for line in lineas)


def test_error_de_negocio_con_formato_unico(client):
    r = client.get("/api/v1/_test/negocio")
    assert r.status_code == 422
    assert r.json() == {
        "error": {
            "codigo": "FECHA_PROBLEMA_FUTURA",
            "mensaje": "La fecha del problema no puede ser posterior a hoy.",
            "campo": "fecha_problema",
        }
    }


def test_error_de_validacion_en_espanol_sin_eco_del_input(client):
    r = client.post("/api/v1/_test/eco", json={"texto": f"DNI {DNI_SINTETICO}", "edad": "no-numero"})
    assert r.status_code == 422
    error = r.json()["error"]
    assert error["codigo"] == "DATOS_INVALIDOS"
    assert error["campo"] == "edad"
    assert DNI_SINTETICO not in r.text


def test_404_en_espanol(client):
    r = client.get("/api/v1/no-existe")
    assert r.status_code == 404
    assert r.json() == {
        "error": {"codigo": "NO_ENCONTRADO", "mensaje": "El recurso solicitado no existe.", "campo": None}
    }
