"""Schemas del módulo `auditoria` (consulta para el perfil Auditor, HU-14)."""

import re
import uuid
from datetime import date, datetime
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, TypeAdapter

from app.modules.auditoria.acciones import Accion

TAMANO_PAGINA_DEFECTO = 50
TAMANO_PAGINA_MAX = 100

_SOLO_FECHA = re.compile(r"\d{4}-\d{2}-\d{2}")
_DATETIME = TypeAdapter(datetime)


def _parsear_fecha_filtro(valor: Any) -> Any:
    """`AAAA-MM-DD` exacto → `date` (día completo); cualquier otro string → `datetime`.

    Se parsea a mano porque la unión `datetime | date` de Pydantic convertiría
    `2026-12-03T00:00:00` en `date` y cambiaría el significado del filtro.
    """
    if isinstance(valor, str):
        if _SOLO_FECHA.fullmatch(valor):
            return date.fromisoformat(valor)
        return _DATETIME.validate_python(valor)
    return valor


FechaFiltro = Annotated[datetime | date, BeforeValidator(_parsear_fecha_filtro)]


class FiltrosAuditoria(BaseModel):
    """Filtros de `GET /auditoria`. `desde` y `hasta` son inclusivos.

    - Datetime (`2026-12-03T10:00`, con o sin zona): instante exacto; sin zona se interpreta en hora
      de Argentina (UTC-03:00, sin horario de verano).
    - Fecha sola (`2026-12-03`): día calendario completo en hora de Argentina. `desde=2026-12-03`
      arranca a las 00:00; `hasta=2026-12-03` incluye **todo** ese día (`< 2026-12-04 00:00`).
    """

    usuario: uuid.UUID | None = None
    accion: Accion | None = None
    desde: FechaFiltro | None = None
    hasta: FechaFiltro | None = None


class Paginacion(BaseModel):
    pagina: int = Field(default=1, ge=1)
    tamano: int = Field(default=TAMANO_PAGINA_DEFECTO, ge=1, le=TAMANO_PAGINA_MAX)


class RegistroAuditoria(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    usuario_id: uuid.UUID | None
    usuario_nombre: str | None = None  # None: acción del sistema
    fecha_hora: datetime
    ip: str | None
    accion: str
    entidad: str | None
    entidad_id: str | None
    valor_anterior: Any | None
    valor_nuevo: Any | None


class UsuarioAuditoria(BaseModel):
    id: uuid.UUID
    nombre: str


class PaginaAuditoria(BaseModel):
    items: list[RegistroAuditoria]
    total: int
    pagina: int
    tamano: int
