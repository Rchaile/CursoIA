"""Servicio de `administracion`: lectura de catálogos activos para los formularios."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NoEncontrado
from app.modules.administracion.models import Catalogo
from app.modules.administracion.schemas import ItemCatalogo
from app.modules.documentacion.service import listar_modulos_activos

# Segmento de URL -> `catalogos.tipo`. `modulo` no es de `catalogos`: lo resuelve `documentacion`.
TIPOS_URL: dict[str, str] = {
    "canal": "CANAL",
    "area": "AREA",
    "marca": "MARCA_RESOLUCION",
    "area_nivel2": "AREA_NIVEL2",
}
TIPO_MODULO = "modulo"
TIPOS_DISPONIBLES: tuple[str, ...] = (*TIPOS_URL, TIPO_MODULO)


def listar_catalogo(session: Session, tipo: str) -> list[ItemCatalogo]:
    """Ítems activos del catálogo `tipo`, ordenados por nombre. Tipo desconocido → 404."""
    if tipo == TIPO_MODULO:
        return [ItemCatalogo(id=i, codigo=c, nombre=n) for i, c, n in listar_modulos_activos(session)]
    tipo_db = TIPOS_URL.get(tipo)
    if tipo_db is None:
        raise NoEncontrado(
            "El catálogo indicado no existe. Tipos válidos: " + ", ".join(TIPOS_DISPONIBLES) + "."
        )
    filas = session.execute(
        select(Catalogo.id, Catalogo.codigo, Catalogo.nombre)
        .where(Catalogo.tipo == tipo_db, Catalogo.activo.is_(True))
        .order_by(Catalogo.nombre, Catalogo.id)
    ).all()
    return [ItemCatalogo(id=f.id, codigo=f.codigo, nombre=f.nombre) for f in filas]
