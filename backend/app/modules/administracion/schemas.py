"""Esquemas de `administracion`."""

from pydantic import BaseModel


class ItemCatalogo(BaseModel):
    id: int
    codigo: str
    nombre: str
