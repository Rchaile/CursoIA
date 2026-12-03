"""Seed inicial sintético de AIMA (docs/04-modelo-datos.md, sección "Seed inicial").

Carga catálogos, módulos, secciones del SIA, perfiles y usuarios. Todo es ficticio (CLAUDE.md,
principio 9) y no hay contraseñas: el login es delegado a la API institucional (docs/05), así que
los `id_login` y perfiles coinciden con los usuarios de `login-mock/main.py`.

Idempotente: upsert por clave natural —(tipo, codigo) en catálogos, `codigo` en módulos y
perfiles, `id_login` en usuarios y (módulo, nombre) en secciones—. Una segunda corrida no inserta
ni actualiza nada.

El seed establece valores iniciales; no revierte cambios administrativos de perfil, piloto ni
activo: `perfil_id` (usuarios), `en_piloto` (módulos) y `activo` se fijan solo al insertar. En
conflicto se actualiza únicamente `nombre` si cambió en el seed.

Todo corre en una sola transacción: si algo falla, no queda nada a medias.

Uso (desde backend/, con la variable de entorno DATABASE_URL):
    python -m app.scripts.seed

Los datos (códigos de catálogo, módulos, secciones, perfiles y usuarios) viven en `seed_datos.py`,
fuente única que también usa `generar_sinteticos.py` para validar el set sintético.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, Engine, Table, create_engine, func, literal_column, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.modules import importar_modelos
from app.modules.administracion.models import TIPOS_CATALOGO, Catalogo
from app.modules.documentacion.models import Modulo, Seccion
from app.modules.seguridad.models import Perfil, Usuario
from app.scripts.seed_datos import (
    CATALOGOS,
    MODULOS,
    PERFILES,
    SECCIONES,
    USUARIOS,
    codigos_catalogo,
)

__all__ = [
    "CATALOGOS",
    "MODULOS",
    "PERFILES",
    "SECCIONES",
    "USUARIOS",
    "Resultado",
    "cargar_seed",
    "codigos_catalogo",
    "main",
]

# ---------------------------------------------------------------------------
# Carga
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Resultado:
    insertados: int
    actualizados: int
    sin_cambios: int

    @property
    def total(self) -> int:
        return self.insertados + self.actualizados + self.sin_cambios


def _upsert(
    conn: Connection,
    tabla: Table,
    filas: Sequence[Mapping[str, Any]],
    claves: Sequence[str],
    actualizables: Sequence[str],
) -> Resultado:
    """INSERT ... ON CONFLICT (claves) DO UPDATE solo si algún valor actualizable cambió.

    Las columnas de `filas` que no están en `actualizables` se usan solo al insertar.

    `RETURNING (xmax = 0)` distingue fila insertada (true) de actualizada (false); las filas sin
    cambios no vuelven (el WHERE del DO UPDATE las descarta).
    """
    stmt = insert(tabla).values(list(filas))
    excluida = stmt.excluded
    cambios: dict[str, Any] = {c: excluida[c] for c in actualizables}
    cambios["modificado_en"] = func.now()
    distinto = or_(*(tabla.c[c].is_distinct_from(excluida[c]) for c in actualizables))
    stmt = stmt.on_conflict_do_update(index_elements=list(claves), set_=cambios, where=distinto).returning(
        literal_column("(xmax = 0)").label("insertado")
    )
    devueltas = [fila.insertado for fila in conn.execute(stmt)]
    insertados = sum(1 for x in devueltas if x)
    actualizados = len(devueltas) - insertados
    return Resultado(insertados, actualizados, len(filas) - len(devueltas))


def _cargar_secciones(conn: Connection, modulos: Mapping[str, int]) -> Resultado:
    """`secciones` no tiene UNIQUE: se inserta lo que falte por (modulo_id, nombre)."""
    tabla = Seccion.__table__
    insertados = sin_cambios = 0
    for codigo_modulo, nombres in SECCIONES.items():
        modulo_id = modulos[codigo_modulo]
        existentes = set(conn.scalars(select(tabla.c.nombre).where(tabla.c.modulo_id == modulo_id)))
        faltantes = [n for n in nombres if n not in existentes]
        sin_cambios += len(nombres) - len(faltantes)
        if faltantes:
            conn.execute(insert(tabla), [{"modulo_id": modulo_id, "nombre": n} for n in faltantes])
            insertados += len(faltantes)
    return Resultado(insertados, 0, sin_cambios)


def cargar_seed(conn: Connection) -> dict[str, Resultado]:
    """Carga el seed en la conexión dada. No hace commit: la transacción la maneja quien llama."""
    importar_modelos()
    tipos_desconocidos = set(CATALOGOS) - set(TIPOS_CATALOGO)
    if tipos_desconocidos:
        raise ValueError(f"Tipos de catálogo fuera de docs/04: {sorted(tipos_desconocidos)}")

    resultados: dict[str, Resultado] = {}
    resultados["catalogos"] = _upsert(
        conn,
        Catalogo.__table__,
        [
            {"tipo": tipo, "codigo": codigo, "nombre": nombre}
            for tipo, items in CATALOGOS.items()
            for codigo, nombre in items
        ],
        claves=("tipo", "codigo"),
        actualizables=("nombre",),
    )
    resultados["modulos"] = _upsert(
        conn,
        Modulo.__table__,
        [{"codigo": c, "nombre": n, "en_piloto": p} for c, n, p in MODULOS],
        claves=("codigo",),
        actualizables=("nombre",),  # en_piloto: solo al insertar (decisión del administrador)
    )
    tabla_modulos = Modulo.__table__
    ids_modulo = {
        codigo: id_
        for codigo, id_ in conn.execute(
            select(tabla_modulos.c.codigo, tabla_modulos.c.id).where(
                tabla_modulos.c.codigo.in_([c for c, _, _ in MODULOS])
            )
        )
    }
    resultados["secciones"] = _cargar_secciones(conn, ids_modulo)
    resultados["perfiles"] = _upsert(
        conn,
        Perfil.__table__,
        [{"codigo": c, "nombre": n} for c, n in PERFILES],
        claves=("codigo",),
        actualizables=("nombre",),
    )
    tabla_perfiles = Perfil.__table__
    ids_perfil = {
        codigo: id_
        for codigo, id_ in conn.execute(
            select(tabla_perfiles.c.codigo, tabla_perfiles.c.id).where(
                tabla_perfiles.c.codigo.in_([c for c, _ in PERFILES])
            )
        )
    }
    resultados["usuarios"] = _upsert(
        conn,
        Usuario.__table__,
        [{"id_login": login, "nombre": n, "perfil_id": ids_perfil[p]} for login, n, p in USUARIOS],
        claves=("id_login",),
        actualizables=("nombre",),  # perfil_id: solo al insertar (decisión del administrador)
    )
    return resultados


def main() -> int:
    url = os.environ.get("DATABASE_URL", "")
    if not url.startswith("postgresql"):
        print(
            "Falta la variable DATABASE_URL (URL de PostgreSQL, postgresql+psycopg://...).",
            file=sys.stderr,
        )
        return 1
    engine: Engine | None = None
    try:
        # Dentro del try: una URL mal formada (ArgumentError/ValueError) no debe mostrar traza ni URL.
        engine = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
        with engine.begin() as conn:
            resultados = cargar_seed(conn)
    except (SQLAlchemyError, ValueError) as exc:
        # Sin el detalle del driver: puede incluir host, usuario o valores.
        print(
            f"No se pudo cargar el seed ({type(exc).__name__}). No se guardó ningún cambio. "
            "Verificá que la base esté levantada y que la migración esté aplicada (alembic upgrade head).",
            file=sys.stderr,
        )
        return 1
    finally:
        if engine is not None:
            engine.dispose()

    print("Seed cargado (una sola transacción):")
    for tabla, r in resultados.items():
        print(
            f"  {tabla:10} {r.total:>3} filas del seed: {r.insertados} insertadas, "
            f"{r.actualizados} actualizadas, {r.sin_cambios} sin cambios"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
