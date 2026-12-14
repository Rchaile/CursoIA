"""Tablero (docs/05 "Indicadores"), perfil SUPERVISOR. Montado en `app/main.py` bajo `/api/v1`.

- `GET /indicadores?desde=&hasta=` — sobre las consultas registradas en el período.
- `GET /indicadores/faltantes?desde=&hasta=` — sin documentación o con confianza baja (RF-20).
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.reportes import service
from app.modules.reportes.schemas import Faltantes, Indicadores
from app.modules.seguridad.deps import require_perfil

router = APIRouter(
    prefix="/indicadores", tags=["reportes"], dependencies=[Depends(require_perfil("SUPERVISOR"))]
)

SesionDb = Annotated[Session, Depends(get_db)]
Desde = Annotated[date | None, Query(description="AAAA-MM-DD, hora de Argentina")]
Hasta = Annotated[date | None, Query(description="AAAA-MM-DD, inclusive")]


@router.get("", response_model=Indicadores)
def obtener_indicadores(session: SesionDb, desde: Desde = None, hasta: Hasta = None) -> Indicadores:
    return service.indicadores(session, desde, hasta)


@router.get("/faltantes", response_model=Faltantes)
def obtener_faltantes(session: SesionDb, desde: Desde = None, hasta: Hasta = None) -> Faltantes:
    return service.faltantes(session, desde, hasta)
