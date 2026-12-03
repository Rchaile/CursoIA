"""Tests del seed inicial (T-07): `app/scripts/seed.py`.

Los tests con base requieren `AIMA_TEST_DATABASE_URL` (nombre de base con "test"); sin ella, o si la
base no responde, se saltean. Corren en una transacción que se revierte: no dejan datos.
Los tests sin base verifican coherencia con `login-mock/main.py`, con docs/04 y con el set
sintético de `data/sinteticos/`. Todo es ficticio.
"""

import importlib.util
import json
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url

from app.modules.administracion.models import TIPOS_CATALOGO
from app.scripts import seed

VARIABLE_URL = "AIMA_TEST_DATABASE_URL"
RAIZ_BACKEND = Path(__file__).resolve().parents[1]
RAIZ_REPO = RAIZ_BACKEND.parent
TABLAS = ("catalogos", "modulos", "secciones", "perfiles", "usuarios")

TIPO_DOCUMENTO_APROBADO = {
    "MANUAL_USUARIO": "Manual de usuario",
    "RESOLUCION": "Resolución",
    "NORMATIVA": "Normativa",
    "GUIA_USO": "Guía de uso",
    "MEMORANDUM": "Memorándum",
    "OTROS": "Otros documentos",
}
AREA_APROBADA = {
    "FILIALES": "Filiales",
    "CASA_CENTRAL": "Casa central",
    "PRESTADORES": "Prestadores",
    "AFILIADOS": "Afiliados",
    "GERENCIAS": "Gerencias",
}


# ---------------------------------------------------------------------------
# Sin base
# ---------------------------------------------------------------------------


def test_catalogos_aprobados_con_codigos_exactos():
    assert dict(seed.CATALOGOS["TIPO_DOCUMENTO"]) == TIPO_DOCUMENTO_APROBADO
    assert dict(seed.CATALOGOS["AREA"]) == AREA_APROBADA


def test_tipos_de_catalogo_de_docs04_y_codigos_validos():
    assert set(seed.CATALOGOS) == set(TIPOS_CATALOGO)
    for tipo, items in seed.CATALOGOS.items():
        codigos = [c for c, _ in items]
        assert len(codigos) == len(set(codigos)), tipo
        for codigo in codigos:
            assert codigo.isascii() and codigo == codigo.upper(), codigo
            assert all(ch.isalnum() or ch == "_" for ch in codigo), codigo
    assert seed.codigos_catalogo("MARCA_RESOLUCION") == {
        "SIN_DOCUMENTACION",
        "RESOLUCION_MANUAL",
        "RESOLUCION_NIVEL_2",
        "FUERA_DE_ALCANCE",
        "CONTROL_SUPERVISOR",
    }


def test_modulos_y_secciones_segun_docs04():
    assert {c: p for c, _, p in seed.MODULOS} == {"SIA": True, "FAR": False, "PRE": False}
    assert set(seed.SECCIONES) == {"SIA"}
    assert len(seed.SECCIONES["SIA"]) == 5


def test_usuarios_coherentes_con_login_mock():
    ruta = RAIZ_REPO / "login-mock" / "main.py"
    if not ruta.exists():
        pytest.skip("login-mock/main.py no está disponible en este entorno")
    spec = importlib.util.spec_from_file_location("login_mock_main", ruta)
    assert spec and spec.loader
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    esperado = {login: (nombre, rol) for login, (nombre, rol) in modulo.USUARIOS.items()}
    assert {login: (n, p) for login, n, p in seed.USUARIOS} == esperado
    perfiles = {c for c, _ in seed.PERFILES}
    assert {p for _, _, p in seed.USUARIOS} <= perfiles
    assert perfiles == {"OPERADOR", "SUPERVISOR", "REFERENTE", "ADMIN", "AUDITOR"}


def test_datos_sinteticos_usan_codigos_del_seed():
    carpeta = RAIZ_REPO / "data" / "sinteticos"
    if not carpeta.exists():
        pytest.skip("data/sinteticos no está disponible en este entorno")
    manifiesto = json.loads((carpeta / "manifiesto.json").read_text(encoding="utf-8"))
    tipos = seed.codigos_catalogo("TIPO_DOCUMENTO")
    for v in manifiesto["versiones"]:
        assert v["tipo_documento"] in tipos, v["archivo"]
        assert v["seccion"] in seed.SECCIONES[v["modulo"]], v["archivo"]
    modulos = {c for c, _, _ in seed.MODULOS}
    for linea in (carpeta / "consultas.jsonl").read_text(encoding="utf-8").splitlines():
        c = json.loads(linea)
        assert c["modulo"] in modulos, c["id"]
        assert c["canal"] in seed.codigos_catalogo("CANAL"), c["id"]
        assert c["area"] in seed.codigos_catalogo("AREA"), c["id"]


def test_main_sin_database_url(monkeypatch, capsys):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert seed.main() == 1
    assert "DATABASE_URL" in capsys.readouterr().err


def test_main_base_caida_no_muestra_la_url(monkeypatch, capsys):
    # Puerto 1: la conexión falla enseguida. Usuario y clave ficticios.
    url = "postgresql+psycopg://usuario_ficticio:clave_ficticia@127.0.0.1:1/aima_test"
    monkeypatch.setenv("DATABASE_URL", url)
    assert seed.main() == 1
    salida = capsys.readouterr()
    todo = salida.out + salida.err
    assert "No se pudo cargar el seed" in salida.err
    assert "clave_ficticia" not in todo and "usuario_ficticio" not in todo and "127.0.0.1" not in todo


def test_main_url_mal_formada_sin_traza_ni_clave(monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:clave@:abc/x")
    assert seed.main() == 1
    salida = capsys.readouterr()
    todo = salida.out + salida.err
    assert "No se pudo cargar el seed" in salida.err
    assert "clave" not in todo and "Traceback" not in todo


def test_seed_datos_es_la_fuente_unica():
    from app.scripts import seed_datos

    assert seed.CATALOGOS is seed_datos.CATALOGOS
    assert seed.MODULOS is seed_datos.MODULOS
    assert seed.SECCIONES is seed_datos.SECCIONES
    assert seed.PERFILES is seed_datos.PERFILES
    assert seed.USUARIOS is seed_datos.USUARIOS
    # Sin dependencias del backend ni de SQLAlchemy (lo usa el generador de sintéticos).
    fuente = (RAIZ_BACKEND / "app" / "scripts" / "seed_datos.py").read_text(encoding="utf-8")
    assert "import app" not in fuente and "from app" not in fuente and "sqlalchemy" not in fuente


def test_generador_no_toca_la_salida_si_el_autocontrol_falla(monkeypatch, tmp_path):
    pytest.importorskip("reportlab")
    pytest.importorskip("PIL")
    pytest.importorskip("pypdf")
    import sys

    ruta = str(RAIZ_BACKEND / "app" / "scripts")
    if ruta not in sys.path:
        sys.path.insert(0, ruta)
    import generar_sinteticos as gen

    salida = tmp_path / "sinteticos"
    salida.mkdir()
    (salida / "consultas.jsonl").write_text("original", encoding="utf-8")
    monkeypatch.setattr(gen, "SALIDA", salida)
    invalida = dict(gen.CONSULTAS[0], id="C-MALA", canal="FAX")
    monkeypatch.setattr(gen, "CONSULTAS", [*gen.CONSULTAS, invalida])
    with pytest.raises(SystemExit, match="C-MALA"):
        gen.main()
    assert [x.name for x in salida.iterdir()] == ["consultas.jsonl"]
    assert (salida / "consultas.jsonl").read_text(encoding="utf-8") == "original"
    assert [x.name for x in tmp_path.iterdir()] == ["sinteticos"]  # sin temporales sueltos


# ---------------------------------------------------------------------------
# Con base
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get(VARIABLE_URL)
    if not url:
        pytest.skip(f"{VARIABLE_URL} no definida: se omiten los tests del seed con base")
    if "test" not in (make_url(url).database or ""):
        pytest.skip(f"{VARIABLE_URL} debe apuntar a una base de pruebas (nombre con 'test')")
    eng = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 — sin base disponible, se saltea
        eng.dispose()
        pytest.skip("La base de pruebas no responde: se omiten los tests del seed con base")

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


def _conteos(conn: Connection) -> dict[str, int]:
    return {t: conn.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() for t in TABLAS}


def test_seed_carga_lo_esperado(conn: Connection):
    resultados = seed.cargar_seed(conn)
    esperados = {
        "catalogos": sum(len(v) for v in seed.CATALOGOS.values()),
        "modulos": 3,
        "secciones": 5,
        "perfiles": 5,
        "usuarios": 6,
    }
    assert {t: r.total for t, r in resultados.items()} == esperados

    n_catalogos = conn.execute(
        text("SELECT count(*) FROM catalogos WHERE tipo = ANY(:tipos)"), {"tipos": list(seed.CATALOGOS)}
    ).scalar_one()
    assert n_catalogos >= esperados["catalogos"]
    tipo_doc = dict(
        conn.execute(text("SELECT codigo, nombre FROM catalogos WHERE tipo = 'TIPO_DOCUMENTO'")).all()
    )
    assert {c: tipo_doc[c] for c in TIPO_DOCUMENTO_APROBADO} == TIPO_DOCUMENTO_APROBADO
    area = dict(conn.execute(text("SELECT codigo, nombre FROM catalogos WHERE tipo = 'AREA'")).all())
    assert {c: area[c] for c in AREA_APROBADA} == AREA_APROBADA

    modulos = dict(conn.execute(text("SELECT codigo, en_piloto FROM modulos")).all())
    assert {c: modulos[c] for c in ("SIA", "FAR", "PRE")} == {"SIA": True, "FAR": False, "PRE": False}
    secciones = set(
        conn.scalars(
            text(
                "SELECT s.nombre FROM secciones s JOIN modulos m ON m.id = s.modulo_id WHERE m.codigo = 'SIA'"
            )
        )
    )
    assert set(seed.SECCIONES["SIA"]) <= secciones

    # Existencia y perfil: el perfil inicial solo se fija al insertar, así que se verifica para los
    # usuarios que esta corrida insertó (base limpia de la transacción). `activo` no se exige: el seed
    # respeta las bajas que haya hecho un administrador.
    usuarios = {
        login: (nombre, perfil)
        for login, nombre, perfil in conn.execute(
            text(
                "SELECT u.id_login, u.nombre, p.codigo FROM usuarios u JOIN perfiles p ON p.id = u.perfil_id"
            )
        )
    }
    for login, nombre, perfil in seed.USUARIOS:
        assert login in usuarios, login
        assert usuarios[login][0] == nombre, login
        if resultados["usuarios"].insertados == len(seed.USUARIOS):
            assert usuarios[login][1] == perfil, login


def test_seed_es_idempotente(conn: Connection):
    seed.cargar_seed(conn)
    antes = _conteos(conn)
    segunda = seed.cargar_seed(conn)
    assert _conteos(conn) == antes
    for tabla, r in segunda.items():
        assert (r.insertados, r.actualizados) == (0, 0), tabla
        assert r.sin_cambios == r.total, tabla


def test_seed_actualiza_un_nombre_cambiado_sin_duplicar(conn: Connection):
    seed.cargar_seed(conn)
    conn.execute(text("UPDATE catalogos SET nombre = 'otro' WHERE tipo = 'AREA' AND codigo = 'FILIALES'"))
    conn.execute(text("UPDATE modulos SET activo = false WHERE codigo = 'PRE'"))
    antes = _conteos(conn)
    resultados = seed.cargar_seed(conn)
    assert _conteos(conn) == antes
    assert resultados["catalogos"].actualizados == 1
    nombre = conn.execute(
        text("SELECT nombre FROM catalogos WHERE tipo = 'AREA' AND codigo = 'FILIALES'")
    ).scalar_one()
    assert nombre == "Filiales"
    # `activo` no lo toca el seed: no reactiva lo que un administrador dio de baja.
    assert conn.execute(text("SELECT activo FROM modulos WHERE codigo = 'PRE'")).scalar_one() is False


def test_seed_no_revierte_piloto_ni_perfil_asignados_por_admin(conn: Connection):
    seed.cargar_seed(conn)
    conn.execute(text("UPDATE modulos SET en_piloto = true WHERE codigo = 'FAR'"))
    conn.execute(text("UPDATE modulos SET en_piloto = false WHERE codigo = 'SIA'"))
    conn.execute(
        text(
            "UPDATE usuarios SET perfil_id = (SELECT id FROM perfiles WHERE codigo = 'AUDITOR') "
            "WHERE id_login = 'operador1'"
        )
    )
    resultados = seed.cargar_seed(conn)
    for tabla, r in resultados.items():
        assert (r.insertados, r.actualizados) == (0, 0), tabla
    piloto = dict(
        conn.execute(text("SELECT codigo, en_piloto FROM modulos WHERE codigo IN ('SIA', 'FAR')")).all()
    )
    assert piloto == {"SIA": False, "FAR": True}
    perfil = conn.execute(
        text(
            "SELECT p.codigo FROM usuarios u JOIN perfiles p ON p.id = u.perfil_id WHERE u.id_login = 'operador1'"
        )
    ).scalar_one()
    assert perfil == "AUDITOR"
