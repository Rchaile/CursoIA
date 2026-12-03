"""Entorno de Alembic de AIMA.

URL de conexión (en orden de prioridad), nunca versionada en alembic.ini:
1. `config.attributes["connection"]`: conexión ya abierta (tests de esquema).
2. `DATABASE_URL` vía `app.core.config.get_settings()` (la misma que usa la app).

`hide_parameters=True`: los errores no incluyen valores enlazados.
"""

from logging.config import fileConfig

from sqlalchemy import Connection, create_engine, pool

from alembic import context
from app.core.config import get_settings
from app.core.db import Base
from app.modules import importar_modelos

config = context.config
if config.config_file_name is not None and config.attributes.get("configurar_logging", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

importar_modelos()
target_metadata = Base.metadata


def _opciones() -> dict:
    return {
        "target_metadata": target_metadata,
        "compare_type": True,
        "compare_server_default": False,
    }


def run_migrations_offline() -> None:
    """`alembic upgrade head --sql`: genera el SQL sin conectarse."""
    context.configure(
        url=get_settings().database_url.get_secret_value(),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        **_opciones(),
    )
    with context.begin_transaction():
        context.run_migrations()


def _correr(connection: Connection) -> None:
    context.configure(connection=connection, **_opciones())
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    conexion: Connection | None = config.attributes.get("connection")
    if conexion is not None:
        _correr(conexion)
        return
    engine = create_engine(
        get_settings().database_url.get_secret_value(), poolclass=pool.NullPool, hide_parameters=True
    )
    with engine.connect() as connection:
        _correr(connection)
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
