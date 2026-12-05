"""Servicio de `administracion`: lectura de catálogos activos para los formularios y, para los demás
módulos (que no consultan `catalogos` directo), `codigos_por_id`, `codigo_si_activo` e `id_si_activo`."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NoEncontrado
from app.modules.administracion.models import Catalogo
from app.modules.administracion.schemas import ItemCatalogo
from app.modules.documentacion.service import listar_modulos_activos, listar_secciones_activas

# Segmento de URL -> `catalogos.tipo`. `modulo` no es de `catalogos`: lo resuelve `documentacion`.
TIPOS_URL: dict[str, str] = {
    "canal": "CANAL",
    "area": "AREA",
    "marca": "MARCA_RESOLUCION",
    "area_nivel2": "AREA_NIVEL2",
    "tipo_documento": "TIPO_DOCUMENTO",
}
TIPO_MODULO = "modulo"
TIPO_SECCION = "seccion"
TIPOS_DISPONIBLES: tuple[str, ...] = (*TIPOS_URL, TIPO_MODULO, TIPO_SECCION)


def listar_catalogo(session: Session, tipo: str) -> list[ItemCatalogo]:
    """Ítems activos del catálogo `tipo`, ordenados por nombre. Tipo desconocido → 404."""
    if tipo == TIPO_MODULO:
        return [ItemCatalogo(id=i, codigo=c, nombre=n) for i, c, n in listar_modulos_activos(session)]
    if tipo == TIPO_SECCION:
        return [
            ItemCatalogo(id=i, codigo=c, nombre=n, modulo_id=m)
            for i, c, n, m in listar_secciones_activas(session)
        ]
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


# ---------------------------------------------------------------------------- uso desde otros módulos
def codigos_por_id(session: Session, ids: set[int]) -> dict[int, str]:
    """`id -> codigo` de los ítems de `catalogos` pedidos (activos o no: sirve para mostrar históricos)."""
    if not ids:
        return {}
    filas = session.execute(select(Catalogo.id, Catalogo.codigo).where(Catalogo.id.in_(ids))).all()
    return {f.id: f.codigo for f in filas}


def codigo_si_activo(session: Session, tipo_db: str, catalogo_id: int) -> str | None:
    """Código del ítem si existe, es del `tipo_db` (p. ej. `AREA_NIVEL2`) y está activo; si no, `None`."""
    return session.scalar(
        select(Catalogo.codigo).where(
            Catalogo.id == catalogo_id, Catalogo.tipo == tipo_db, Catalogo.activo.is_(True)
        )
    )


def id_si_activo(session: Session, tipo_db: str, codigo: str) -> int | None:
    """Id del ítem activo `(tipo_db, codigo)` (p. ej. una marca de resolución); si no, `None`."""
    return session.scalar(
        select(Catalogo.id).where(
            Catalogo.tipo == tipo_db, Catalogo.codigo == codigo, Catalogo.activo.is_(True)
        )
    )
