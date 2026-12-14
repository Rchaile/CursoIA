"""Endpoint del asistente (docs/05 "Contrato central"). Montado en `app/main.py` bajo `/api/v1`.

- `POST /consultas/{id}/sugerencias` — Operador. Cuerpo opcional `{ "reintento": true }`. Siempre 200
  cuando la consulta admite sugerencia (EX-01/03/08/10 incluidas); 403, 404 y 409 según docs/05.

PERMISOS: `require_perfil("OPERADOR", "SUPERVISOR")` (el supervisor, solo en las suyas; sin sesión → 401; otro perfil → 403 + `ACCESO_DENEGADO`; sin
`X-Requested-With` → 403 `CSRF_INVALIDO`). El servicio repite el control (mesa compartida). Rate limit
10/min por usuario (`limitar_sugerencias`, T-25) → 429 con `Retry-After`. Este router no loguea cuerpos.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.asistente import service
from app.modules.asistente.schemas import PedidoSugerencia, SugerenciaRespuesta
from app.modules.consultas.service import ContextoPedido
from app.modules.seguridad.deps import ip_cliente, limitar_sugerencias, require_perfil
from app.modules.seguridad.schemas import UsuarioAutenticado

# La escritura se anota en `limitar_sugerencias`, junto con su límite propio (T-25).
requerir_operador = require_perfil("OPERADOR", "SUPERVISOR", anota_escritura=False)

SesionDb = Annotated[Session, Depends(get_db)]
Operador = Annotated[UsuarioAutenticado, Depends(requerir_operador)]
LimiteSugerencias = Annotated[None, Depends(limitar_sugerencias)]

router = APIRouter(prefix="/consultas", tags=["asistente"])


@router.post("/{consulta_id}/sugerencias", response_model=SugerenciaRespuesta)
async def solicitar_sugerencia(
    consulta_id: uuid.UUID,
    request: Request,
    usuario: Operador,
    _limite: LimiteSugerencias,  # después de Operador: un perfil sin permiso recibe 403, no 429
    session: SesionDb,
    pedido: Annotated[PedidoSugerencia | None, Body()] = None,
) -> SugerenciaRespuesta:
    contexto = ContextoPedido(metodo=request.method, ruta=request.url.path, ip=ip_cliente(request))
    return await service.solicitar_sugerencia(
        session, consulta_id, usuario, contexto, reintento=bool(pedido and pedido.reintento)
    )
