"""Esquemas de `administracion`."""

from pydantic import BaseModel


class ItemCatalogo(BaseModel):
    id: int
    codigo: str
    nombre: str
    # Solo en `seccion`: módulo al que pertenece (para agrupar en el front). Ausente en los demás tipos.
    modulo_id: int | None = None
