from fastapi import FastAPI
from sqlalchemy import create_engine, text

from app.core.config import get_settings
from app.gateway_ia.client import estado_ia

app = FastAPI(
    title="AIMA — Asistente Inteligente Mesa de Ayuda",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

_engine = create_engine(get_settings().database_url, pool_pre_ping=True)


def _estado_db() -> dict:
    try:
        with _engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"ok": True}
    except Exception:  # noqa: BLE001 — no exponer detalles internos
        return {"ok": False, "detalle": "Base de datos no disponible"}


@app.get("/api/v1/salud", tags=["salud"])
async def salud() -> dict:
    db = _estado_db()
    ia = await estado_ia()
    # La app sigue "ok" aunque la IA falle: el registro de consultas no depende de ella (RNF-07).
    return {"ok": db["ok"], "db": db, "ia": ia}
