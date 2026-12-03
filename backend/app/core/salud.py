"""`GET /api/v1/salud` (público): estado de DB, Ollama y circuito, sin datos sensibles.

Decisiones (docs/05-api.md solo dice "DB, Ollama, circuito (sin datos sensibles)"):
- Cada chequeo tiene un tope de `TIMEOUT_CHEQUEO_S` (2 s) y corren en paralelo: /salud nunca cuelga.
- IA caída → **200** con `estado: "degradado"`: la mesa sigue operando sin IA (principio 6, EX-03).
- Circuito del gateway `abierto` → **200** con `estado: "degradado"` aunque Ollama responda a
  `/api/tags` (`ia: "ok"`): mientras el circuito esté abierto las sugerencias no se generan y las
  consultas quedan en `PENDIENTE_SUGERENCIA`. `semiabierto` y `desconocido` no degradan por sí solos
  (el primero ya está probando recuperarse; el segundo no aporta evidencia de falla).
- DB caída → **503** con `estado: "degradado"` y `db: "error"`: sin base no se pueden registrar
  consultas, así que la instancia no está apta para recibir tráfico (healthchecks/proxy la sacan).
- `ia: "ok"` exige que Ollama responda y que estén descargados los modelos configurados.
- `circuito`: estado del circuit breaker del gateway (`cerrado`/`abierto`/`semiabierto`); si no se
  puede leer (p. ej. el gateway no se pudo construir) se informa `"desconocido"`.
- No se exponen versiones, URLs, nombres de modelos ni mensajes de error.

El chequeo de IA usa `gateway_ia.ping()` (único punto de acceso a Ollama, docs/03): `GET /api/tags`
con su propio tope de 2 s, sin pasar por el circuit breaker ni contar como falla. Igual se envuelve
en `TIMEOUT_CHEQUEO_S` para que /salud nunca cuelgue.
"""

import asyncio
import logging
from typing import Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import gateway_ia
from app.core import db

TIMEOUT_CHEQUEO_S = 2.0

log = logging.getLogger("aima.salud")
router = APIRouter(tags=["salud"])


class EstadoSalud(BaseModel):
    estado: Literal["ok", "degradado"]
    db: Literal["ok", "error"]
    ia: Literal["ok", "error"]
    circuito: Literal["cerrado", "abierto", "semiabierto", "desconocido"]


async def verificar_ia() -> bool:
    """Ollama responde y tiene descargados los modelos configurados. Nunca lanza."""
    try:
        return await gateway_ia.ping()
    except Exception:  # noqa: BLE001 — cualquier falla es "error", sin detalles
        return False


async def verificar_db() -> bool:
    return await asyncio.to_thread(db.ping_db)


def estado_circuito() -> str:
    try:
        return gateway_ia.estado_circuito()
    except Exception:  # noqa: BLE001 — sin detalles internos
        log.warning("estado del circuito no disponible", extra={"componente": "ia"})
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
    circuito = estado_circuito()
    cuerpo = EstadoSalud(
        estado="ok" if db_ok and ia_ok and circuito != "abierto" else "degradado",
        db="ok" if db_ok else "error",
        ia="ok" if ia_ok else "error",
        circuito=circuito,  # type: ignore[arg-type]
    )
    return JSONResponse(status_code=200 if db_ok else 503, content=cuerpo.model_dump())
