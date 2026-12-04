"""Endpoints de consultas (HU-02, docs/05). Montado en `app/main.py` bajo `/api/v1`.

- `POST /consultas` — Operador. 201 con el detalle de la consulta registrada.
- `GET /consultas?estado=&canal=&desde=&hasta=&pagina=&tamano=` — Operador o Supervisor (mesa compartida:
  ambos ven todas).
- `GET /consultas/{id}` — Operador o Supervisor. Inexistente → 404.

PERMISOS: `require_perfil` (T-08) en cada endpoint: sin sesión → 401; otro perfil → 403 `SIN_PERMISO` +
`ACCESO_DENEGADO`; escritura sin `X-Requested-With` → 403 `CSRF_INVALIDO`. Las dependencias se resuelven
antes de que se informen los errores de validación de query/path, así quien no tiene permiso no ve un 422.
El servicio repite el control de perfil (defensa en profundidad). Este router no loguea cuerpos de pedido.
"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.consultas import service
from app.modules.consultas.models import EstadoConsulta
from app.modules.consultas.schemas import (
    PAGINA_MAX,
    TAMANO_PAGINA_DEFECTO,
    TAMANO_PAGINA_MAX,
    ConsultaCrear,
    ConsultaDetalle,
    PaginaConsultas,
)
from app.modules.seguridad.deps import ip_cliente, require_perfil
from app.modules.seguridad.schemas import UsuarioAutenticado

# Nombres estables: los tests los reemplazan con `dependency_overrides`.
requerir_operador = require_perfil("OPERADOR")
requerir_operador_o_supervisor = require_perfil("OPERADOR", "SUPERVISOR")

SesionDb = Annotated[Session, Depends(get_db)]
Operador = Annotated[UsuarioAutenticado, Depends(requerir_operador)]
Lector = Annotated[UsuarioAutenticado, Depends(requerir_operador_o_supervisor)]

router = APIRouter(prefix="/consultas", tags=["consultas"])


def _contexto(request: Request) -> service.ContextoPedido:
    return service.ContextoPedido(metodo=request.method, ruta=request.url.path, ip=ip_cliente(request))


@router.post("", response_model=ConsultaDetalle, status_code=201)
def registrar_consulta(datos: ConsultaCrear, usuario: Operador, session: SesionDb) -> ConsultaDetalle:
    return service.registrar_consulta(session, datos, usuario.id)


@router.get("", response_model=PaginaConsultas)
def listar_consultas(
    usuario: Lector,
    session: SesionDb,
    estado: Annotated[EstadoConsulta | None, Query()] = None,
    canal: Annotated[int | None, Query(ge=1, le=32767)] = None,
    desde: Annotated[date | None, Query(description="Fecha de registro desde (AAAA-MM-DD)")] = None,
    hasta: Annotated[date | None, Query(description="Fecha de registro hasta, inclusive")] = None,
    pagina: Annotated[int, Query(ge=1, le=PAGINA_MAX)] = 1,
    tamano: Annotated[int, Query(ge=1, le=TAMANO_PAGINA_MAX)] = TAMANO_PAGINA_DEFECTO,
) -> PaginaConsultas:
    filtros = service.FiltrosBandeja(estado=estado, canal_id=canal, desde=desde, hasta=hasta)
    return service.listar_bandeja(session, usuario, filtros, pagina, tamano)


@router.get("/{consulta_id}", response_model=ConsultaDetalle)
def detalle_consulta(
    consulta_id: uuid.UUID, request: Request, usuario: Lector, session: SesionDb
) -> ConsultaDetalle:
    return service.obtener_detalle(session, consulta_id, usuario, _contexto(request))
