"""`GET /api/v1/salud` (público): estado de DB, Ollama y circuito, sin datos sensibles.

Decisiones (docs/05-api.md solo dice "DB, Ollama, circuito (sin datos sensibles)"):
- Cada chequeo tiene un tope de `TIMEOUT_CHEQUEO_S` (2 s) y corren en paralelo: /salud nunca cuelga.
- IA caída → **200** con `estado: "degradado"`: la mesa sigue operando sin IA (principio 6, EX-03).
- DB caída → **503** con `estado: "degradado"` y `db: "error"`: sin base no se pueden registrar
  consultas, así que la instancia no está apta para recibir tráfico (healthchecks/proxy la sacan).
- `ia: "ok"` exige que Ollama responda y que estén descargados los modelos configurados.
- `circuito`: hasta que el gateway exponga su estado (T-11) se informa `"desconocido"`.
- No se exponen versiones, URLs, nombres de modelos ni mensajes de error.

El ping a Ollama es propio y liviano (`GET /api/tags`); no usa `app.gateway_ia` para no acoplar
/salud al timeout de generación ni al circuit breaker.
"""

import asyncio
import logging
from typing import Literal

import httpx
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core import db
from app.core.config import get_settings

TIMEOUT_CHEQUEO_S = 2.0

log = logging.getLogger("aima.salud")
router = APIRouter(tags=["salud"])


class EstadoSalud(BaseModel):
    estado: Literal["ok", "degradado"]
    db: Literal["ok", "error"]
    ia: Literal["ok", "error"]
    circuito: Literal["cerrado", "abierto", "semiabierto", "desconocido"]


def _normalizar_modelo(nombre: str) -> str:
    # Ollama informa "bge-m3:latest" aunque se haya pedido "bge-m3".
    return nombre if ":" in nombre else f"{nombre}:latest"


def _cliente_ia() -> httpx.AsyncClient:
    """Fábrica separada para poder inyectar un transporte simulado en los tests."""
    return httpx.AsyncClient(base_url=get_settings().ollama_url, timeout=TIMEOUT_CHEQUEO_S)


async def verificar_ia() -> bool:
    s = get_settings()
    try:
        async with _cliente_ia() as cliente:
            r = await cliente.get("/api/tags")
            r.raise_for_status()
            disponibles = {m.get("name", "") for m in r.json().get("models", [])}
    except Exception:  # noqa: BLE001 — cualquier falla es "error", sin detalles
        return False
    requeridos = {_normalizar_modelo(s.ia_modelo_llm), _normalizar_modelo(s.ia_modelo_emb)}
    return requeridos <= {_normalizar_modelo(d) for d in disponibles}


async def verificar_db() -> bool:
    return await asyncio.to_thread(db.ping_db)


def estado_circuito() -> str:
    # TODO(T-11): leer el estado real del circuit breaker desde la interfaz pública de app.gateway_ia.
    return "desconocido"


async def _con_tope(coro: object, componente: str) -> bool:
    try:
        return await asyncio.wait_for(coro, timeout=TIMEOUT_CHEQUEO_S)  # type: ignore[arg-type]
    except Exception:  # noqa: BLE001 — incluye TimeoutError
        log.warning("chequeo de salud sin respuesta", extra={"componente": componente})
        return False


@router.get(
    "/salud",
    response_model=EstadoSalud,
    responses={503: {"model": EstadoSalud, "description": "Base de datos no disponible"}},
)
async def salud() -> JSONResponse:
    db_ok, ia_ok = await asyncio.gather(_con_tope(verificar_db(), "db"), _con_tope(verificar_ia(), "ia"))
    cuerpo = EstadoSalud(
        estado="ok" if db_ok and ia_ok else "degradado",
        db="ok" if db_ok else "error",
        ia="ok" if ia_ok else "error",
        circuito=estado_circuito(),  # type: ignore[arg-type]
    )
    return JSONResponse(status_code=200 if db_ok else 503, content=cuerpo.model_dump())
