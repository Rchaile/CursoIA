"""`GET /versiones/{id}/original`: abrir el archivo original de una versión (RF-08, docs/05)."""

# ruff: noqa: F811  (fixtures importadas de test_documentacion)

import uuid
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.db import get_db
from app.core.errors import registrar_manejadores
from app.modules.documentacion import router as modulo_router
from app.modules.documentacion import service
from app.modules.seguridad import deps
from app.modules.seguridad.schemas import UsuarioAutenticado
from tests.test_documentacion import _crear_doc, _pdf_unico, conn, datos, engine, sesion  # noqa: F401


def _usuario(perfil: str) -> UsuarioAutenticado:
    return UsuarioAutenticado(uuid.uuid4(), f"{perfil.lower()}_t", "Persona ficticia", perfil, perfil.title())


def _cliente(perfil: str | None, sesion_db) -> TestClient:
    app = FastAPI()
    registrar_manejadores(app)
    app.include_router(modulo_router.router_lectura, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: sesion_db
    if perfil:
        app.dependency_overrides[deps.require_sesion] = lambda: _usuario(perfil)
    return TestClient(app, raise_server_exceptions=False)


def _url(version_id: uuid.UUID) -> str:
    return f"/api/v1/versiones/{version_id}/original"


def _fila(**campos) -> SimpleNamespace:
    base = {"titulo": "Manual", "numero": 2, "formato": "txt", "ruta_archivo": "a/b.txt"}
    fila = SimpleNamespace(**(base | campos))
    return SimpleNamespace(execute=lambda *_: SimpleNamespace(one_or_none=lambda: fila))


@pytest.fixture
def carpeta(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv("ARCHIVOS_DIR", str(tmp_path / "archivos"))
    (tmp_path / "archivos" / "a").mkdir(parents=True)
    return tmp_path / "archivos"


def test_sin_sesion_es_401(client):
    assert client.get(_url(uuid.uuid4())).status_code == 401


@pytest.mark.parametrize("perfil", ["ADMIN", "AUDITOR"])
def test_otros_perfiles_403_y_auditado(perfil, monkeypatch):
    auditados: list[str] = []
    monkeypatch.setattr(
        deps.service,
        "registrar_acceso_denegado",
        lambda s, usuario, *a, **k: auditados.append(usuario.perfil_codigo),
    )
    r = _cliente(perfil, None).get(_url(uuid.uuid4()))
    assert (r.status_code, r.json()["error"]["codigo"]) == (403, "SIN_PERMISO")
    assert auditados == [perfil]


@pytest.mark.parametrize("perfil", ["OPERADOR", "SUPERVISOR", "REFERENTE"])
def test_perfiles_habilitados_abren_el_archivo(perfil, carpeta):
    (carpeta / "a" / "b.txt").write_bytes("Guía ficticia".encode())
    r = _cliente(perfil, _fila()).get(_url(uuid.uuid4()))
    assert r.status_code == 200
    assert r.text == "Guía ficticia"
    assert r.headers["content-type"] == "text/plain; charset=utf-8"
    assert r.headers["content-disposition"] == "inline; filename*=utf-8''Manual%20v2.txt"
    assert r.headers["cache-control"] == "no-store"


def test_texto_cp1252_se_declara_con_su_codificacion(carpeta):
    (carpeta / "a" / "b.txt").write_bytes("Autorización".encode("cp1252"))
    r = _cliente("OPERADOR", _fila()).get(_url(uuid.uuid4()))
    assert r.headers["content-type"] == "text/plain; charset=windows-1252"
    assert r.text == "Autorización"


def test_csv_se_descarga_y_el_titulo_no_inyecta_cabeceras(carpeta):
    (carpeta / "a" / "b.csv").write_bytes(b"codigo;nombre\n")
    fila = _fila(titulo='../Plan"illa\r\nX-Otro: 1', formato="csv", ruta_archivo="a/b.csv")
    r = _cliente("REFERENTE", fila).get(_url(uuid.uuid4()))
    assert r.status_code == 200
    assert r.headers["content-disposition"].startswith("attachment; filename*=utf-8''")
    assert "x-otro" not in r.headers


@pytest.mark.parametrize(
    "ruta", ["a/no-existe.txt", "../secreto.txt", "a/../../secreto.txt", "/etc/passwd", "a/"]
)
def test_archivo_faltante_o_fuera_de_la_carpeta_es_404_sin_exponer_la_ruta(ruta, carpeta, caplog):
    (carpeta.parent / "secreto.txt").write_text("secreto")
    r = _cliente("OPERADOR", _fila(ruta_archivo=ruta)).get(_url(uuid.uuid4()))
    assert (r.status_code, r.json()["error"]["codigo"]) == (404, "ARCHIVO_NO_DISPONIBLE")
    assert ruta not in r.text
    assert ruta not in caplog.text


def test_id_invalido_es_422():
    assert _cliente("OPERADOR", None).get("/api/v1/versiones/no-es-uuid/original").status_code == 422


# ---------------------------------------------------------------------------- con base
def test_con_base_devuelve_la_version_pedida_aunque_este_archivada(
    conn,
    sesion,
    datos,
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("ARCHIVOS_DIR", str(tmp_path))
    doc_id = _crear_doc(sesion, datos)
    contenidos = [_pdf_unico(), _pdf_unico()]
    versiones = [
        service.cargar_version(
            sesion,
            documento_id=doc_id,
            nombre_archivo="manual.pdf",
            contenido=contenido,
            vigencia_desde=desde,
            vigencia_hasta=None,
            usuario_id=datos.usuario,
            archivos_dir=tmp_path,
        )
        for contenido, desde in zip(contenidos, [date(2025, 1, 1), date(2026, 1, 1)], strict=True)
    ]
    conn.execute(
        text("UPDATE documento_versiones SET estado = 'ARCHIVADA' WHERE id = :i"), {"i": versiones[0].id}
    )
    c = _cliente("OPERADOR", sesion)
    for version, contenido in zip(versiones, contenidos, strict=True):
        r = c.get(_url(version.id))
        assert r.status_code == 200
        assert r.content == contenido
        assert r.headers["content-type"] == "application/pdf"
        assert r.headers["content-disposition"].startswith("inline")
    assert c.get(_url(uuid.uuid4())).status_code == 404
