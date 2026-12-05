"""Catálogos de solo lectura (docs/05). Montado en `app/main.py` bajo `/api/v1`.

- `GET /catalogos/{tipo}` — cualquier perfil autenticado (`require_sesion`). Sin auditoría (lectura).
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.administracion import service
from app.modules.administracion.schemas import ItemCatalogo
from app.modules.seguridad.deps import require_sesion
from app.modules.seguridad.schemas import UsuarioAutenticado

router = APIRouter(tags=["catalogos"])


@router.get("/catalogos/{tipo}", response_model=list[ItemCatalogo], response_model_exclude_none=True)
def obtener_catalogo(
    tipo: str,
    _usuario: Annotated[UsuarioAutenticado, Depends(require_sesion)],
    session: Annotated[Session, Depends(get_db)],
) -> list[ItemCatalogo]:
    return service.listar_catalogo(session, tipo)
