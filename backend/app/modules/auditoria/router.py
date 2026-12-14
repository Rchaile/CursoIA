"""`GET /api/v1/auditoria` (perfil Auditor, HU-14, docs/05-api.md).

Protegido con `require_perfil("AUDITOR")` (T-08): sin sesión → 401; otro perfil → 403 + auditoría
`ACCESO_DENEGADO`. La dependencia es del router, así corre antes que la validación de la query
(nunca filtra un 422 a quien no tiene permiso). Montado en `app/main.py`.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.auditoria import service
from app.modules.auditoria.acciones import Accion
from app.modules.seguridad.deps import require_perfil
from app.modules.auditoria.schemas import (
    TAMANO_PAGINA_DEFECTO,
    TAMANO_PAGINA_MAX,
    FechaFiltro,
    FiltrosAuditoria,
    PaginaAuditoria,
    Paginacion,
    UsuarioAuditoria,
)


# Nombre estable: los tests lo reemplazan con `dependency_overrides`.
requerir_auditor = require_perfil("AUDITOR")


router = APIRouter(prefix="/auditoria", tags=["auditoria"], dependencies=[Depends(requerir_auditor)])


@router.get("/usuarios", response_model=list[UsuarioAuditoria])
def listar_usuarios(session: Annotated[Session, Depends(get_db)]) -> list[UsuarioAuditoria]:
    return service.listar_usuarios(session)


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
