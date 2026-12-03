"""Engine y sesión SQLAlchemy 2 (psycopg 3).

- El engine se crea perezosamente (primer uso), no al importar: así los tests y las herramientas
  que no necesitan base pueden importar la app.
- `hide_parameters=True`: los errores de SQLAlchemy no incluyen los valores enlazados (pueden ser
  datos de afiliados).
- Los módulos obtienen la sesión con `Depends(get_db)` y hacen commit en su `service` (la auditoría
  va en la misma transacción que la acción).
"""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

CONNECT_TIMEOUT_S = 3


class Base(DeclarativeBase):
    """Base declarativa común. Los modelos de cada módulo (T-06) heredan de acá."""


@lru_cache
def get_engine() -> Engine:
    return create_engine(
        get_settings().database_url.get_secret_value(),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        pool_timeout=5,
        hide_parameters=True,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_S},
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Dependencia FastAPI: una sesión por request; rollback si el handler falla."""
    sesion = get_sessionmaker()()
    try:
        yield sesion
    except Exception:
        sesion.rollback()
        raise
    finally:
        sesion.close()


def ping_db() -> bool:
    """`SELECT 1` contra la base. Nunca lanza: devuelve False ante cualquier falla."""
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 — /salud no expone detalles internos
        return False
