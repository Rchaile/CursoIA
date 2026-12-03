"""`GET /api/v1/auditoria` (perfil Auditor, HU-14, docs/05-api.md).

ESTADO HASTA T-08 (decisión de seguridad): el chequeo de perfil depende de `require_perfil`, que
todavía no existe. Se aplican **dos** barreras para que el endpoint nunca quede expuesto sin control:
1. El router **no se monta** en `app/main.py`: hoy la ruta no existe (404).
2. Si alguien lo monta antes de tiempo, la dependencia placeholder `requerir_auditor` responde
   **403 siempre** (falla cerrada).
En T-08: reemplazar `requerir_auditor` por `require_perfil("AUDITOR")` e incluir el router en main.py.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.auditoria import service
from app.modules.auditoria.acciones import Accion
from app.modules.auditoria.schemas import (
    TAMANO_PAGINA_DEFECTO,
    TAMANO_PAGINA_MAX,
    FechaFiltro,
    FiltrosAuditoria,
    PaginaAuditoria,
    Paginacion,
)


def requerir_auditor() -> None:
    """Placeholder de `require_perfil("AUDITOR")` (T-08): deniega siempre."""
    raise HTTPException(status_code=403)


router = APIRouter(prefix="/auditoria", tags=["auditoria"], dependencies=[Depends(requerir_auditor)])


@router.get("", response_model=PaginaAuditoria)
def listar_auditoria(
    session: Annotated[Session, Depends(get_db)],
    usuario: Annotated[uuid.UUID | None, Query()] = None,
    accion: Annotated[Accion | None, Query()] = None,
    desde: Annotated[FechaFiltro | None, Query(description="AAAA-MM-DD (desde 00:00) o datetime")] = None,
    hasta: Annotated[FechaFiltro | None, Query(description="AAAA-MM-DD (todo el día) o datetime")] = None,
    pagina: Annotated[int, Query(ge=1)] = 1,
    tamano: Annotated[int, Query(ge=1, le=TAMANO_PAGINA_MAX)] = TAMANO_PAGINA_DEFECTO,
) -> PaginaAuditoria:
    filtros = FiltrosAuditoria(usuario=usuario, accion=accion, desde=desde, hasta=hasta)
    return service.listar(session, filtros, Paginacion(pagina=pagina, tamano=tamano))
