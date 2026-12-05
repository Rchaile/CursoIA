"""Tests de `GET /catalogos/{tipo}` (T-19). Datos sintéticos; con base solo si AIMA_TEST_DATABASE_URL."""

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import registrar_manejadores
from app.modules.administracion.router import router
from app.modules.seguridad import deps
from app.modules.seguridad.schemas import UsuarioAutenticado

RAIZ_BACKEND = Path(__file__).resolve().parents[1]
URL = "/api/v1/catalogos"
PERFILES = ("OPERADOR", "SUPERVISOR", "REFERENTE", "ADMIN", "AUDITOR")


def _usuario(perfil: str) -> UsuarioAutenticado:
    return UsuarioAutenticado(uuid.uuid4(), "t19", "Usuario ficticio", perfil, perfil)


def _app(usuario: UsuarioAutenticado | None, sesion: Session | None = None) -> FastAPI:
    app = FastAPI()
    registrar_manejadores(app)
    app.include_router(router, prefix="/api/v1")
    if usuario is not None:
        app.dependency_overrides[deps.require_sesion] = lambda: usuario
    app.dependency_overrides[get_db] = lambda: sesion
    return app


def test_sin_sesion_401() -> None:
    assert TestClient(_app(None)).get(f"{URL}/canal").status_code == 401


def test_tipo_desconocido_404_en_espanol() -> None:
    r = TestClient(_app(_usuario("OPERADOR"))).get(f"{URL}/inexistente")
    assert r.status_code == 404
    assert r.json()["error"]["codigo"] == "NO_ENCONTRADO"
    assert "catálogo" in r.json()["error"]["mensaje"]


# ------------------------------------------------------------------ con base
@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get("AIMA_TEST_DATABASE_URL")
    if not url:
        pytest.skip("AIMA_TEST_DATABASE_URL no definida")
    if "test" not in (make_url(url).database or ""):
        pytest.skip("la base debe tener 'test' en el nombre")
    eng = create_engine(url, connect_args={"connect_timeout": 3})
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
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


@pytest.fixture
def sesion(engine: Engine) -> Iterator[Session]:
    with engine.connect() as c:
        trans = c.begin()
        s = Session(bind=c, join_transaction_mode="create_savepoint", autoflush=False)
        try:
            yield s
        finally:
            s.close()
            trans.rollback()


def _preparar(s: Session) -> None:
    c: Connection = s.connection()
    c.execute(text("DELETE FROM catalogos WHERE tipo = 'CANAL' AND codigo LIKE 'T19_%'"))
    for codigo, nombre, activo in (
        ("T19_B", "Zeta canal", True),
        ("T19_A", "Alfa canal", True),
        ("T19_X", "Baja", False),
    ):
        c.execute(
            text("INSERT INTO catalogos (tipo, codigo, nombre, activo) VALUES ('CANAL', :c, :n, :a)"),
            {"c": codigo, "n": nombre, "a": activo},
        )
    c.execute(text("DELETE FROM modulos WHERE codigo LIKE 'T19_%'"))
    c.execute(
        text(
            "INSERT INTO modulos (codigo, nombre, activo) VALUES ('T19_M', 'Modulo T19', true), ('T19_N', 'Modulo baja', false)"
        )
    )


@pytest.mark.parametrize("perfil", PERFILES)
def test_catalogo_canal_cualquier_perfil_activos_ordenados(sesion: Session, perfil: str) -> None:
    _preparar(sesion)
    r = TestClient(_app(_usuario(perfil), sesion)).get(f"{URL}/canal")
    assert r.status_code == 200
    items = r.json()
    assert all(set(i) == {"id", "codigo", "nombre"} for i in items)
    nombres = [i["nombre"] for i in items]
    assert nombres == sorted(nombres)
    codigos = [i["codigo"] for i in items]
    assert "T19_A" in codigos and "T19_B" in codigos and "T19_X" not in codigos
    assert codigos.index("T19_A") < codigos.index("T19_B")


def test_catalogo_modulo_solo_activos(sesion: Session) -> None:
    _preparar(sesion)
    r = TestClient(_app(_usuario("OPERADOR"), sesion)).get(f"{URL}/modulo")
    assert r.status_code == 200
    codigos = [i["codigo"] for i in r.json()]
    assert "T19_M" in codigos and "T19_N" not in codigos


@pytest.mark.parametrize("tipo", ["area", "marca", "area_nivel2"])
def test_otros_tipos_responden_lista(sesion: Session, tipo: str) -> None:
    r = TestClient(_app(_usuario("SUPERVISOR"), sesion)).get(f"{URL}/{tipo}")
    assert r.status_code == 200 and isinstance(r.json(), list)


def test_catalogo_tipo_documento_forma_basica(sesion: Session) -> None:
    c = sesion.connection()
    c.execute(text("DELETE FROM catalogos WHERE tipo = 'TIPO_DOCUMENTO' AND codigo LIKE 'T14_%'"))
    c.execute(
        text(
            "INSERT INTO catalogos (tipo, codigo, nombre, activo) VALUES "
            "('TIPO_DOCUMENTO', 'T14_A', 'Tipo activo', true), ('TIPO_DOCUMENTO', 'T14_X', 'Tipo baja', false)"
        )
    )
    r = TestClient(_app(_usuario("REFERENTE"), sesion)).get(f"{URL}/tipo_documento")
    assert r.status_code == 200
    assert all(set(i) == {"id", "codigo", "nombre"} for i in r.json())
    codigos = [i["codigo"] for i in r.json()]
    assert "T14_A" in codigos and "T14_X" not in codigos


def test_catalogo_seccion_con_modulo_id_solo_activas(sesion: Session) -> None:
    c = sesion.connection()
    c.execute(text("DELETE FROM modulos WHERE codigo = 'T14_M'"))
    mid = c.execute(
        text("INSERT INTO modulos (codigo, nombre, activo) VALUES ('T14_M', 'Modulo T14', true) RETURNING id")
    ).scalar_one()
    c.execute(
        text(
            "INSERT INTO secciones (modulo_id, nombre, activo) VALUES "
            "(:m, 'T14 Alfa', true), (:m, 'T14 Baja', false)"
        ),
        {"m": mid},
    )
    r = TestClient(_app(_usuario("OPERADOR"), sesion)).get(f"{URL}/seccion")
    assert r.status_code == 200
    mias = [i for i in r.json() if i["nombre"].startswith("T14 ")]
    assert [i["nombre"] for i in mias] == ["T14 Alfa"]
    assert set(mias[0]) == {"id", "codigo", "nombre", "modulo_id"}
    assert mias[0]["modulo_id"] == mid and mias[0]["codigo"] == str(mias[0]["id"])


def test_catalogo_seccion_sin_sesion_401() -> None:
    assert TestClient(_app(None)).get(f"{URL}/seccion").status_code == 401
