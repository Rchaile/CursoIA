"""Verificación independiente de T-06 (qa-pruebas): esquema vs docs/04, CP-08 con el manifiesto.

Los tests con base requieren `AIMA_TEST_DATABASE_URL` (nombre de base con "test"); sin ella se
saltean. Cada test corre en una transacción revertida. Los tests estáticos (enums de docs/04 e
independencia modular) no necesitan base. Todos los datos son ficticios.
"""

import ast
import json
import os
import re
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

VARIABLE_URL = "AIMA_TEST_DATABASE_URL"
RAIZ_BACKEND = Path(__file__).resolve().parents[1]
RAIZ_REPO = RAIZ_BACKEND.parent
DOC_MODELO = RAIZ_REPO / "docs" / "04-modelo-datos.md"
MANIFIESTO = RAIZ_REPO / "data" / "sinteticos" / "manifiesto.json"

UNIQUE_VIOLATION = "23505"
CHECK_VIOLATION = "23514"
EXCLUSION_VIOLATION = "23P01"

FILTRO_VIGENCIA = (
    "CAST(:fecha AS date) >= v.vigencia_desde "
    "AND (v.vigencia_hasta IS NULL OR CAST(:fecha AS date) <= v.vigencia_hasta)"
)


# --- utilidades ------------------------------------------------------------------------------


def _enums_de_docs_04() -> dict[str, list[str]]:
    """Parsea la tabla 'Enumeraciones' de docs/04 (fuente de verdad, no una copia en el test)."""
    enums: dict[str, list[str]] = {}
    for linea in DOC_MODELO.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\|\s*`(\w+)`\s*\|(.+)\|\s*$", linea)
        if m and m.group(1).startswith(("estado_", "origen_")):
            enums[m.group(1)] = re.findall(r"`(\w+)`", m.group(2))
    return enums


def _versiones_manual() -> list[dict]:
    datos = json.loads(MANIFIESTO.read_text(encoding="utf-8"))
    versiones = [v for v in datos["versiones"] if v["documento"] == "Manual de Circuitos SIA"]
    return sorted(versiones, key=lambda v: v["numero"])


def _sqlstate(exc: DBAPIError) -> str | None:
    return getattr(exc.orig, "sqlstate", None)


def _constraint(exc: DBAPIError) -> str | None:
    return getattr(getattr(exc.orig, "diag", None), "constraint_name", None)


# --- fixtures --------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get(VARIABLE_URL)
    if not url:
        pytest.skip(f"{VARIABLE_URL} no definida")
    if "test" not in (make_url(url).database or ""):
        pytest.skip("La base debe ser de pruebas")
    eng = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    try:
        with eng.connect() as c:
            c.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        eng.dispose()
        pytest.skip("La base de pruebas no responde")

    from alembic import command
    from alembic.config import Config

    cfg = Config(str(RAIZ_BACKEND / "alembic.ini"))
    cfg.attributes["configurar_logging"] = False
    with eng.begin() as c:
        cfg.attributes["connection"] = c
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


@pytest.fixture
def documento_manual(conn: Connection) -> uuid.UUID:
    """Documento 'Manual de Circuitos SIA' (módulo SIA, sección Autorizaciones), como el manifiesto."""
    sufijo = uuid.uuid4().hex[:6]
    modulo_id = conn.execute(
        text("INSERT INTO modulos (codigo, nombre, en_piloto) VALUES (:c, 'SIA (qa)', true) RETURNING id"),
        {"c": f"SIA{sufijo}"},
    ).scalar_one()
    seccion_id = conn.execute(
        text("INSERT INTO secciones (modulo_id, nombre) VALUES (:m, 'Autorizaciones') RETURNING id"),
        {"m": modulo_id},
    ).scalar_one()
    tipo_id = conn.execute(
        text(
            "INSERT INTO catalogos (tipo, codigo, nombre) VALUES ('TIPO_DOCUMENTO', :c, 'Manual') RETURNING id"
        ),
        {"c": f"MANUAL_{sufijo}"},
    ).scalar_one()
    return conn.execute(
        text(
            "INSERT INTO documentos (seccion_id, tipo_documento_id, titulo) "
            "VALUES (:s, :t, 'Manual de Circuitos SIA') RETURNING id"
        ),
        {"s": seccion_id, "t": tipo_id},
    ).scalar_one()


def _insertar_desde_manifiesto(conn: Connection, documento_id: uuid.UUID, v: dict) -> uuid.UUID:
    return conn.execute(
        text(
            "INSERT INTO documento_versiones (documento_id, numero, vigencia_desde, vigencia_hasta, "
            "formato, ruta_archivo, hash_sha256) VALUES (:d, :n, :desde, :hasta, :f, :r, :h) RETURNING id"
        ),
        {
            "d": documento_id,
            "n": v["numero"],
            "desde": v["vigencia_desde"],
            "hasta": v["vigencia_hasta"],
            "f": v["formato"],
            "r": f"/data/archivos/qa/{v['archivo']}",
            "h": v["sha256"],
        },
    ).scalar_one()


@pytest.fixture
def manual_v1_v2(conn: Connection, documento_manual: uuid.UUID) -> dict[int, uuid.UUID]:
    """Limpia posibles hashes del manifiesto (aislado por transacción) y carga v1 y v2."""
    versiones = {v["numero"]: v for v in _versiones_manual()}
    hashes = [versiones[1]["sha256"], versiones[2]["sha256"]]
    existentes = conn.execute(
        text("SELECT count(*) FROM documento_versiones WHERE hash_sha256 = ANY(:h)"), {"h": hashes}
    ).scalar_one()
    if existentes:
        pytest.skip("aima_test ya tiene versiones con los hashes del manifiesto (seed persistido)")
    return {n: _insertar_desde_manifiesto(conn, documento_manual, versiones[n]) for n in (1, 2)}


# --- CP-08 con los casos reales del manifiesto -----------------------------------------------


def test_manifiesto_tiene_los_casos_cp08() -> None:
    rechazos = {v["numero"]: v["rechazo"] for v in _versiones_manual()}
    assert rechazos == {1: None, 2: None, 3: "SOLAPAMIENTO", 4: "HASH_DUPLICADO"}


def test_cp08_solapada_del_manifiesto_falla_por_exclude(
    conn: Connection, documento_manual: uuid.UUID, manual_v1_v2: dict[int, uuid.UUID]
) -> None:
    solapada = next(v for v in _versiones_manual() if v["rechazo"] == "SOLAPAMIENTO")
    with pytest.raises(DBAPIError) as exc, conn.begin_nested():
        _insertar_desde_manifiesto(conn, documento_manual, solapada)
    assert _sqlstate(exc.value) == EXCLUSION_VIOLATION
    assert _constraint(exc.value) == "ex_documento_versiones_vigencia_solapada"


def test_cp08_duplicado_insert_directo_se_rechaza(
    conn: Connection, documento_manual: uuid.UUID, manual_v1_v2: dict[int, uuid.UUID]
) -> None:
    """INSERT directo del duplicado: se rechaza, pero PG reporta el EXCLUDE (v2 está abierta y la
    vigencia 2026-06-01 la solapa), no el UNIQUE de hash. El orden de chequeo de constraints no está
    garantizado: el servicio debe validar el hash ANTES (docs/06 paso 1) y no inferir el motivo
    del SQLSTATE."""
    duplicado = next(v for v in _versiones_manual() if v["rechazo"] == "HASH_DUPLICADO")
    with pytest.raises(DBAPIError) as exc, conn.begin_nested():
        _insertar_desde_manifiesto(conn, documento_manual, duplicado)
    assert _sqlstate(exc.value) in {UNIQUE_VIOLATION, EXCLUSION_VIOLATION}


def test_cp08_duplicado_con_cierre_automatico_falla_por_unique_y_v2_queda_abierta(
    conn: Connection, documento_manual: uuid.UUID, manual_v1_v2: dict[int, uuid.UUID]
) -> None:
    """Flujo de docs/04: el servicio cierra v2 en (nueva.desde - 1) en la misma transacción e inserta
    la nueva. Con el hash duplicado debe fallar por UNIQUE y, al revertir, v2 sigue con hasta NULL."""
    duplicado = next(v for v in _versiones_manual() if v["rechazo"] == "HASH_DUPLICADO")
    with pytest.raises(DBAPIError) as exc, conn.begin_nested():
        conn.execute(
            text("UPDATE documento_versiones SET vigencia_hasta = CAST(:desde AS date) - 1 WHERE id = :i"),
            {"desde": duplicado["vigencia_desde"], "i": manual_v1_v2[2]},
        )
        _insertar_desde_manifiesto(conn, documento_manual, duplicado)
    assert _sqlstate(exc.value) == UNIQUE_VIOLATION
    assert _constraint(exc.value) == "uq_documento_versiones_hash_sha256"

    hasta_v2 = conn.execute(
        text("SELECT vigencia_hasta FROM documento_versiones WHERE id = :i"), {"i": manual_v1_v2[2]}
    ).scalar_one()
    assert hasta_v2 is None
    total = conn.execute(
        text("SELECT count(*) FROM documento_versiones WHERE documento_id = :d"), {"d": documento_manual}
    ).scalar_one()
    assert total == 2


def test_cp08_solapada_y_duplicado_seguidos_no_alteran_v1_v2(
    conn: Connection, documento_manual: uuid.UUID, manual_v1_v2: dict[int, uuid.UUID]
) -> None:
    for v in _versiones_manual()[2:]:
        with pytest.raises(DBAPIError), conn.begin_nested():
            _insertar_desde_manifiesto(conn, documento_manual, v)
    filas = conn.execute(
        text(
            "SELECT numero, vigencia_desde::text, vigencia_hasta::text FROM documento_versiones "
            "WHERE documento_id = :d ORDER BY numero"
        ),
        {"d": documento_manual},
    ).all()
    assert [tuple(f) for f in filas] == [(1, "2025-01-01", "2025-12-31"), (2, "2026-01-01", None)]


# --- Principio 2: filtro de vigencia ejecutable sobre el esquema -----------------------------


@pytest.mark.parametrize(
    ("fecha", "numero_esperado"),
    [
        ("2025-08-10", 1),
        ("2025-12-31", 1),
        ("2026-01-01", 2),
        ("2027-05-05", 2),
        ("2025-01-01", 1),
        ("2024-12-31", None),
    ],
)
def test_filtro_vigencia_devuelve_la_version_correcta(
    conn: Connection,
    documento_manual: uuid.UUID,
    manual_v1_v2: dict[int, uuid.UUID],
    fecha: str,
    numero_esperado: int | None,
) -> None:
    numeros = (
        conn.execute(
            text(
                f"SELECT v.numero FROM documento_versiones v WHERE v.documento_id = :d AND {FILTRO_VIGENCIA}"
            ),
            {"d": documento_manual, "fecha": fecha},
        )
        .scalars()
        .all()
    )
    assert numeros == ([] if numero_esperado is None else [numero_esperado])


# --- Auditoría: solo inserción aun como superusuario -----------------------------------------


def test_auditoria_solo_insercion_como_superusuario(conn: Connection) -> None:
    es_super = conn.execute(text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")).scalar_one()
    if not es_super:
        pytest.skip("El rol de pruebas no es superusuario: este test verifica el caso ADR-008")
    id_ = conn.execute(
        text(
            "INSERT INTO auditoria (accion, entidad, entidad_id) VALUES ('QA_PRUEBA', 'x', '1') RETURNING id"
        )
    ).scalar_one()
    assert id_ is not None
    for sentencia in (
        "UPDATE auditoria SET accion = 'ALTERADA' WHERE id = :i",
        "DELETE FROM auditoria WHERE id = :i",
        "TRUNCATE auditoria",
        "TRUNCATE auditoria CASCADE",
    ):
        with pytest.raises(DBAPIError), conn.begin_nested():
            conn.execute(text(sentencia), {"i": id_})
    sigue = conn.execute(text("SELECT accion FROM auditoria WHERE id = :i"), {"i": id_}).scalar_one()
    assert sigue == "QA_PRUEBA"


# --- Índices y plan de búsqueda --------------------------------------------------------------


def test_busqueda_vectorial_usa_hnsw(conn: Connection, documento_manual: uuid.UUID) -> None:
    version_id = conn.execute(
        text(
            "INSERT INTO documento_versiones (documento_id, numero, vigencia_desde, formato, ruta_archivo, "
            "hash_sha256) VALUES (:d, 1, '2026-01-01', 'pdf', '/qa/x.pdf', :h) RETURNING id"
        ),
        {"d": documento_manual, "h": uuid.uuid4().hex * 2},
    ).scalar_one()
    conn.execute(
        text(
            "INSERT INTO fragmentos (version_id, orden, texto, embedding, modelo_embedding) "
            "SELECT :v, g, 'fragmento sintético ' || g, "
            "(SELECT array_agg(random())::real[] FROM generate_series(1, 1024) WHERE g > 0)::vector, 'qa' "
            "FROM generate_series(1, 200) g"
        ),
        {"v": version_id},
    )
    conn.execute(text("ANALYZE fragmentos"))
    conn.execute(text("SET LOCAL enable_seqscan = off"))
    consulta = "[" + ",".join(["0.5"] * 1024) + "]"
    plan = "\n".join(
        conn.execute(
            text("EXPLAIN SELECT id FROM fragmentos ORDER BY embedding <=> CAST(:q AS vector) LIMIT 4"),
            {"q": consulta},
        ).scalars()
    )
    assert "ix_fragmentos_embedding_hnsw" in plan


@pytest.mark.parametrize(
    ("tabla", "indice", "metodo"),
    [
        ("fragmentos", "ix_fragmentos_embedding_hnsw", "hnsw"),
        ("fragmentos", "ix_fragmentos_texto_tsv_gin", "gin"),
        ("conocimiento", "ix_conocimiento_embedding_hnsw", "hnsw"),
    ],
)
def test_indices_presentes(conn: Connection, tabla: str, indice: str, metodo: str) -> None:
    definicion = conn.execute(
        text("SELECT indexdef FROM pg_indexes WHERE tablename = :t AND indexname = :i"),
        {"t": tabla, "i": indice},
    ).scalar_one_or_none()
    assert definicion is not None
    assert f"USING {metodo}" in definicion
    if metodo == "hnsw":
        assert "vector_cosine_ops" in definicion


# --- Enums: PG == docs/04 (parseado del documento) -------------------------------------------


def test_docs_04_parseado_tiene_los_seis_enums() -> None:
    assert set(_enums_de_docs_04()) == {
        "estado_consulta",
        "estado_sugerencia",
        "estado_conocimiento",
        "estado_version",
        "origen_respuesta",
        "estado_trabajo",
    }


def test_enums_postgres_identicos_a_docs_04_sin_extras(conn: Connection) -> None:
    filas = conn.execute(
        text(
            "SELECT t.typname, e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
            "JOIN pg_namespace n ON n.oid = t.typnamespace WHERE n.nspname = 'public' "
            "ORDER BY t.typname, e.enumsortorder"
        )
    ).all()
    en_pg: dict[str, list[str]] = {}
    for tipo, valor in filas:
        en_pg.setdefault(tipo, []).append(valor)
    assert en_pg == _enums_de_docs_04()


# --- Otras reglas de docs/04 -----------------------------------------------------------------


def test_consulta_con_fecha_problema_futura_falla_por_check(conn: Connection) -> None:
    sufijo = uuid.uuid4().hex[:6]
    perfil = conn.execute(
        text("INSERT INTO perfiles (codigo, nombre) VALUES (:c, 'Operador qa') RETURNING id"),
        {"c": f"OP{sufijo}"},
    ).scalar_one()
    usuario = conn.execute(
        text(
            "INSERT INTO usuarios (id_login, nombre, perfil_id) VALUES (:l, 'Usuario Ficticio', :p) RETURNING id"
        ),
        {"l": f"qa_{sufijo}", "p": perfil},
    ).scalar_one()
    modulo = conn.execute(
        text("INSERT INTO modulos (codigo, nombre) VALUES (:c, 'M qa') RETURNING id"), {"c": f"M{sufijo}"}
    ).scalar_one()
    cat = conn.execute(
        text("INSERT INTO catalogos (tipo, codigo, nombre) VALUES ('CANAL', :c, 'Tel') RETURNING id"),
        {"c": f"TEL{sufijo}"},
    ).scalar_one()
    with pytest.raises(DBAPIError) as exc, conn.begin_nested():
        conn.execute(
            text(
                "INSERT INTO consultas (fecha_problema, canal_id, solicitante, area_id, modulo_id, "
                "texto_original, operador_id) VALUES (current_date + 1, :c, 'Sector X', :c, :m, 'texto', :u)"
            ),
            {"c": cat, "m": modulo, "u": usuario},
        )
    assert _sqlstate(exc.value) == CHECK_VIOLATION


def test_trabajo_con_tipo_fuera_de_catalogo_falla(conn: Connection) -> None:
    with pytest.raises(DBAPIError) as exc, conn.begin_nested():
        conn.execute(text("INSERT INTO trabajos (tipo, ref_id) VALUES ('BORRAR_TODO', gen_random_uuid())"))
    assert _sqlstate(exc.value) == CHECK_VIOLATION


# --- Independencia modular (estático, sin base) ----------------------------------------------

ARCHIVOS_MODELOS = sorted((RAIZ_BACKEND / "app" / "modules").glob("*/models.py")) + [
    RAIZ_BACKEND / "app" / "workers" / "models.py"
]


@pytest.mark.parametrize("archivo", ARCHIVOS_MODELOS, ids=lambda p: f"{p.parent.name}/models.py")
def test_models_sin_relationship_ni_imports_de_otros_modulos(archivo: Path) -> None:
    arbol = ast.parse(archivo.read_text(encoding="utf-8"))
    propio = f"app.modules.{archivo.parent.name}"
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Name | ast.Attribute):
            nombre = nodo.id if isinstance(nodo, ast.Name) else nodo.attr
            assert nombre not in {"relationship", "backref"}, f"{archivo}: usa {nombre}"
        if isinstance(nodo, ast.ImportFrom) and nodo.module:
            mod = nodo.module
            if mod.startswith("app.modules.") and not mod.startswith(propio):
                pytest.fail(f"{archivo}: importa {mod} (otro módulo)")
            if mod.startswith(("app.gateway_ia", "app.recuperador")):
                pytest.fail(f"{archivo}: importa {mod}")
        if isinstance(nodo, ast.Import):
            for alias in nodo.names:
                assert not alias.name.startswith("app.modules."), f"{archivo}: import {alias.name}"
