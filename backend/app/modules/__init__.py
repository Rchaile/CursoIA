"""Módulos de dominio del monolito modular (docs/03-arquitectura.md).

Cada módulo es dueño de sus tablas (`<modulo>/models.py`). Entre módulos se permiten FKs a nivel de
esquema, pero no `relationship()` que crucen módulos: un módulo llama al `service` del otro.

Este paquete también define el mixin de columnas de trazabilidad que docs/04 exige en todas las
tablas (`creado_en`, `creado_por`, `modificado_en`, `modificado_por`) y `importar_modelos()`, que
registra todos los modelos en `Base.metadata` (lo usan Alembic y los tests de esquema).
"""

import importlib
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

# Módulos que declaran tablas (anonimizacion y reportes no tienen tablas propias; trabajos vive
# en app.workers, dueño de la cola según docs/03).
MODULOS_CON_MODELOS: tuple[str, ...] = (
    "app.modules.administracion.models",
    "app.modules.seguridad.models",
    "app.modules.documentacion.models",
    "app.modules.consultas.models",
    "app.modules.asistente.models",
    "app.modules.conocimiento.models",
    "app.modules.auditoria.models",
    "app.workers.models",
)


def importar_modelos() -> None:
    """Importa todos los `models.py` para que sus tablas queden en `Base.metadata`."""
    for nombre in MODULOS_CON_MODELOS:
        importlib.import_module(nombre)


class ColumnasTrazabilidad:
    """Columnas comunes de docs/04 ("todas las tablas tienen creado_en, creado_por, ...").

    `creado_por` / `modificado_por` son UUID de usuario sin FK: también las escriben procesos de
    sistema (worker, seed) y así `usuarios` no depende de sí misma para crearse.
    """

    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    creado_por: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    modificado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now())
    modificado_por: Mapped[uuid.UUID | None] = mapped_column(Uuid)


def pk_uuid() -> Mapped[uuid.UUID]:
    """PK UUIDv4: `gen_random_uuid()` en la base y `uuid4()` en Python (el ORM conoce el id antes del flush)."""
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
