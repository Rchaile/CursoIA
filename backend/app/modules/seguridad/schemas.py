"""Esquemas de `/sesion` (docs/05). La forma de `SesionYo` es la de `frontend/src/api/tipos.ts`."""

import uuid
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ClaveMenu = Literal["consultas", "nueva_consulta", "aprobaciones", "documentos", "tablero", "auditoria"]


class Credenciales(BaseModel):
    """Cuerpo de `POST /sesion`. La contraseña nunca se guarda ni se loguea (docs/07)."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    usuario: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256, repr=False)


class UsuarioYo(BaseModel):
    id: uuid.UUID
    nombre: str
    login: str


class PerfilYo(BaseModel):
    codigo: str
    nombre: str


class SesionYo(BaseModel):
    usuario: UsuarioYo
    perfil: PerfilYo
    menu: list[ClaveMenu]
    # Contadores por entrada de menú: vacío hasta T-16.
    pendientes: dict[ClaveMenu, int] = Field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class UsuarioAutenticado:
    """Lo que devuelven `require_sesion` y `require_perfil`."""

    id: uuid.UUID
    id_login: str
    nombre: str
    perfil_codigo: str
    perfil_nombre: str

    @property
    def usuario_id(self) -> uuid.UUID:
        return self.id
