"""Endpoints de conocimiento (T-23; HU-06, RF-13/14, CU-04; docs/05). Montado en `app/main.py`.

- `GET /bandejas/aprobacion?estado=&pagina=&tamano=` — bandeja paginada (default `PENDIENTE_APROBACION`).
- `GET /conocimiento/{id}` — detalle de un caso.
- `POST /conocimiento/{id}/aprobar` — autor ≠ aprobador; encola la indexación.
- `POST /conocimiento/{id}/rechazar` — `{motivo}` obligatorio.

PERMISOS: `require_perfil("SUPERVISOR", "REFERENTE")` en cada endpoint (401 sin sesión; 403 `SIN_PERMISO`
+ `ACCESO_DENEGADO` con otro perfil; 403 `CSRF_INVALIDO` en escrituras sin `X-Requested-With`). El
servicio repite el control y valida la segregación de funciones (403 `SEGREGACION_FUNCIONES`). Este
router no loguea cuerpos de pedido.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.conocimiento import service
from app.modules.conocimiento.models import EstadoConocimiento
from app.modules.conocimiento.schemas import (
    PAGINA_MAX,
    TAMANO_PAGINA_DEFECTO,
    TAMANO_PAGINA_MAX,
    CasoConocimiento,
    PaginaConocimiento,
    RechazoCaso,
)
from app.modules.seguridad.deps import ip_cliente, require_perfil
from app.modules.seguridad.schemas import UsuarioAutenticado

# Nombre estable: los tests lo reemplazan con `dependency_overrides`.
requerir_revisor = require_perfil("SUPERVISOR", "REFERENTE")

SesionDb = Annotated[Session, Depends(get_db)]
Revisor = Annotated[UsuarioAutenticado, Depends(requerir_revisor)]

router = APIRouter(tags=["conocimiento"])


def _contexto(request: Request) -> service.ContextoPedido:
    return service.ContextoPedido(metodo=request.method, ruta=request.url.path, ip=ip_cliente(request))


@router.get("/bandejas/aprobacion", response_model=PaginaConocimiento)
def bandeja_aprobacion(
    request: Request,
    usuario: Revisor,
    session: SesionDb,
    estado: Annotated[EstadoConocimiento, Query()] = EstadoConocimiento.PENDIENTE_APROBACION,
    pagina: Annotated[int, Query(ge=1, le=PAGINA_MAX)] = 1,
    tamano: Annotated[int, Query(ge=1, le=TAMANO_PAGINA_MAX)] = TAMANO_PAGINA_DEFECTO,
) -> PaginaConocimiento:
    return service.listar(session, usuario, _contexto(request), estado=estado, pagina=pagina, tamano=tamano)


@router.get("/conocimiento/{caso_id}", response_model=CasoConocimiento)
def detalle_caso(
    caso_id: uuid.UUID, request: Request, usuario: Revisor, session: SesionDb
) -> CasoConocimiento:
    return service.obtener(session, caso_id, usuario, _contexto(request))


@router.post("/conocimiento/{caso_id}/aprobar", response_model=CasoConocimiento)
def aprobar_caso(
    caso_id: uuid.UUID, request: Request, usuario: Revisor, session: SesionDb
) -> CasoConocimiento:
    return service.aprobar(session, caso_id, usuario, _contexto(request))


@router.post("/conocimiento/{caso_id}/rechazar", response_model=CasoConocimiento)
def rechazar_caso(
    caso_id: uuid.UUID, datos: RechazoCaso, request: Request, usuario: Revisor, session: SesionDb
) -> CasoConocimiento:
    return service.rechazar(session, caso_id, usuario, _contexto(request), datos.motivo)
