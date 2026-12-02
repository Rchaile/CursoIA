"""Gateway de IA: único punto de acceso a Ollama (ver docs/06-rag-ia.md).

Día 0: solo verificación de disponibilidad de modelos.
Día 1: se agregan embeddings() y generar() con timeout y circuit breaker.
"""

import httpx

from app.core.config import get_settings


async def modelos_disponibles() -> set[str]:
    s = get_settings()
    async with httpx.AsyncClient(base_url=s.ollama_url, timeout=5) as client:
        r = await client.get("/api/tags")
        r.raise_for_status()
        return {m["name"] for m in r.json().get("models", [])}


def _normalizar(nombre: str) -> str:
    # Ollama informa "bge-m3:latest" aunque se haya pedido "bge-m3"
    return nombre if ":" in nombre else f"{nombre}:latest"


async def estado_ia() -> dict:
    s = get_settings()
    try:
        disponibles = await modelos_disponibles()
    except httpx.HTTPError:
        return {"ok": False, "detalle": "Ollama no responde"}
    requeridos = {s.ia_modelo_llm, s.ia_modelo_emb}
    faltantes = sorted(m for m in requeridos if _normalizar(m) not in disponibles)
    return {"ok": not faltantes, "modelos_faltantes": faltantes}
