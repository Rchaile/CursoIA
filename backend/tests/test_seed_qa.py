"""Tests de QA del seed (T-07) escritos contra docs/04 "Seed inicial", no contra la implementación.

Sin base: nombres visibles exactos contra las tablas de docs/04, autocontrol del generador de datos
sintéticos y que el seed no filtre la URL/credenciales. Con base (`AIMA_TEST_DATABASE_URL`, nombre con
"test"): el seed no reactiva lo desactivado ni duplica secciones. Todo es ficticio; las pruebas con
base corren en una transacción que se revierte.
"""

import os
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url

from app.scripts import seed

VARIABLE_URL = "AIMA_TEST_DATABASE_URL"
RAIZ_BACKEND = Path(__file__).resolve().parents[1]
RAIZ_REPO = RAIZ_BACKEND.parent
DOC_MODELO = RAIZ_REPO / "docs" / "04-modelo-datos.md"
TABLAS = ("catalogos", "modulos", "secciones", "perfiles", "usuarios")


# ---------------------------------------------------------------------------
# Sin base
# ---------------------------------------------------------------------------


def _tabla_doc(marcador: str) -> dict[str, str]:
    """Filas `| `CODIGO` | Nombre |` de la tabla que sigue a `marcador` en docs/04."""
    texto = DOC_MODELO.read_text(encoding="utf-8")
    inicio = texto.index(marcador)
    filas: dict[str, str] = {}
    for linea in texto[inicio:].splitlines()[1:]:
        m = re.match(r"^\s*\|\s*`([A-Z_0-9]+)`\s*\|\s*(.+?)\s*\|\s*$", linea)
        if m:
            filas[m.group(1)] = m.group(2)
        elif filas and not linea.strip().startswith("|"):
            break
    return filas


@pytest.mark.parametrize(
    ("tipo", "marcador"),
    [("TIPO_DOCUMENTO", "Tipos de documento (`TIPO_DOCUMENTO`"), ("AREA", "Áreas del solicitante (`AREA`")],
)
def test_catalogo_aprobado_identico_a_docs04(tipo: str, marcador: str):
    if not DOC_MODELO.exists():
        pytest.skip("docs/04 no disponible")
    esperado = _tabla_doc(marcador)
    assert esperado, f"no se encontró la tabla de {tipo} en docs/04"
    # Mismos códigos, mismos nombres visibles (con tildes) y mismo orden que la tabla aprobada.
    assert list(seed.CATALOGOS[tipo]) == list(esperado.items())


def test_conteo_total_de_catalogos_es_32():
    assert sum(len(v) for v in seed.CATALOGOS.values()) == 32


def _generador():
    pytest.importorskip("reportlab")
    pytest.importorskip("PIL")
    ruta = RAIZ_BACKEND / "app" / "scripts"
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))
    import generar_sinteticos

    return generar_sinteticos


def test_autocontrol_generador_detecta_codigos_invalidos():
    gen = _generador()
    versiones = [
        SimpleNamespace(archivo="ok.pdf", tipo_documento="MANUAL_USUARIO", seccion="Autorizaciones"),
        SimpleNamespace(archivo="viejo.pdf", tipo_documento="MANUAL", seccion="Autorizaciones"),
        SimpleNamespace(archivo="sec.pdf", tipo_documento="OTROS", seccion="Sección inexistente"),
    ]
    consultas = [
        {"id": "C-OK", "modulo": "SIA", "canal": "TICKET", "area": "FILIALES"},
        {"id": "C-MOD", "modulo": "XXX", "canal": "TICKET", "area": "FILIALES"},
        {"id": "C-CAN", "modulo": "SIA", "canal": "FAX", "area": "FILIALES"},
        {"id": "C-AREA", "modulo": "SIA", "canal": "TICKET", "area": "SISTEMAS"},  # es AREA_NIVEL2
    ]
    errores = gen.errores_contra_seed(versiones, consultas)
    texto = "\n".join(errores)
    assert len(errores) == 5, texto
    for clave in ("viejo.pdf", "sec.pdf", "C-MOD", "C-CAN", "C-AREA"):
        assert clave in texto
    assert "ok.pdf" not in texto and "C-OK" not in texto


def test_autocontrol_generador_sin_errores_con_codigos_validos():
    gen = _generador()
    versiones = [
        SimpleNamespace(archivo="a.pdf", tipo_documento=c, seccion="Facturación")
        for c in seed.codigos_catalogo("TIPO_DOCUMENTO")
    ]
    consultas = [
        {"id": f"C{i}", "modulo": m, "canal": "CORREO", "area": a}
        for i, (m, a) in enumerate(
            zip(("SIA", "FAR", "PRE", "SIA", "SIA"), sorted(seed.codigos_catalogo("AREA")))
        )
    ]
    assert gen.errores_contra_seed(versiones, consultas) == []


def test_main_host_inexistente_no_filtra_credenciales(monkeypatch, capsys):
    url = "postgresql+psycopg://usuario_qa_falso:clave_qa_falsa@host-inexistente-qa.invalid:5432/base_qa"
    monkeypatch.setenv("DATABASE_URL", url)
    assert seed.main() == 1
    salida = capsys.readouterr()
    todo = salida.out + salida.err
    assert "No se pudo cargar el seed" in salida.err
    for secreto in ("usuario_qa_falso", "clave_qa_falsa", "host-inexistente", "base_qa", "postgresql"):
        assert secreto not in todo
    assert "Traceback" not in todo


# ---------------------------------------------------------------------------
# Con base
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get(VARIABLE_URL)
    if not url:
        pytest.skip(f"{VARIABLE_URL} no definida")
    if "test" not in (make_url(url).database or ""):
        pytest.skip(f"{VARIABLE_URL} debe apuntar a una base de pruebas")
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


def _conteos(c: Connection) -> dict[str, int]:
    return {t: c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() for t in TABLAS}


def test_seed_no_reactiva_desactivados_en_ninguna_tabla(conn: Connection):
    seed.cargar_seed(conn)
    conn.execute(text("UPDATE catalogos SET activo = false WHERE tipo = 'AREA' AND codigo = 'GERENCIAS'"))
    conn.execute(text("UPDATE modulos SET activo = false WHERE codigo = 'FAR'"))
    conn.execute(text("UPDATE secciones SET activo = false WHERE nombre = 'Facturación'"))
    conn.execute(text("UPDATE usuarios SET activo = false WHERE id_login = 'operador2'"))
    antes = _conteos(conn)
    resultados = seed.cargar_seed(conn)
    assert _conteos(conn) == antes
    for tabla, r in resultados.items():
        assert (r.insertados, r.actualizados) == (0, 0), tabla
    activos = {
        "cat": "SELECT activo FROM catalogos WHERE tipo = 'AREA' AND codigo = 'GERENCIAS'",
        "mod": "SELECT activo FROM modulos WHERE codigo = 'FAR'",
        "usr": "SELECT activo FROM usuarios WHERE id_login = 'operador2'",
    }
    for nombre, sql in activos.items():
        assert conn.execute(text(sql)).scalar_one() is False, nombre
    filas = conn.execute(text("SELECT activo FROM secciones WHERE nombre = 'Facturación'")).scalars().all()
    assert filas == [False]  # ni reactivada ni duplicada


def test_seed_no_duplica_secciones_en_corridas_repetidas(conn: Connection):
    for _ in range(3):
        seed.cargar_seed(conn)
    dup = conn.execute(
        text("SELECT modulo_id, nombre FROM secciones GROUP BY modulo_id, nombre HAVING count(*) > 1")
    ).all()
    assert dup == []


def test_seed_insercion_falla_completa_sin_dejar_nada(conn: Connection, monkeypatch):
    # Un perfil inexistente para un usuario rompe la carga a mitad: no debe quedar nada a medias
    # dentro de la transacción de quien llama (se verifica con un savepoint).
    antes = _conteos(conn)
    monkeypatch.setattr(seed, "USUARIOS", seed.USUARIOS + (("fantasma1", "Fantasma", "NO_EXISTE"),))
    sp = conn.begin_nested()
    with pytest.raises(KeyError):
        seed.cargar_seed(conn)
    sp.rollback()
    assert _conteos(conn) == antes


def test_seed_no_revierte_perfil_asignado_por_admin(conn: Connection):
    seed.cargar_seed(conn)
    conn.execute(
        text(
            "UPDATE usuarios SET perfil_id = (SELECT id FROM perfiles WHERE codigo = 'OPERADOR') "
            "WHERE id_login = 'admin1'"
        )
    )
    seed.cargar_seed(conn)
    perfil = conn.execute(
        text(
            "SELECT p.codigo FROM usuarios u JOIN perfiles p ON p.id = u.perfil_id WHERE u.id_login = 'admin1'"
        )
    ).scalar_one()
    assert perfil == "OPERADOR"
