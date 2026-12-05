"""Tests del módulo documentación (T-12, HU-07, CP-08).

- Sin base: validación de archivo y vigencia, plan de vigencias (solapamiento, cierre automático),
  parseo del multipart, permisos (401 sin sesión, 403 con otro perfil), router montado y
  ARCHIVOS_DIR.
- Con base (`AIMA_TEST_DATABASE_URL`, nombre con "test"; si no, se saltean): alta de documento y
  versión, hash duplicado, solapamiento (incluido `vigencia_hasta` NULL), cierre automático,
  catálogo inexistente, rollback sin auditoría ni trabajo y traducción de 23P01 a 409.
  Cada test corre en una transacción externa que se revierte; la sesión usa SAVEPOINTs.
Todos los datos son ficticios.
"""

import hashlib
import os
import uuid
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import ConfigError, cargar_settings
from app.core.db import get_db
from app.core.errors import AppError, registrar_manejadores
from app.modules.auditoria.acciones import Accion
from app.modules.auditoria.models import Auditoria
from app.modules.documentacion import router as modulo_router
from app.modules.documentacion import service
from app.modules.documentacion.models import DocumentoVersion, EstadoVersion
from app.modules.documentacion.schemas import DocumentoCrear

VARIABLE_URL = "AIMA_TEST_DATABASE_URL"
RAIZ_BACKEND = Path(__file__).resolve().parents[1]

PDF = b"%PDF-1.4\n% documento ficticio de prueba\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 16
TXT = "Normativa ficticia de internación domiciliaria.\n".encode()
CSV = b"codigo;descripcion\nP01;Prestacion ficticia\n"


def _pdf_unico() -> bytes:
    return PDF + uuid.uuid4().hex.encode()


# ============================================================================ sin base
def test_acciones_de_documentacion_en_catalogo():
    assert {"DOCUMENTO_CREADO", "VERSION_CARGADA"} <= {a.value for a in Accion}


@pytest.mark.parametrize(
    ("nombre", "contenido", "esperado"),
    [
        ("manual.pdf", PDF, "pdf"),
        ("MANUAL.PDF", PDF, "pdf"),
        ("foto.jpg", JPG, "jpg"),
        ("foto.jpeg", JPG, "jpg"),
        ("escaneo.png", PNG, "png"),
        ("normativa.txt", TXT, "txt"),
        ("planilla.csv", CSV, "csv"),
    ],
)
def test_formatos_permitidos(nombre, contenido, esperado):
    assert service.detectar_formato(nombre, contenido) == esperado


@pytest.mark.parametrize("nombre", ["virus.exe", "macro.docx", "sin_extension", None, "manual.pdf.exe"])
def test_extension_no_permitida_es_422(nombre):
    with pytest.raises(AppError) as exc:
        service.detectar_formato(nombre, PDF)
    assert (exc.value.status_code, exc.value.codigo, exc.value.campo) == (
        422,
        "FORMATO_NO_PERMITIDO",
        "archivo",
    )


@pytest.mark.parametrize(
    ("nombre", "contenido"),
    [
        ("manual.pdf", PNG),  # extensión que no coincide con la firma
        ("escaneo.png", PDF),
        ("foto.jpg", TXT),
        ("normativa.txt", b"texto\x00binario"),
        ("planilla.csv", b"\xff\xfe\x00c\x00o"),  # UTF-16 (bytes nulos)
        ("planilla.csv", b"codigo;descripcion\x81\n"),  # ni UTF-8 ni cp1252 (control C1)
        ("normativa.txt", b"texto\x1b[31m con escape ANSI"),  # control C0
        ("normativa.txt", b"texto\x07binario"),
        ("normativa.txt", PDF),  # PDF renombrado a .txt
    ],
)
def test_contenido_que_no_coincide_es_422(nombre, contenido):
    with pytest.raises(AppError) as exc:
        service.detectar_formato(nombre, contenido)
    assert (exc.value.status_code, exc.value.codigo) == (422, "CONTENIDO_NO_COINCIDE")


@pytest.mark.parametrize(
    "contenido",
    [
        "Prestación;Código\nInternación domiciliaria;P01\n".encode("cp1252"),  # Excel en Windows
        "Resolución con comillas “tipográficas” y €\r\n".encode("cp1252"),
        "Texto UTF-8 con ñ y acentos\tcon tab\f\n".encode(),
        "\ufeffUTF-8 con BOM\n".encode(),
    ],
)
def test_texto_utf8_o_cp1252_se_acepta(contenido):
    assert service.detectar_formato("planilla.csv", contenido) == "csv"
    assert service.detectar_formato("normativa.txt", contenido) == "txt"


def test_archivo_vacio_es_422():
    with pytest.raises(AppError) as exc:
        service.detectar_formato("normativa.txt", b"")
    assert (exc.value.status_code, exc.value.codigo) == (422, "ARCHIVO_VACIO")


def test_archivo_mayor_a_20_mb_es_413():
    with pytest.raises(AppError) as exc:
        service.detectar_formato("manual.pdf", PDF + b"0" * service.TAMANO_MAX_BYTES)
    assert (exc.value.status_code, exc.value.codigo) == (413, "ARCHIVO_DEMASIADO_GRANDE")


def test_archivo_de_exactamente_20_mb_se_acepta():
    contenido = PDF + b"0" * (service.TAMANO_MAX_BYTES - len(PDF))
    assert service.detectar_formato("manual.pdf", contenido) == "pdf"


def test_vigencia_invertida_es_422():
    with pytest.raises(AppError) as exc:
        service.validar_vigencia(date(2026, 3, 1), date(2026, 2, 28))
    assert (exc.value.status_code, exc.value.codigo, exc.value.campo) == (
        422,
        "VIGENCIA_INVERTIDA",
        "vigencia_hasta",
    )
    service.validar_vigencia(date(2026, 3, 1), date(2026, 3, 1))  # un solo día es válido
    service.validar_vigencia(date(2026, 3, 1), None)


# ---------------------------------------------------------------------------- plan de vigencias
def _v(numero: int, desde: date, hasta: date | None) -> SimpleNamespace:
    return SimpleNamespace(id=uuid.uuid4(), numero=numero, vigencia_desde=desde, vigencia_hasta=hasta)


def _plan(existentes, desde, hasta):
    return service._planificar_vigencia(existentes, service._Rango(desde, hasta))


@pytest.mark.parametrize(
    ("desde", "hasta"),
    [
        (date(2025, 6, 1), date(2026, 6, 30)),  # cruza el final
        (date(2024, 6, 1), date(2025, 1, 1)),  # toca el primer día (rango inclusivo)
        (date(2025, 12, 31), None),  # toca el último día y queda abierta
        (date(2024, 1, 1), None),  # abierta que arranca antes y cubre todo
        (date(2025, 3, 1), date(2025, 3, 31)),  # contenida
    ],
)
def test_solapamiento_con_version_cerrada_es_409(desde, hasta):
    existentes = [_v(1, date(2025, 1, 1), date(2025, 12, 31))]
    with pytest.raises(AppError) as exc:
        _plan(existentes, desde, hasta)
    assert (exc.value.status_code, exc.value.codigo, exc.value.campo) == (
        409,
        "VIGENCIA_SOLAPADA",
        "vigencia_desde",
    )
    assert "versión 1" in exc.value.mensaje


def test_sin_solapamiento_contiguo_se_acepta():
    existentes = [_v(1, date(2025, 1, 1), date(2025, 12, 31))]
    assert _plan(existentes, date(2026, 1, 1), None) == (None, None)
    assert _plan(existentes, date(2024, 1, 1), date(2024, 12, 31)) == (None, None)


def test_nueva_abierta_cierra_la_version_abierta_anterior():
    anterior = _v(1, date(2025, 1, 1), None)
    a_cerrar, hasta = _plan([anterior], date(2026, 1, 1), None)
    assert a_cerrar is anterior
    assert hasta == date(2025, 12, 31)


def test_nueva_abierta_que_empieza_igual_o_antes_que_la_abierta_es_409():
    anterior = _v(1, date(2025, 1, 1), None)
    for desde in (date(2025, 1, 1), date(2024, 1, 1)):
        with pytest.raises(AppError) as exc:
            _plan([anterior], desde, None)
        assert exc.value.codigo == "VIGENCIA_SOLAPADA"


def test_nueva_con_hasta_explicito_no_cierra_la_abierta_y_es_409():
    # docs/04: el cierre automático aplica solo si la versión nueva no trae vigencia_hasta.
    anterior = _v(1, date(2025, 1, 1), None)
    with pytest.raises(AppError) as exc:
        _plan([anterior], date(2026, 1, 1), date(2026, 6, 30))
    assert "sin fecha de fin" in exc.value.mensaje


def test_cierre_automatico_no_evita_solapamiento_con_otras_versiones():
    existentes = [_v(1, date(2024, 1, 1), date(2024, 12, 31)), _v(2, date(2025, 1, 1), None)]
    a_cerrar, hasta = _plan(existentes, date(2026, 1, 1), None)
    assert (a_cerrar, hasta) == (existentes[1], date(2025, 12, 31))
    with pytest.raises(AppError):
        _plan(existentes, date(2024, 6, 1), None)


# ---------------------------------------------------------------------------- router sin base
def _app(overrides: bool) -> FastAPI:
    app = FastAPI()
    registrar_manejadores(app)
    app.include_router(modulo_router.router, prefix="/api/v1")
    if overrides:
        app.dependency_overrides[modulo_router.requerir_referente] = lambda: uuid.UUID(int=1)
    return app


def _pedidos_a_todos_los_endpoints(c: TestClient, headers: dict[str, str] | None = None) -> list:
    doc, version = uuid.uuid4(), uuid.uuid4()
    return [
        c.post(
            "/api/v1/documentos",
            json={"seccion_id": 1, "tipo_documento_id": 1, "titulo": "X"},
            headers=headers,
        ),
        c.get("/api/v1/documentos", headers=headers),
        c.get(f"/api/v1/documentos/{doc}/versiones", headers=headers),
        c.post(
            f"/api/v1/documentos/{doc}/versiones",
            files={"archivo": ("manual.pdf", PDF, "application/pdf")},
            data={"vigencia_desde": "2026-01-01"},
            headers=headers,
        ),
        c.post(f"/api/v1/versiones/{version}/baja", headers=headers),
    ]


def test_sin_sesion_responde_401_en_todos_los_endpoints():
    # T-08: require_perfil("REFERENTE") reemplazó al placeholder 403.
    with TestClient(_app(overrides=False), raise_server_exceptions=False) as c:
        respuestas = _pedidos_a_todos_los_endpoints(c)
    for r in respuestas:
        assert r.status_code == 401
        assert r.json()["error"]["codigo"] == "NO_AUTENTICADO"


def test_otro_perfil_responde_403_y_audita_acceso_denegado(monkeypatch):
    from app.modules.seguridad import deps
    from app.modules.seguridad.schemas import UsuarioAutenticado

    operador = UsuarioAutenticado(uuid.uuid4(), "operador_t", "Operador ficticio", "OPERADOR", "Operador")
    auditados: list[dict] = []
    monkeypatch.setattr(
        deps.service,
        "registrar_acceso_denegado",
        lambda session, usuario, perfiles, metodo, ruta, ip=None: auditados.append(
            {"perfil": usuario.perfil_codigo, "requerido": sorted(perfiles), "metodo": metodo}
        ),
    )
    app = _app(overrides=False)
    app.dependency_overrides[deps.require_sesion] = lambda: operador
    app.dependency_overrides[get_db] = lambda: None
    with TestClient(app, raise_server_exceptions=False) as c:
        respuestas = _pedidos_a_todos_los_endpoints(c, {"X-Requested-With": "XMLHttpRequest"})
    assert [r.status_code for r in respuestas] == [403] * 5
    assert all(r.json()["error"]["codigo"] == "SIN_PERMISO" for r in respuestas)
    assert len(auditados) == 5
    assert all(a["perfil"] == "OPERADOR" and a["requerido"] == ["REFERENTE"] for a in auditados)


def test_router_de_documentacion_montado_en_main_exige_sesion(client):
    r = client.post("/api/v1/documentos", json={"seccion_id": 1, "tipo_documento_id": 1, "titulo": "X"})
    assert r.status_code == 401
    assert client.get("/api/v1/documentos").status_code == 401
    assert client.post(f"/api/v1/versiones/{uuid.uuid4()}/baja").status_code == 401


@pytest.fixture
def cliente_sin_base(monkeypatch, tmp_path) -> Iterator[tuple[TestClient, list[dict]]]:
    """Router con permisos y base simulados: captura lo que llega al servicio."""
    llamadas: list[dict] = []

    def falso_cargar_version(session, **kwargs):
        llamadas.append(kwargs)
        return service.VersionCargada(
            id=uuid.uuid4(),
            documento_id=kwargs["documento_id"],
            numero=1,
            vigencia_desde=kwargs["vigencia_desde"],
            vigencia_hasta=kwargs["vigencia_hasta"],
            formato="pdf",
            hash_sha256="0" * 64,
            estado=EstadoVersion.CARGADA,
        )

    monkeypatch.setattr(service, "cargar_version", falso_cargar_version)
    monkeypatch.setenv("ARCHIVOS_DIR", str(tmp_path))
    app = _app(overrides=True)
    app.dependency_overrides[get_db] = lambda: None
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c, llamadas


def test_multipart_llega_completo_al_servicio(cliente_sin_base, tmp_path):
    c, llamadas = cliente_sin_base
    doc = uuid.uuid4()
    contenido = PDF + bytes(range(256)) + b"\r\n--x\r\n"
    r = c.post(
        f"/api/v1/documentos/{doc}/versiones",
        files={"archivo": ("manual.pdf", contenido, "application/pdf")},
        data={"vigencia_desde": "2026-01-01", "vigencia_hasta": "2026-06-30"},
    )
    assert r.status_code == 201, r.text
    assert "ruta_archivo" not in r.json()
    (llamada,) = llamadas
    assert llamada["contenido"] == contenido
    assert llamada["nombre_archivo"] == "manual.pdf"
    assert llamada["documento_id"] == doc
    assert (llamada["vigencia_desde"], llamada["vigencia_hasta"]) == (date(2026, 1, 1), date(2026, 6, 30))
    assert llamada["usuario_id"] == uuid.UUID(int=1)
    assert llamada["archivos_dir"] == tmp_path


@pytest.mark.parametrize(
    ("files", "data", "campo"),
    [
        (None, {"vigencia_desde": "2026-01-01"}, "archivo"),
        ({"archivo": ("manual.pdf", PDF, "application/pdf")}, {}, "vigencia_desde"),
        (
            {"archivo": ("manual.pdf", PDF, "application/pdf")},
            {"vigencia_desde": "01/01/2026"},
            "vigencia_desde",
        ),
        (
            {"archivo": ("manual.pdf", PDF, "application/pdf")},
            {"vigencia_desde": "2026-01-01", "vigencia_hasta": "2026-02-30"},
            "vigencia_hasta",
        ),
    ],
)
def test_formulario_incompleto_o_invalido_es_422(cliente_sin_base, files, data, campo):
    c, llamadas = cliente_sin_base
    if files is None:  # forzar multipart aunque no haya archivo
        files = {"otro": ("x.txt", b"x", "text/plain")}
    r = c.post(f"/api/v1/documentos/{uuid.uuid4()}/versiones", files=files, data=data)
    assert r.status_code == 422
    assert r.json()["error"]["campo"] == campo
    assert llamadas == []


def test_version_sin_multipart_es_422(cliente_sin_base):
    c, llamadas = cliente_sin_base
    r = c.post(f"/api/v1/documentos/{uuid.uuid4()}/versiones", json={"vigencia_desde": "2026-01-01"})
    assert r.status_code == 422
    assert llamadas == []


def test_cuerpo_mayor_al_tope_es_413_antes_de_parsear(cliente_sin_base):
    c, llamadas = cliente_sin_base
    grande = PDF + b"0" * (modulo_router.TAMANO_MAX_CUERPO + 1)
    r = c.post(
        f"/api/v1/documentos/{uuid.uuid4()}/versiones",
        files={"archivo": ("manual.pdf", grande, "application/pdf")},
        data={"vigencia_desde": "2026-01-01"},
    )
    assert r.status_code == 413
    assert r.json()["error"] == {
        "codigo": "ARCHIVO_DEMASIADO_GRANDE",
        "mensaje": modulo_router.MENSAJE_DEMASIADO_GRANDE,
        "campo": "archivo",
    }
    assert llamadas == []


def test_cuerpo_sin_content_length_tambien_se_corta(cliente_sin_base):
    # Transferencia "chunked": el tope se aplica contando los bloques recibidos.
    c, llamadas = cliente_sin_base
    limite = "x" * 70
    bloque = b"0" * (1024 * 1024)

    def cuerpo():
        yield f'--{limite}\r\nContent-Disposition: form-data; name="vigencia_desde"\r\n\r\n2026-01-01\r\n'.encode()
        yield (
            f'--{limite}\r\nContent-Disposition: form-data; name="archivo"; filename="manual.pdf"\r\n'
            "Content-Type: application/pdf\r\n\r\n"
        ).encode()
        yield PDF
        for _ in range(service.TAMANO_MAX_BYTES // len(bloque) + 2):
            yield bloque
        yield f"\r\n--{limite}--\r\n".encode()

    r = c.post(
        f"/api/v1/documentos/{uuid.uuid4()}/versiones",
        content=cuerpo(),
        headers={"Content-Type": f"multipart/form-data; boundary={limite}"},
    )
    assert r.status_code == 413
    assert llamadas == []


def test_archivo_apenas_mayor_a_20_mb_es_413_por_lectura_en_bloques(cliente_sin_base):
    # Entra en el tope del cuerpo (20 MB + 64 KB) pero no en el del archivo (20 MB).
    c, llamadas = cliente_sin_base
    contenido = PDF + b"0" * (service.TAMANO_MAX_BYTES + 1 - len(PDF))
    r = c.post(
        f"/api/v1/documentos/{uuid.uuid4()}/versiones",
        files={"archivo": ("manual.pdf", contenido, "application/pdf")},
        data={"vigencia_desde": "2026-01-01"},
    )
    assert r.status_code == 413
    assert r.json()["error"]["codigo"] == "ARCHIVO_DEMASIADO_GRANDE"
    assert llamadas == []


def test_crear_documento_valida_el_cuerpo(cliente_sin_base):
    c, _ = cliente_sin_base
    for cuerpo in (
        {"seccion_id": 1, "tipo_documento_id": 1, "titulo": "   "},
        {"seccion_id": 1, "tipo_documento_id": 1, "titulo": "x" * 201},
        {"seccion_id": 0, "tipo_documento_id": 1, "titulo": "Manual"},
        {"seccion_id": 1, "tipo_documento_id": 1, "titulo": "Manual", "extra": 1},
    ):
        assert c.post("/api/v1/documentos", json=cuerpo).status_code == 422


# ---------------------------------------------------------------------------- ARCHIVOS_DIR
def test_archivos_dir_relativo_o_dentro_del_repo_se_rechaza():
    for valor in ("datos/archivos", str(RAIZ_BACKEND / "archivos")):
        with pytest.raises(ConfigError) as exc:
            cargar_settings(archivos_dir=valor)
        assert "ARCHIVOS_DIR" in str(exc.value)


def test_archivos_dir_por_defecto_y_absoluto(tmp_path):
    assert cargar_settings().archivos_dir.as_posix() == "/data/archivos"
    assert cargar_settings(archivos_dir=str(tmp_path)).archivos_dir == tmp_path


# ============================================================================ con base
@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get(VARIABLE_URL)
    if not url:
        pytest.skip(f"{VARIABLE_URL} no definida: se omiten los tests de documentación con base")
    if "test" not in (make_url(url).database or ""):
        pytest.skip(f"{VARIABLE_URL} debe apuntar a una base de pruebas (nombre con 'test')")
    eng = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 — sin base disponible, se saltea
        eng.dispose()
        pytest.skip("La base de pruebas no responde: se omiten los tests de documentación con base")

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


@pytest.fixture
def sesion(conn: Connection) -> Iterator[Session]:
    s = Session(bind=conn, join_transaction_mode="create_savepoint", autoflush=False)
    try:
        yield s
    finally:
        s.close()


def _id_catalogo(conn: Connection, tipo: str, codigo: str) -> int:
    existente = conn.scalar(
        text("SELECT id FROM catalogos WHERE tipo = :t AND codigo = :c"), {"t": tipo, "c": codigo}
    )
    if existente is not None:
        conn.execute(text("UPDATE catalogos SET activo = true WHERE id = :id"), {"id": existente})
        return existente
    return conn.scalar(
        text("INSERT INTO catalogos (tipo, codigo, nombre) VALUES (:t, :c, :c) RETURNING id"),
        {"t": tipo, "c": codigo},
    )


def _usuario(conn: Connection) -> uuid.UUID:
    """Usuario ficticio real (`documentos.responsable_id` tiene FK a `usuarios`)."""
    perfil_id = conn.scalar(text("SELECT id FROM perfiles WHERE codigo = 'REFERENTE'"))
    if perfil_id is None:
        perfil_id = conn.scalar(
            text("INSERT INTO perfiles (codigo, nombre) VALUES ('REFERENTE', 'Referente') RETURNING id")
        )
    return conn.scalar(
        text(
            "INSERT INTO usuarios (id_login, nombre, perfil_id) VALUES (:l, 'Referente ficticio', :p) RETURNING id"
        ),
        {"l": f"t12_{uuid.uuid4().hex[:8]}", "p": perfil_id},
    )


@pytest.fixture
def datos(conn: Connection) -> SimpleNamespace:
    """Módulo, sección y tipos de documento ficticios (se revierten al final del test)."""
    modulo_id = conn.scalar(
        text("INSERT INTO modulos (codigo, nombre) VALUES (:c, 'Modulo de prueba') RETURNING id"),
        {"c": f"T12_{uuid.uuid4().hex[:6]}"},
    )
    seccion_id = conn.scalar(
        text("INSERT INTO secciones (modulo_id, nombre) VALUES (:m, 'Seccion de prueba') RETURNING id"),
        {"m": modulo_id},
    )
    seccion_inactiva = conn.scalar(
        text("INSERT INTO secciones (modulo_id, nombre, activo) VALUES (:m, 'Inactiva', false) RETURNING id"),
        {"m": modulo_id},
    )
    return SimpleNamespace(
        seccion_id=seccion_id,
        seccion_inactiva=seccion_inactiva,
        tipo_manual=_id_catalogo(conn, "TIPO_DOCUMENTO", "MANUAL_USUARIO"),
        tipo_canal=_id_catalogo(conn, "CANAL", "TELEFONO"),
        usuario=_usuario(conn),
    )


def _crear_doc(sesion: Session, datos: SimpleNamespace) -> uuid.UUID:
    doc = service.crear_documento(
        sesion,
        DocumentoCrear(
            seccion_id=datos.seccion_id, tipo_documento_id=datos.tipo_manual, titulo="Manual ficticio"
        ),
        datos.usuario,
    )
    return doc.id


def _cargar(sesion, datos, doc_id, tmp_path, desde, hasta=None, contenido=None, nombre="manual.pdf"):
    return service.cargar_version(
        sesion,
        documento_id=doc_id,
        nombre_archivo=nombre,
        contenido=contenido if contenido is not None else _pdf_unico(),
        vigencia_desde=desde,
        vigencia_hasta=hasta,
        usuario_id=datos.usuario,
        archivos_dir=tmp_path,
    )


def _auditorias(conn: Connection, usuario: uuid.UUID) -> list:
    return list(conn.execute(select(Auditoria).where(Auditoria.usuario_id == usuario).order_by(Auditoria.id)))


def _trabajos(conn: Connection, ref_id: uuid.UUID) -> list:
    return list(conn.execute(text("SELECT tipo, estado FROM trabajos WHERE ref_id = :r"), {"r": ref_id}))


def _versiones(conn: Connection, doc_id: uuid.UUID) -> int:
    return conn.scalar(
        select(func.count()).select_from(DocumentoVersion).where(DocumentoVersion.documento_id == doc_id)
    )


def test_caso_feliz_documento_version_archivo_trabajo_y_auditoria(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    contenido = _pdf_unico()
    v = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1), date(2025, 12, 31), contenido)

    assert (v.numero, v.formato, v.estado, v.version_cerrada_id) == (1, "pdf", EstadoVersion.CARGADA, None)
    assert v.hash_sha256 == hashlib.sha256(contenido).hexdigest()
    ruta = tmp_path / str(doc_id) / f"{v.id}.pdf"
    assert ruta.read_bytes() == contenido
    assert list((tmp_path / str(doc_id)).iterdir()) == [ruta]  # sin temporales
    fila = conn.execute(select(DocumentoVersion).where(DocumentoVersion.id == v.id)).one()
    assert fila.ruta_archivo == f"{doc_id}/{v.id}.pdf"  # relativa a ARCHIVOS_DIR
    assert service.ruta_absoluta(fila.ruta_archivo, tmp_path) == ruta
    assert fila.creado_por == datos.usuario
    responsable = conn.scalar(text("SELECT responsable_id FROM documentos WHERE id = :d"), {"d": doc_id})
    assert responsable == datos.usuario

    assert [(t.tipo, t.estado) for t in _trabajos(conn, v.id)] == [("INGESTA_DOCUMENTO", "PENDIENTE")]
    auditorias = _auditorias(conn, datos.usuario)
    assert [a.accion for a in auditorias] == ["DOCUMENTO_CREADO", "VERSION_CARGADA"]
    assert auditorias[0].entidad_id == str(doc_id)
    assert auditorias[0].valor_nuevo == {"codigo": "MANUAL_USUARIO"}
    assert auditorias[1].entidad_id == str(v.id)
    assert auditorias[1].valor_nuevo == {
        "recurso": [f"documento:{doc_id}"],
        "formato": "pdf",
        "numero_version": 1,
        "estado": "CARGADA",
    }

    v2 = _cargar(sesion, datos, doc_id, tmp_path, date(2026, 1, 1), nombre="normativa.txt", contenido=TXT)
    assert (v2.numero, v2.formato) == (2, "txt")


@pytest.mark.parametrize("campo", ["seccion_id", "tipo_documento_id"])
def test_catalogo_o_seccion_inexistente_es_422(conn, sesion, datos, campo):
    valores = {"seccion_id": datos.seccion_id, "tipo_documento_id": datos.tipo_manual, "titulo": "Manual"}
    valores[campo] = 32000
    with pytest.raises(AppError) as exc:
        service.crear_documento(sesion, DocumentoCrear(**valores), datos.usuario)
    assert (exc.value.status_code, exc.value.campo) == (422, campo)
    assert _auditorias(conn, datos.usuario) == []


def test_tipo_de_otro_catalogo_o_seccion_inactiva_es_422(conn, sesion, datos):
    for seccion, tipo, campo in (
        (datos.seccion_id, datos.tipo_canal, "tipo_documento_id"),
        (datos.seccion_inactiva, datos.tipo_manual, "seccion_id"),
    ):
        with pytest.raises(AppError) as exc:
            service.crear_documento(
                sesion,
                DocumentoCrear(seccion_id=seccion, tipo_documento_id=tipo, titulo="Manual"),
                datos.usuario,
            )
        assert (exc.value.status_code, exc.value.campo) == (422, campo)


def test_hash_duplicado_es_409_aun_en_otro_documento(conn, sesion, datos, tmp_path):
    doc_a, doc_b = _crear_doc(sesion, datos), _crear_doc(sesion, datos)
    contenido = _pdf_unico()
    _cargar(sesion, datos, doc_a, tmp_path, date(2025, 1, 1), contenido=contenido)
    with pytest.raises(AppError) as exc:
        _cargar(sesion, datos, doc_b, tmp_path, date(2025, 1, 1), contenido=contenido)
    assert (exc.value.status_code, exc.value.codigo) == (409, "ARCHIVO_DUPLICADO")
    assert _versiones(conn, doc_b) == 0
    assert not (tmp_path / str(doc_b)).exists()


def test_vigencias_solapadas_es_409(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1), date(2025, 12, 31))
    with pytest.raises(AppError) as exc:
        _cargar(sesion, datos, doc_id, tmp_path, date(2025, 6, 1), date(2026, 6, 30))
    assert (exc.value.status_code, exc.value.codigo) == (409, "VIGENCIA_SOLAPADA")
    assert _versiones(conn, doc_id) == 1


def test_hasta_null_cierra_la_anterior_en_la_misma_transaccion(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    v1 = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1))
    v2 = _cargar(sesion, datos, doc_id, tmp_path, date(2026, 1, 1))
    assert v2.version_cerrada_id == v1.id
    hasta_v1 = conn.scalar(select(DocumentoVersion.vigencia_hasta).where(DocumentoVersion.id == v1.id))
    assert hasta_v1 == date(2025, 12, 31)
    detalle = _auditorias(conn, datos.usuario)[-1].valor_nuevo
    assert detalle["recurso"] == [f"documento:{doc_id}", f"version_cerrada:{v1.id}"]


def test_hasta_null_que_solapa_es_409_y_no_cierra_nada(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    v1 = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1))
    for desde, hasta in (
        (date(2024, 1, 1), None),
        (date(2025, 1, 1), None),
        (date(2026, 1, 1), date(2026, 6, 1)),
    ):
        with pytest.raises(AppError) as exc:
            _cargar(sesion, datos, doc_id, tmp_path, desde, hasta)
        assert exc.value.codigo == "VIGENCIA_SOLAPADA"
    assert conn.scalar(select(DocumentoVersion.vigencia_hasta).where(DocumentoVersion.id == v1.id)) is None
    assert _versiones(conn, doc_id) == 1


def test_vigencia_invertida_y_documento_inexistente(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    with pytest.raises(AppError) as exc:
        _cargar(sesion, datos, doc_id, tmp_path, date(2026, 2, 1), date(2026, 1, 1))
    assert exc.value.status_code == 422
    with pytest.raises(AppError) as exc:
        _cargar(sesion, datos, uuid.uuid4(), tmp_path, date(2026, 1, 1))
    assert exc.value.status_code == 404
    assert _versiones(conn, doc_id) == 0


def test_rollback_no_deja_version_trabajo_auditoria_ni_archivo(conn, sesion, datos, tmp_path, monkeypatch):
    doc_id = _crear_doc(sesion, datos)
    auditorias_previas = len(_auditorias(conn, datos.usuario))

    def disco_lleno(destino: Path, contenido: bytes) -> None:
        raise OSError("disco lleno")

    monkeypatch.setattr(service, "_guardar_archivo", disco_lleno)
    with pytest.raises(AppError) as exc:
        _cargar(sesion, datos, doc_id, tmp_path, date(2026, 1, 1))
    assert (exc.value.status_code, exc.value.codigo) == (500, "ERROR_ALMACENAMIENTO")
    assert "disco" not in exc.value.mensaje
    assert _versiones(conn, doc_id) == 0
    assert len(_auditorias(conn, datos.usuario)) == auditorias_previas
    assert conn.scalar(text("SELECT count(*) FROM trabajos WHERE creado_por = :u"), {"u": datos.usuario}) == 0
    assert not (tmp_path / str(doc_id)).exists()


def test_exclude_de_respaldo_se_traduce_a_409_generico(conn, sesion, datos, tmp_path, monkeypatch):
    # Simula una carga concurrente que pasó la verificación previa: la base (EXCLUDE, 23P01) la frena.
    doc_id = _crear_doc(sesion, datos)
    _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1), date(2025, 12, 31))
    monkeypatch.setattr(service, "_planificar_vigencia", lambda existentes, nueva: (None, None))
    with pytest.raises(AppError) as exc:
        _cargar(sesion, datos, doc_id, tmp_path, date(2025, 6, 1), date(2025, 7, 1))
    assert (exc.value.status_code, exc.value.codigo) == (409, "CONFLICTO_CONCURRENTE")
    assert "23P01" not in exc.value.mensaje
    assert _versiones(conn, doc_id) == 1
    assert len(list((tmp_path / str(doc_id)).iterdir())) == 1  # el archivo del intento fallido se borró


def test_endpoints_con_base_y_permiso_simulado(conn, sesion, datos, tmp_path, monkeypatch):
    monkeypatch.setenv("ARCHIVOS_DIR", str(tmp_path))
    app = _app(overrides=False)
    app.dependency_overrides[modulo_router.requerir_referente] = lambda: datos.usuario
    app.dependency_overrides[get_db] = lambda: sesion
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.post(
            "/api/v1/documentos",
            json={"seccion_id": datos.seccion_id, "tipo_documento_id": datos.tipo_manual, "titulo": "Manual"},
        )
        assert r.status_code == 201, r.text
        doc_id = r.json()["id"]
        contenido = _pdf_unico()
        r = c.post(
            f"/api/v1/documentos/{doc_id}/versiones",
            files={"archivo": ("manual.pdf", contenido, "application/pdf")},
            data={"vigencia_desde": "2026-01-01"},
        )
        assert r.status_code == 201, r.text
        assert r.json()["estado"] == "CARGADA"
        r = c.post(
            f"/api/v1/documentos/{doc_id}/versiones",
            files={"archivo": ("manual.pdf", contenido, "application/pdf")},
            data={"vigencia_desde": "2027-01-01"},
        )
        assert r.status_code == 409
        assert r.json()["error"]["codigo"] == "ARCHIVO_DUPLICADO"
        r = c.post(
            f"/api/v1/documentos/{uuid.uuid4()}/versiones",
            files={"archivo": ("manual.pdf", _pdf_unico(), "application/pdf")},
            data={"vigencia_desde": "2026-01-01"},
        )
        assert r.status_code == 404


# ---------------------------------------------------------------------------- listados y baja (con base)
def test_listar_documentos_paginado_con_ultima_version(conn, sesion, datos, tmp_path):
    doc_a = _crear_doc(sesion, datos)
    doc_b = _crear_doc(sesion, datos)
    _cargar(sesion, datos, doc_a, tmp_path, date(2025, 1, 1))
    v2 = _cargar(sesion, datos, doc_a, tmp_path, date(2026, 1, 1))
    total = conn.scalar(text("SELECT count(*) FROM documentos"))

    pagina = service.listar_documentos(sesion, pagina=1, tamano=total)
    assert pagina.total == total
    por_id = {d.id: d for d in pagina.items}
    assert por_id[doc_a].cantidad_versiones == 2
    assert por_id[doc_a].ultima_version.id == v2.id
    assert por_id[doc_a].ultima_version.estado == EstadoVersion.CARGADA
    assert por_id[doc_b].cantidad_versiones == 0
    assert por_id[doc_b].ultima_version is None
    assert por_id[doc_a].seccion_nombre == "Seccion de prueba"
    assert por_id[doc_a].modulo_id is not None
    assert "ruta_archivo" not in pagina.model_dump_json()

    primera = service.listar_documentos(sesion, pagina=1, tamano=1)
    segunda = service.listar_documentos(sesion, pagina=2, tamano=1)
    assert len(primera.items) == len(segunda.items) == 1
    assert primera.items[0].id != segunda.items[0].id
    assert (primera.total, primera.pagina, primera.tamano) == (total, 1, 1)


def test_listar_versiones_y_documento_inexistente(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    v1 = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1), date(2025, 12, 31))
    v2 = _cargar(sesion, datos, doc_id, tmp_path, date(2026, 1, 1))
    versiones = service.listar_versiones(sesion, doc_id)
    assert [v.id for v in versiones] == [v2.id, v1.id]
    assert all("ruta_archivo" not in v.model_dump() for v in versiones)
    with pytest.raises(AppError) as exc:
        service.listar_versiones(sesion, uuid.uuid4())
    assert exc.value.status_code == 404


def _fragmento(conn: Connection, version_id: uuid.UUID) -> None:
    conn.execute(
        text("INSERT INTO fragmentos (version_id, orden, texto) VALUES (:v, 1, 'Texto ficticio')"),
        {"v": version_id},
    )


def test_baja_archiva_desactiva_fragmentos_y_audita(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    v = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1))
    conn.execute(text("UPDATE documento_versiones SET estado = 'INDEXADA' WHERE id = :id"), {"id": v.id})
    _fragmento(conn, v.id)
    _fragmento(conn, v.id)
    sesion.expire_all()

    resultado = service.dar_de_baja_version(sesion, v.id, datos.usuario)
    assert resultado.estado == EstadoVersion.ARCHIVADA
    assert resultado.vigencia_hasta is None  # la vigencia no se toca
    activos = conn.scalar(
        text("SELECT count(*) FROM fragmentos WHERE version_id = :v AND activo"), {"v": v.id}
    )
    assert activos == 0
    auditoria = _auditorias(conn, datos.usuario)[-1]
    assert (auditoria.accion, auditoria.entidad_id) == ("VERSION_DADA_DE_BAJA", str(v.id))
    assert auditoria.valor_nuevo == {
        "recurso": [f"documento:{doc_id}"],
        "estado_anterior": "INDEXADA",
        "estado_nuevo": "ARCHIVADA",
        "cantidad": 2,
    }


@pytest.mark.parametrize(
    ("estado", "codigo"), [("ARCHIVADA", "VERSION_YA_DADA_DE_BAJA"), ("PROCESANDO", "VERSION_EN_PROCESO")]
)
def test_baja_desde_estado_no_permitido_es_409_sin_auditoria(conn, sesion, datos, tmp_path, estado, codigo):
    doc_id = _crear_doc(sesion, datos)
    v = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1))
    conn.execute(text("UPDATE documento_versiones SET estado = :e WHERE id = :id"), {"e": estado, "id": v.id})
    sesion.expire_all()
    previas = len(_auditorias(conn, datos.usuario))
    with pytest.raises(AppError) as exc:
        service.dar_de_baja_version(sesion, v.id, datos.usuario)
    assert (exc.value.status_code, exc.value.codigo) == (409, codigo)
    assert len(_auditorias(conn, datos.usuario)) == previas


def test_baja_concurrente_es_409(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    v = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1))
    en_memoria = sesion.get(DocumentoVersion, v.id)  # referencia fuerte: queda en el identity map
    assert en_memoria.estado == EstadoVersion.CARGADA
    # Otro proceso (el worker) cambia el estado entre la lectura y el UPDATE.
    conn.execute(text("UPDATE documento_versiones SET estado = 'INDEXADA' WHERE id = :id"), {"id": v.id})
    with pytest.raises(AppError) as exc:
        service.dar_de_baja_version(sesion, v.id, datos.usuario)
    assert (exc.value.status_code, exc.value.codigo) == (409, "CONFLICTO_CONCURRENTE")
    estado = conn.scalar(text("SELECT estado::text FROM documento_versiones WHERE id = :id"), {"id": v.id})
    # El rollback del servicio también revierte el UPDATE simulado (misma conexión de test): solo se
    # verifica que la baja no quedó aplicada.
    assert estado != "ARCHIVADA"


def test_baja_de_version_inexistente_es_404(sesion, datos):
    with pytest.raises(AppError) as exc:
        service.dar_de_baja_version(sesion, uuid.uuid4(), datos.usuario)
    assert exc.value.status_code == 404


def test_listados_y_baja_por_http(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    v = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1))
    app = _app(overrides=False)
    app.dependency_overrides[modulo_router.requerir_referente] = lambda: datos.usuario
    app.dependency_overrides[get_db] = lambda: sesion
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/api/v1/documentos", params={"pagina": 1, "tamano": 100})
        assert r.status_code == 200
        assert {"items", "total", "pagina", "tamano"} == set(r.json())
        assert "ruta_archivo" not in r.text
        assert c.get("/api/v1/documentos", params={"tamano": 101}).status_code == 422
        r = c.get(f"/api/v1/documentos/{doc_id}/versiones")
        assert r.status_code == 200
        assert [x["id"] for x in r.json()] == [str(v.id)]
        assert "ruta_archivo" not in r.text
        assert c.get(f"/api/v1/documentos/{uuid.uuid4()}/versiones").status_code == 404
        r = c.post(f"/api/v1/versiones/{v.id}/baja")
        assert r.status_code == 200
        assert r.json()["estado"] == "ARCHIVADA"
        assert "ruta_archivo" not in r.text
        r = c.post(f"/api/v1/versiones/{v.id}/baja")
        assert r.status_code == 409
        assert r.json()["error"]["codigo"] == "VERSION_YA_DADA_DE_BAJA"


# ---------------------------------------------------------------------------- correcciones de QA/revisor
@pytest.mark.parametrize("ruta", ["/etc/passwd", "../fuera.pdf", "a/../../fuera.pdf"])
def test_ruta_absoluta_rechaza_rutas_que_salen_de_archivos_dir(ruta, tmp_path):
    with pytest.raises(ValueError):
        service.ruta_absoluta(ruta, tmp_path)


def test_ruta_absoluta_resuelve_contra_archivos_dir(tmp_path):
    doc, version = uuid.uuid4(), uuid.uuid4()
    assert service.ruta_absoluta(f"{doc}/{version}.pdf", tmp_path) == tmp_path / str(doc) / f"{version}.pdf"


def test_solapamiento_con_version_dada_de_baja_lo_dice_en_el_mensaje():
    archivada = _v(1, date(2025, 1, 1), date(2025, 12, 31))
    archivada.estado = EstadoVersion.ARCHIVADA
    with pytest.raises(AppError) as exc:
        _plan([archivada], date(2025, 6, 1), None)
    assert exc.value.codigo == "VIGENCIA_SOLAPADA"
    assert "versión 1 (dada de baja)" in exc.value.mensaje
    vigente = _v(2, date(2027, 1, 1), None)
    vigente.estado = EstadoVersion.INDEXADA
    with pytest.raises(AppError) as exc:
        _plan([vigente], date(2027, 6, 1), date(2027, 7, 1))
    assert "dada de baja" not in exc.value.mensaje


@pytest.mark.parametrize("pagina", [modulo_router.PAGINA_MAX + 1, 10**17, 0])
def test_pagina_fuera_de_rango_es_422(cliente_sin_base, pagina):
    c, _ = cliente_sin_base
    r = c.get("/api/v1/documentos", params={"pagina": pagina, "tamano": 100})
    assert r.status_code == 422
    assert r.json()["error"]["campo"] == "pagina"


def test_pagina_max_no_desborda_el_offset():
    assert (modulo_router.PAGINA_MAX - 1) * 100 <= 2**63 - 1


def test_version_archivada_sigue_ocupando_su_vigencia(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    v1 = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1), date(2025, 12, 31))
    service.dar_de_baja_version(sesion, v1.id, datos.usuario)
    with pytest.raises(AppError) as exc:
        _cargar(sesion, datos, doc_id, tmp_path, date(2025, 6, 1), date(2025, 8, 31))
    assert exc.value.codigo == "VIGENCIA_SOLAPADA"
    assert "(dada de baja)" in exc.value.mensaje
