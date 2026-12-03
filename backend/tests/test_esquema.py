"""Tests de esquema (T-06): constraints de docs/04 verificados contra PostgreSQL real.

Requieren una base de pruebas: `AIMA_TEST_DATABASE_URL=postgresql+psycopg://...@127.0.0.1:5432/aima_test`
(el nombre de la base debe contener "test"). Sin esa variable, o si la base no responde, se saltean.

El fixture aplica `alembic upgrade head` (la migración real, no `create_all`) y cada test corre en
una transacción que se revierte al final: no deja datos. Todos los datos son ficticios.
"""

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError

VARIABLE_URL = "AIMA_TEST_DATABASE_URL"
RAIZ_BACKEND = Path(__file__).resolve().parents[1]

# SQLSTATE de PostgreSQL
UNIQUE_VIOLATION = "23505"
CHECK_VIOLATION = "23514"
EXCLUSION_VIOLATION = "23P01"
INSUFFICIENT_PRIVILEGE = "42501"


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get(VARIABLE_URL)
    if not url:
        pytest.skip(f"{VARIABLE_URL} no definida: se omiten los tests de esquema")
    nombre_base = make_url(url).database or ""
    if "test" not in nombre_base:
        pytest.skip(f"{VARIABLE_URL} debe apuntar a una base de pruebas (nombre con 'test')")
    eng = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 — sin base disponible, se saltea
        eng.dispose()
        pytest.skip("La base de pruebas no responde: se omiten los tests de esquema")

    from alembic import command
    from alembic.config import Config

    cfg = Config(str(RAIZ_BACKEND / "alembic.ini"))
    cfg.attributes["configurar_logging"] = False
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as c:
        trans = c.begin()
        try:
            yield c
        finally:
            trans.rollback()


def _sqlstate(exc: DBAPIError) -> str | None:
    return getattr(exc.orig, "sqlstate", None)


def _constraint(exc: DBAPIError) -> str | None:
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None)


@pytest.fixture
def documento_id(conn: Connection) -> uuid.UUID:
    """Módulo, sección, tipo de documento y documento ficticios."""
    sufijo = uuid.uuid4().hex[:8]
    modulo_id = conn.execute(
        text("INSERT INTO modulos (codigo, nombre) VALUES (:c, 'Módulo de prueba') RETURNING id"),
        {"c": f"T{sufijo}"},
    ).scalar_one()
    seccion_id = conn.execute(
        text("INSERT INTO secciones (modulo_id, nombre) VALUES (:m, 'Sección de prueba') RETURNING id"),
        {"m": modulo_id},
    ).scalar_one()
    tipo_id = conn.execute(
        text(
            "INSERT INTO catalogos (tipo, codigo, nombre) "
            "VALUES ('TIPO_DOCUMENTO', :c, 'Manual de prueba') RETURNING id"
        ),
        {"c": f"MANUAL_{sufijo}"},
    ).scalar_one()
    return conn.execute(
        text(
            "INSERT INTO documentos (seccion_id, tipo_documento_id, titulo) "
            "VALUES (:s, :t, 'Manual ficticio') RETURNING id"
        ),
        {"s": seccion_id, "t": tipo_id},
    ).scalar_one()


def _insertar_version(
    conn: Connection,
    documento_id: uuid.UUID,
    numero: int,
    desde: str,
    hasta: str | None,
    hash_sha256: str | None = None,
) -> None:
    conn.execute(
        text(
            "INSERT INTO documento_versiones "
            "(documento_id, numero, vigencia_desde, vigencia_hasta, formato, ruta_archivo, hash_sha256) "
            "VALUES (:d, :n, :desde, :hasta, 'pdf', :ruta, :h)"
        ),
        {
            "d": documento_id,
            "n": numero,
            "desde": desde,
            "hasta": hasta,
            "ruta": f"/data/archivos/prueba/v{numero}.pdf",
            "h": hash_sha256 or uuid.uuid4().hex + uuid.uuid4().hex,
        },
    )


# --- CP-08 a nivel constraint ---------------------------------------------------------------


def test_versiones_contiguas_se_aceptan(conn: Connection, documento_id: uuid.UUID) -> None:
    # Igual que manual_circuitos_sia v1/v2 del set sintético: v1 cerrada, v2 sin fin.
    _insertar_version(conn, documento_id, 1, "2025-01-01", "2025-12-31")
    _insertar_version(conn, documento_id, 2, "2026-01-01", None)
    total = conn.execute(
        text("SELECT count(*) FROM documento_versiones WHERE documento_id = :d"), {"d": documento_id}
    ).scalar_one()
    assert total == 2


def test_vigencias_solapadas_del_mismo_documento_fallan_por_exclude(
    conn: Connection, documento_id: uuid.UUID
) -> None:
    _insertar_version(conn, documento_id, 1, "2025-01-01", "2025-12-31")
    _insertar_version(conn, documento_id, 2, "2026-01-01", None)
    # manual_circuitos_sia_solapada: se superpone con ambas.
    with pytest.raises(IntegrityError) as exc, conn.begin_nested():
        _insertar_version(conn, documento_id, 3, "2025-11-01", "2026-02-28")
    assert _sqlstate(exc.value) == EXCLUSION_VIOLATION
    assert _constraint(exc.value) == "ex_documento_versiones_vigencia_solapada"


def test_vigencia_abierta_solapa_con_cualquier_fecha_posterior(
    conn: Connection, documento_id: uuid.UUID
) -> None:
    _insertar_version(conn, documento_id, 1, "2026-01-01", None)
    with pytest.raises(IntegrityError) as exc, conn.begin_nested():
        _insertar_version(conn, documento_id, 2, "2030-01-01", None)
    assert _sqlstate(exc.value) == EXCLUSION_VIOLATION


def test_mismo_dia_en_el_borde_es_solapamiento(conn: Connection, documento_id: uuid.UUID) -> None:
    # daterange '[]': ambos extremos inclusive.
    _insertar_version(conn, documento_id, 1, "2025-01-01", "2025-12-31")
    with pytest.raises(IntegrityError) as exc, conn.begin_nested():
        _insertar_version(conn, documento_id, 2, "2025-12-31", None)
    assert _sqlstate(exc.value) == EXCLUSION_VIOLATION


def test_hash_duplicado_falla_por_unique(conn: Connection, documento_id: uuid.UUID) -> None:
    hash_repetido = "e" * 64
    _insertar_version(conn, documento_id, 1, "2025-01-01", "2025-12-31", hash_sha256=hash_repetido)
    with pytest.raises(IntegrityError) as exc, conn.begin_nested():
        _insertar_version(conn, documento_id, 2, "2026-06-01", None, hash_sha256=hash_repetido)
    assert _sqlstate(exc.value) == UNIQUE_VIOLATION
    assert _constraint(exc.value) == "uq_documento_versiones_hash_sha256"


def test_numero_de_version_repetido_falla_por_unique(conn: Connection, documento_id: uuid.UUID) -> None:
    _insertar_version(conn, documento_id, 1, "2025-01-01", "2025-12-31")
    with pytest.raises(IntegrityError) as exc, conn.begin_nested():
        _insertar_version(conn, documento_id, 1, "2026-01-01", None)
    assert _sqlstate(exc.value) == UNIQUE_VIOLATION
    assert _constraint(exc.value) == "uq_documento_versiones_documento_numero"


def test_vigencia_hasta_anterior_a_desde_falla_por_check(conn: Connection, documento_id: uuid.UUID) -> None:
    with pytest.raises(IntegrityError) as exc, conn.begin_nested():
        _insertar_version(conn, documento_id, 1, "2026-01-01", "2025-12-31")
    assert _sqlstate(exc.value) == CHECK_VIOLATION
    assert _constraint(exc.value) == "ck_documento_versiones_vigencia"


def test_formato_no_permitido_falla_por_check(conn: Connection, documento_id: uuid.UUID) -> None:
    with pytest.raises(IntegrityError) as exc, conn.begin_nested():
        conn.execute(
            text(
                "INSERT INTO documento_versiones "
                "(documento_id, numero, vigencia_desde, formato, ruta_archivo, hash_sha256) "
                "VALUES (:d, 1, '2026-01-01', 'exe', '/data/archivos/prueba/x.exe', :h)"
            ),
            {"d": documento_id, "h": "f" * 64},
        )
    assert _sqlstate(exc.value) == CHECK_VIOLATION
    assert _constraint(exc.value) == "ck_documento_versiones_formato"


# --- Auditoría de solo inserción ------------------------------------------------------------


def _insertar_auditoria(conn: Connection) -> int:
    return conn.execute(
        text(
            "INSERT INTO auditoria (accion, entidad, entidad_id) "
            "VALUES ('PRUEBA_ESQUEMA', 'consulta', 'ficticia') RETURNING id"
        )
    ).scalar_one()


def test_auditoria_acepta_insert(conn: Connection) -> None:
    fila_id = _insertar_auditoria(conn)
    assert conn.execute(text("SELECT accion FROM auditoria WHERE id = :i"), {"i": fila_id}).scalar_one() == (
        "PRUEBA_ESQUEMA"
    )


@pytest.mark.parametrize(
    "sentencia",
    [
        "UPDATE auditoria SET accion = 'ALTERADA' WHERE id = :i",
        "DELETE FROM auditoria WHERE id = :i",
        "TRUNCATE auditoria",
    ],
    ids=["update", "delete", "truncate"],
)
def test_auditoria_rechaza_update_delete_truncate(conn: Connection, sentencia: str) -> None:
    fila_id = _insertar_auditoria(conn)
    with pytest.raises(DBAPIError) as exc, conn.begin_nested():
        conn.execute(text(sentencia), {"i": fila_id})
    assert _sqlstate(exc.value) == INSUFFICIENT_PRIVILEGE
    assert "solo inserción" in str(exc.value.orig)


# --- Otras reglas de integridad de docs/04 --------------------------------------------------


def _sufijo() -> str:
    return uuid.uuid4().hex[:8]


def _insertar_usuario(conn: Connection, nombre: str = "Operador Ficticio") -> uuid.UUID:
    perfil_id = conn.execute(
        text("INSERT INTO perfiles (codigo, nombre) VALUES (:c, 'Perfil de prueba') RETURNING id"),
        {"c": f"PERFIL_{_sufijo()}"},
    ).scalar_one()
    return conn.execute(
        text("INSERT INTO usuarios (id_login, nombre, perfil_id) VALUES (:l, :n, :p) RETURNING id"),
        {"l": f"usuario_{_sufijo()}", "n": nombre, "p": perfil_id},
    ).scalar_one()


def _insertar_consulta(conn: Connection, operador_id: uuid.UUID) -> tuple[uuid.UUID, int]:
    """Consulta ficticia mínima. Devuelve (consulta_id, modulo_id)."""
    modulo_id = conn.execute(
        text("INSERT INTO modulos (codigo, nombre) VALUES (:c, 'Módulo de prueba') RETURNING id"),
        {"c": f"M{_sufijo()}"},
    ).scalar_one()
    canal_id = conn.execute(
        text("INSERT INTO catalogos (tipo, codigo, nombre) VALUES ('CANAL', :c, 'Teléfono') RETURNING id"),
        {"c": f"TEL_{_sufijo()}"},
    ).scalar_one()
    consulta_id = conn.execute(
        text(
            "INSERT INTO consultas (fecha_problema, canal_id, solicitante, area_id, modulo_id, "
            "texto_original, operador_id) VALUES (CURRENT_DATE, :c, 'Solicitante ficticio', :c, :m, "
            "'No puedo cargar la autorización', :o) RETURNING id"
        ),
        {"c": canal_id, "m": modulo_id, "o": operador_id},
    ).scalar_one()
    return consulta_id, modulo_id


def _insertar_respuesta_final(conn: Connection, consulta_id: uuid.UUID, operador_id: uuid.UUID) -> uuid.UUID:
    return conn.execute(
        text(
            "INSERT INTO respuestas_finales (consulta_id, texto, origen, operador_id) "
            "VALUES (:c, 'Respuesta ficticia', 'MANUAL', :o) RETURNING id"
        ),
        {"c": consulta_id, "o": operador_id},
    ).scalar_one()


def _insertar_conocimiento(
    conn: Connection, autor_id: uuid.UUID, aprobador_id: uuid.UUID | None, estado: str
) -> uuid.UUID:
    consulta_id, modulo_id = _insertar_consulta(conn, autor_id)
    respuesta_id = _insertar_respuesta_final(conn, consulta_id, autor_id)
    return conn.execute(
        text(
            "INSERT INTO conocimiento (respuesta_id, modulo_id, pregunta_anonimizada, respuesta, autor_id, "
            "estado, aprobador_id) VALUES (:r, :m, 'Pregunta ficticia [DNI]', 'Respuesta ficticia', :a, "
            "CAST(:e AS estado_conocimiento), :ap) RETURNING id"
        ),
        {"r": respuesta_id, "m": modulo_id, "a": autor_id, "e": estado, "ap": aprobador_id},
    ).scalar_one()


def test_conocimiento_aprobado_por_otro_usuario_se_acepta(conn: Connection) -> None:
    autor_id = _insertar_usuario(conn, "Autora Ficticia")
    supervisor_id = _insertar_usuario(conn, "Supervisor Ficticio")
    conocimiento_id = _insertar_conocimiento(conn, autor_id, supervisor_id, "APROBADA")
    assert isinstance(conocimiento_id, uuid.UUID)


def test_autor_no_puede_aprobar_su_conocimiento_falla_por_check(conn: Connection) -> None:
    autor_id = _insertar_usuario(conn, "Autora Ficticia")
    with pytest.raises(IntegrityError) as exc, conn.begin_nested():
        _insertar_conocimiento(conn, autor_id, autor_id, "APROBADA")
    assert _sqlstate(exc.value) == CHECK_VIOLATION
    assert _constraint(exc.value) == "ck_conocimiento_autor_distinto_aprobador"


@pytest.fixture
def sugerencia_y_fuentes(conn: Connection, documento_id: uuid.UUID) -> dict[str, uuid.UUID]:
    """Sugerencia, fragmento y conocimiento ficticios para probar `fuentes_citadas`."""
    operador_id = _insertar_usuario(conn)
    consulta_id, _ = _insertar_consulta(conn, operador_id)
    sugerencia_id = conn.execute(
        text(
            "INSERT INTO sugerencias (consulta_id, texto, anonimizacion_ok) "
            "VALUES (:c, 'Sugerencia ficticia', true) RETURNING id"
        ),
        {"c": consulta_id},
    ).scalar_one()
    _insertar_version(conn, documento_id, 1, "2026-01-01", None)
    version_id = conn.execute(
        text("SELECT id FROM documento_versiones WHERE documento_id = :d"), {"d": documento_id}
    ).scalar_one()
    fragmento_id = conn.execute(
        text(
            "INSERT INTO fragmentos (version_id, orden, texto) VALUES (:v, 1, 'Texto ficticio') RETURNING id"
        ),
        {"v": version_id},
    ).scalar_one()
    conocimiento_id = _insertar_conocimiento(conn, operador_id, None, "PENDIENTE_APROBACION")
    return {"sugerencia": sugerencia_id, "fragmento": fragmento_id, "conocimiento": conocimiento_id}


def _insertar_fuente(
    conn: Connection,
    sugerencia_id: uuid.UUID,
    fragmento_id: uuid.UUID | None,
    conocimiento_id: uuid.UUID | None,
) -> None:
    conn.execute(
        text(
            "INSERT INTO fuentes_citadas (sugerencia_id, fragmento_id, conocimiento_id) VALUES (:s, :f, :k)"
        ),
        {"s": sugerencia_id, "f": fragmento_id, "k": conocimiento_id},
    )


@pytest.mark.parametrize("origen", ["fragmento", "conocimiento"])
def test_fuente_citada_con_un_solo_origen_se_acepta(
    conn: Connection, sugerencia_y_fuentes: dict[str, uuid.UUID], origen: str
) -> None:
    ids = sugerencia_y_fuentes
    _insertar_fuente(
        conn,
        ids["sugerencia"],
        ids["fragmento"] if origen == "fragmento" else None,
        ids["conocimiento"] if origen == "conocimiento" else None,
    )


@pytest.mark.parametrize("caso", ["ambos", "ninguno"])
def test_fuente_citada_sin_xor_falla_por_check(
    conn: Connection, sugerencia_y_fuentes: dict[str, uuid.UUID], caso: str
) -> None:
    ids = sugerencia_y_fuentes
    fragmento = ids["fragmento"] if caso == "ambos" else None
    conocimiento = ids["conocimiento"] if caso == "ambos" else None
    with pytest.raises(IntegrityError) as exc, conn.begin_nested():
        _insertar_fuente(conn, ids["sugerencia"], fragmento, conocimiento)
    assert _sqlstate(exc.value) == CHECK_VIOLATION
    assert _constraint(exc.value) == "ck_fuentes_citadas_fragmento_xor_conocimiento"


ENUMS_DOCS_04 = {
    "estado_consulta": [
        "ABIERTA",
        "PENDIENTE_SUGERENCIA",
        "EN_ANALISIS",
        "REVISION_ANONIMIZACION",
        "DERIVADA",
        "RESPONDIDA",
        "CERRADA",
    ],
    "estado_sugerencia": ["GENERADA", "ACEPTADA", "CORREGIDA", "DESCARTADA"],
    "estado_conocimiento": ["PROPUESTA", "PENDIENTE_APROBACION", "APROBADA", "RECHAZADA", "DADA_DE_BAJA"],
    "estado_version": [
        "CARGADA",
        "PROCESANDO",
        "INDEXADA",
        "PARA_REVISION",
        "VIGENCIA_CERRADA",
        "ARCHIVADA",
    ],
    "origen_respuesta": ["ACEPTADA", "CORREGIDA", "MANUAL", "NIVEL_2"],
    "estado_trabajo": ["PENDIENTE", "EN_PROCESO", "OK", "ERROR"],
}


@pytest.mark.parametrize("nombre", sorted(ENUMS_DOCS_04))
def test_enums_postgres_coinciden_con_docs_04(conn: Connection, nombre: str) -> None:
    valores = (
        conn.execute(
            text(
                "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
                "WHERE t.typname = :n ORDER BY e.enumsortorder"
            ),
            {"n": nombre},
        )
        .scalars()
        .all()
    )
    assert valores == ENUMS_DOCS_04[nombre]


def test_enums_python_coinciden_con_docs_04() -> None:
    from app.modules.asistente.models import EstadoSugerencia
    from app.modules.conocimiento.models import EstadoConocimiento
    from app.modules.consultas.models import EstadoConsulta, OrigenRespuesta
    from app.modules.documentacion.models import EstadoVersion
    from app.workers.models import EstadoTrabajo

    clases = {
        "estado_consulta": EstadoConsulta,
        "estado_sugerencia": EstadoSugerencia,
        "estado_conocimiento": EstadoConocimiento,
        "estado_version": EstadoVersion,
        "origen_respuesta": OrigenRespuesta,
        "estado_trabajo": EstadoTrabajo,
    }
    for nombre, clase in clases.items():
        assert [m.value for m in clase] == ENUMS_DOCS_04[nombre], nombre


@pytest.mark.parametrize(
    ("indice", "fragmento_def"),
    [
        ("ix_fragmentos_embedding_hnsw", "USING hnsw (embedding vector_cosine_ops)"),
        ("ix_conocimiento_embedding_hnsw", "USING hnsw (embedding vector_cosine_ops)"),
        ("ix_fragmentos_texto_tsv_gin", "USING gin (texto_tsv)"),
    ],
)
def test_indices_hnsw_y_gin(conn: Connection, indice: str, fragmento_def: str) -> None:
    definicion = conn.execute(
        text("SELECT indexdef FROM pg_indexes WHERE indexname = :i"), {"i": indice}
    ).scalar_one()
    assert fragmento_def in definicion


def test_texto_tsv_generado_en_espanol(conn: Connection, documento_id: uuid.UUID) -> None:
    _insertar_version(conn, documento_id, 1, "2026-01-01", None)
    version_id = conn.execute(
        text("SELECT id FROM documento_versiones WHERE documento_id = :d"), {"d": documento_id}
    ).scalar_one()
    conn.execute(
        text("INSERT INTO fragmentos (version_id, orden, texto) VALUES (:v, 1, :t)"),
        {"v": version_id, "t": "Las autorizaciones de internación domiciliaria"},
    )
    coincide = conn.execute(
        text(
            "SELECT texto_tsv @@ to_tsquery('spanish', 'autorización') FROM fragmentos WHERE version_id = :v"
        ),
        {"v": version_id},
    ).scalar_one()
    assert coincide is True


def test_consulta_numero_correlativo_y_uuid(conn: Connection, documento_id: uuid.UUID) -> None:
    perfil_id = conn.execute(
        text("INSERT INTO perfiles (codigo, nombre) VALUES (:c, 'Operador de prueba') RETURNING id"),
        {"c": f"OP_{uuid.uuid4().hex[:8]}"},
    ).scalar_one()
    usuario_id = conn.execute(
        text(
            "INSERT INTO usuarios (id_login, nombre, perfil_id) VALUES (:l, 'Operador Ficticio', :p) RETURNING id"
        ),
        {"l": f"operador_{uuid.uuid4().hex[:8]}", "p": perfil_id},
    ).scalar_one()
    modulo_id = conn.execute(text("SELECT id FROM modulos ORDER BY id DESC LIMIT 1")).scalar_one()
    canal_id = conn.execute(
        text("INSERT INTO catalogos (tipo, codigo, nombre) VALUES ('CANAL', :c, 'Teléfono') RETURNING id"),
        {"c": f"TEL_{uuid.uuid4().hex[:8]}"},
    ).scalar_one()
    filas = [
        conn.execute(
            text(
                "INSERT INTO consultas (fecha_problema, canal_id, solicitante, area_id, modulo_id, "
                "texto_original, operador_id) VALUES (CURRENT_DATE, :c, 'Solicitante ficticio', :c, :m, "
                "'No puedo cargar la autorización', :o) RETURNING id, numero, estado"
            ),
            {"c": canal_id, "m": modulo_id, "o": usuario_id},
        ).one()
        for _ in range(2)
    ]
    assert all(isinstance(f.id, uuid.UUID) and f.id.version == 4 for f in filas)
    assert filas[1].numero > filas[0].numero
    assert filas[0].estado == "ABIERTA"

    with pytest.raises(IntegrityError) as exc, conn.begin_nested():
        conn.execute(
            text(
                "INSERT INTO consultas (fecha_problema, canal_id, solicitante, area_id, modulo_id, "
                "texto_original, operador_id) VALUES (CURRENT_DATE + 1, :c, 'Solicitante ficticio', :c, :m, "
                "'Consulta con fecha futura', :o)"
            ),
            {"c": canal_id, "m": modulo_id, "o": usuario_id},
        )
    assert _constraint(exc.value) == "ck_consultas_fecha_problema_no_futura"


# --- Modelos y migración sincronizados (equivalente a `alembic check`) ----------------------


def test_modelos_y_migracion_sin_diferencias(engine: Engine) -> None:
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.core.db import Base
    from app.modules import importar_modelos

    importar_modelos()
    with engine.connect() as c:
        contexto = MigrationContext.configure(c, opts={"compare_type": True})
        diferencias = compare_metadata(contexto, Base.metadata)
    assert diferencias == []


def test_pk_y_fk_con_nombre_explicito(conn: Connection) -> None:
    """Ninguna PK/FK queda con el nombre por defecto de PostgreSQL (`*_pkey`, `*_fkey`)."""
    filas = conn.execute(
        text(
            "SELECT c.conname, c.contype, t.relname FROM pg_constraint c "
            "JOIN pg_class t ON t.oid = c.conrelid JOIN pg_namespace n ON n.oid = t.relnamespace "
            "WHERE n.nspname = 'public' AND c.contype IN ('p', 'f') AND t.relname <> 'alembic_version'"
        )
    ).all()
    assert filas
    for nombre, tipo, tabla in filas:
        prefijo = f"pk_{tabla}" if tipo == "p" else f"fk_{tabla}_"
        assert nombre.startswith(prefijo), nombre


def _nombres_de_constraints_en_base(c: Connection) -> set[tuple[str, str]]:
    filas = c.execute(
        text(
            "SELECT t.relname, c.conname FROM pg_constraint c "
            "JOIN pg_class t ON t.oid = c.conrelid JOIN pg_namespace n ON n.oid = t.relnamespace "
            "WHERE n.nspname = 'public' AND c.contype IN ('p', 'f', 'u', 'c', 'x') "
            "AND t.relname <> 'alembic_version' "
            "UNION ALL "
            "SELECT i.tablename, i.indexname FROM pg_indexes i WHERE i.schemaname = 'public' "
            "AND i.tablename <> 'alembic_version' "
            "AND NOT EXISTS (SELECT 1 FROM pg_constraint k WHERE k.conname = i.indexname)"
        )
    ).all()
    return {(tabla, nombre) for tabla, nombre in filas}


def _nombres_de_constraints_en_modelos() -> set[tuple[str, str]]:
    from app.core.db import Base
    from app.modules import importar_modelos

    importar_modelos()
    nombres: set[tuple[str, str]] = set()
    for tabla in Base.metadata.tables.values():
        nombres |= {(tabla.name, str(k.name)) for k in tabla.constraints}
        nombres |= {(tabla.name, str(i.name)) for i in tabla.indexes}
    return nombres


def test_nombres_de_constraints_e_indices_coinciden_con_modelos(conn: Connection) -> None:
    """`compare_metadata` no compara nombres de CHECK/PK/FK: este test cubre ese hueco."""
    assert _nombres_de_constraints_en_base(conn) == _nombres_de_constraints_en_modelos()


# --- Reversibilidad de la migración ---------------------------------------------------------


def test_migracion_reversible_upgrade_downgrade_upgrade() -> None:
    """upgrade head -> downgrade base -> upgrade head sobre una base descartable, sin diferencias.

    La base se crea desde template0 con nombre `aima_test_rev_<aleatorio>` en el mismo servidor que
    AIMA_TEST_DATABASE_URL y se borra al final (requiere permiso CREATEDB).
    """
    url = os.environ.get(VARIABLE_URL)
    if not url:
        pytest.skip(f"{VARIABLE_URL} no definida: se omite el test de reversibilidad")
    url_base = make_url(url)
    if "test" not in (url_base.database or ""):
        pytest.skip(f"{VARIABLE_URL} debe apuntar a una base de pruebas (nombre con 'test')")

    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.config import Config
    from alembic.migration import MigrationContext

    from app.core.db import Base
    from app.modules import importar_modelos

    nombre_rev = f"aima_test_rev_{uuid.uuid4().hex[:10]}"
    admin = create_engine(
        url, isolation_level="AUTOCOMMIT", hide_parameters=True, connect_args={"connect_timeout": 3}
    )
    try:
        with admin.connect() as c:
            c.execute(text(f'CREATE DATABASE "{nombre_rev}" TEMPLATE template0'))
    except Exception:  # noqa: BLE001 — sin servidor o sin CREATEDB, se saltea
        admin.dispose()
        pytest.skip("No se pudo crear la base descartable: se omite el test de reversibilidad")

    eng = create_engine(url_base.set(database=nombre_rev), hide_parameters=True)
    try:
        cfg = Config(str(RAIZ_BACKEND / "alembic.ini"))
        cfg.attributes["configurar_logging"] = False

        def _alembic(accion: str, destino: str) -> None:
            with eng.begin() as conn:
                cfg.attributes["connection"] = conn
                getattr(command, accion)(cfg, destino)

        _alembic("upgrade", "head")
        _alembic("downgrade", "base")
        with eng.connect() as c:
            tablas = c.execute(
                text(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                    "AND tablename <> 'alembic_version'"
                )
            ).all()
            enums = c.execute(text("SELECT typname FROM pg_type WHERE typtype = 'e'")).all()
            funcion = c.execute(
                text("SELECT 1 FROM pg_proc WHERE proname = 'auditoria_solo_insercion'")
            ).all()
        assert tablas == [] and enums == [] and funcion == []

        _alembic("upgrade", "head")
        importar_modelos()
        with eng.connect() as c:
            contexto = MigrationContext.configure(c, opts={"compare_type": True})
            assert compare_metadata(contexto, Base.metadata) == []
            assert _nombres_de_constraints_en_base(c) == _nombres_de_constraints_en_modelos()
    finally:
        eng.dispose()
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{nombre_rev}" WITH (FORCE)'))
        admin.dispose()
