"""QA de T-12 (documentación, HU-07, CP-08): huecos no cubiertos por `test_documentacion.py`.

- Rollback completo cuando falla la auditoría, el encolado o el commit (sin archivo, trabajo ni auditoría,
  y sin cerrar la versión anterior).
- Mismo archivo en dos documentos; bordes de vigencia (mismo día, hasta NULL, desde = hasta, contiguas).
- Extensión falsa y nombres con path traversal (el nombre original no se usa para la ruta).
- Baja en cada estado de `estado_version` y rollback de la baja.
- Paginación fuera de rango.
- Ninguna respuesta, auditoría ni log expone `ruta_archivo`, el nombre de archivo ni DNI/CUIL sintéticos.

Los tests con base necesitan `AIMA_TEST_DATABASE_URL` (nombre con "test"); si no, se saltean.
Todos los datos son ficticios.
"""

import hashlib
import json
import logging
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

from app.core.db import get_db
from app.core.errors import AppError, registrar_manejadores
from app.core.logging import JsonFormatter, RequestIdMiddleware
from app.modules.auditoria.models import Auditoria
from app.modules.documentacion import router as modulo_router
from app.modules.documentacion import service
from app.modules.documentacion.models import DocumentoVersion, EstadoVersion
from app.modules.documentacion.schemas import DocumentoCrear

VARIABLE_URL = "AIMA_TEST_DATABASE_URL"
RAIZ_BACKEND = Path(__file__).resolve().parents[1]

PDF = b"%PDF-1.4\n% documento ficticio de QA\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 16
EXE = b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 16
ZIP = b"PK\x03\x04" + b"\x00" * 16  # p. ej. un .docx renombrado
GIF = b"GIF89a" + b"\x00" * 16

# DNI/CUIL sintéticos de data/sinteticos (consultas.jsonl, README).
IDENTIFICADORES_SINTETICOS = (
    "30111222",
    "30.111.222",
    "32444555",
    "32.444.555",
    "35666777",
    "15566778",
    "20-30111222-5",
    "20-32444555-3",
    "27-35666777-3",
)
NOMBRE_CON_DNI = "afiliado_30111222_cuil_20-30111222-5.pdf"


def _pdf_unico() -> bytes:
    return PDF + uuid.uuid4().hex.encode()


def _txt_unico() -> bytes:
    return f"Normativa ficticia {uuid.uuid4().hex}\n".encode()


# ============================================================================ sin base
@pytest.mark.parametrize(
    ("nombre", "contenido"),
    [
        ("manual.pdf", EXE),  # ejecutable renombrado
        ("manual.pdf", ZIP),  # docx/zip renombrado
        ("foto.png", GIF),
        ("foto.jpg", PNG),
        ("foto.png", JPG),
        ("escaneo.jpeg", PDF),
        ("planilla.csv", PNG),
        ("planilla.csv", JPG),
        ("normativa.txt", EXE),
        ("normativa.txt", b"\x89PNG\r\n\x1a\n"),  # PNG sin bytes nulos: igual se rechaza por firma
    ],
)
def test_qa_extension_falsa_se_rechaza(nombre, contenido):
    with pytest.raises(AppError) as exc:
        service.detectar_formato(nombre, contenido)
    assert (exc.value.status_code, exc.value.codigo) == (422, "CONTENIDO_NO_COINCIDE")


@pytest.mark.parametrize(
    "nombre",
    ["manual.pdf ", "manual.", ".pdf", "manual.php", "manual.pdf.html", "manual.svg"],
)
def test_qa_extension_rara_o_fuera_de_lista_blanca(nombre):
    with pytest.raises(AppError) as exc:
        service.detectar_formato(nombre, PDF)
    assert exc.value.status_code == 422


@pytest.mark.parametrize(
    "nombre",
    [
        "../../etc/passwd.pdf",
        "..\\..\\windows\\system32\\evil.pdf",
        "/abs/fuera.pdf",
        "C:\\fuera\\manual.pdf",
        "a/../../b.pdf",
    ],
)
def test_qa_path_traversal_solo_aporta_la_extension(nombre):
    assert service.detectar_formato(nombre, PDF) == "pdf"


def test_qa_mensajes_de_error_de_archivo_no_repiten_el_nombre():
    for contenido in (b"", EXE):
        with pytest.raises(AppError) as exc:
            service.detectar_formato(NOMBRE_CON_DNI, contenido)
        assert "30111222" not in exc.value.mensaje
        assert NOMBRE_CON_DNI not in exc.value.mensaje


def _plan(existentes, desde, hasta):
    return service._planificar_vigencia(existentes, service._Rango(desde, hasta))


def _v(numero: int, desde: date, hasta: date | None) -> SimpleNamespace:
    return SimpleNamespace(id=uuid.uuid4(), numero=numero, vigencia_desde=desde, vigencia_hasta=hasta)


def test_qa_plan_abierta_desde_el_dia_siguiente_cierra_en_un_solo_dia():
    v1 = _v(1, date(2026, 3, 1), None)
    a_cerrar, hasta = _plan([v1], date(2026, 3, 2), None)
    assert (a_cerrar, hasta) == (v1, date(2026, 3, 1))  # v1 queda [01/03, 01/03]: válido


def test_qa_plan_rango_de_un_dia_pegado_a_otro_no_solapa_y_el_mismo_dia_si():
    v1 = _v(1, date(2026, 1, 1), date(2026, 1, 31))
    assert _plan([v1], date(2026, 2, 1), date(2026, 2, 1)) == (None, None)
    assert _plan([v1], date(2025, 12, 31), date(2025, 12, 31)) == (None, None)
    for dia in (date(2026, 1, 1), date(2026, 1, 31), date(2026, 1, 15)):
        with pytest.raises(AppError) as exc:
            _plan([v1], dia, dia)
        assert exc.value.codigo == "VIGENCIA_SOLAPADA"


def test_qa_plan_cerrada_anterior_a_una_abierta_se_acepta():
    # Carga retroactiva: período cerrado antes del inicio de la versión abierta.
    v1 = _v(1, date(2026, 1, 1), None)
    assert _plan([v1], date(2025, 1, 1), date(2025, 12, 31)) == (None, None)
    with pytest.raises(AppError):
        _plan([v1], date(2025, 1, 1), date(2026, 1, 1))  # toca el primer día de la abierta


# ---------------------------------------------------------------------------- paginación sin base
def _app_simulada(monkeypatch, tmp_path) -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    registrar_manejadores(app)
    app.include_router(modulo_router.router, prefix="/api/v1")
    app.dependency_overrides[modulo_router.requerir_referente] = lambda: uuid.UUID(int=1)
    monkeypatch.setenv("ARCHIVOS_DIR", str(tmp_path))
    return app


@pytest.mark.parametrize(
    "params",
    [
        {"pagina": 0},
        {"pagina": -1},
        {"tamano": 0},
        {"tamano": 101},
        {"pagina": "uno"},
        {"tamano": "1e3"},
    ],
)
def test_qa_paginacion_invalida_es_422_sin_tocar_la_base(monkeypatch, tmp_path, params):
    app = _app_simulada(monkeypatch, tmp_path)

    app.dependency_overrides[get_db] = lambda: None
    llamadas = []
    monkeypatch.setattr(service, "listar_documentos", lambda *a, **k: llamadas.append(a))
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/api/v1/documentos", params=params)
    assert r.status_code == 422
    assert r.json()["error"]["codigo"] == "DATOS_INVALIDOS"
    assert llamadas == []


# ============================================================================ con base
@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get(VARIABLE_URL)
    if not url:
        pytest.skip(f"{VARIABLE_URL} no definida: se omiten los tests de QA de documentación con base")
    if "test" not in (make_url(url).database or ""):
        pytest.skip(f"{VARIABLE_URL} debe apuntar a una base de pruebas (nombre con 'test')")
    eng = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    try:
        with eng.connect() as c:
            c.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 — sin base disponible, se saltea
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
def sesion(conn: Connection) -> Iterator[Session]:
    s = Session(bind=conn, join_transaction_mode="create_savepoint", autoflush=False)
    try:
        yield s
    finally:
        s.close()


def _id_tipo_manual(conn: Connection) -> int:
    existente = conn.scalar(
        text("SELECT id FROM catalogos WHERE tipo = 'TIPO_DOCUMENTO' AND codigo = 'MANUAL_USUARIO'")
    )
    if existente is not None:
        conn.execute(text("UPDATE catalogos SET activo = true WHERE id = :id"), {"id": existente})
        return existente
    return conn.scalar(
        text(
            "INSERT INTO catalogos (tipo, codigo, nombre) "
            "VALUES ('TIPO_DOCUMENTO', 'MANUAL_USUARIO', 'Manual') RETURNING id"
        )
    )


@pytest.fixture
def datos(conn: Connection) -> SimpleNamespace:
    modulo_id = conn.scalar(
        text("INSERT INTO modulos (codigo, nombre) VALUES (:c, 'Modulo QA') RETURNING id"),
        {"c": f"QA12_{uuid.uuid4().hex[:6]}"},
    )
    seccion_id = conn.scalar(
        text("INSERT INTO secciones (modulo_id, nombre) VALUES (:m, 'Seccion QA') RETURNING id"),
        {"m": modulo_id},
    )
    return SimpleNamespace(seccion_id=seccion_id, tipo_manual=_id_tipo_manual(conn), usuario=_usuario(conn))


def _usuario(conn: Connection) -> uuid.UUID:
    """Usuario ficticio real: `documentos.responsable_id` tiene FK a `usuarios`."""
    perfil_id = conn.scalar(text("SELECT id FROM perfiles WHERE codigo = 'REFERENTE'"))
    if perfil_id is None:
        perfil_id = conn.scalar(
            text("INSERT INTO perfiles (codigo, nombre) VALUES ('REFERENTE', 'Referente') RETURNING id")
        )
    return conn.scalar(
        text(
            "INSERT INTO usuarios (id_login, nombre, perfil_id) VALUES (:l, 'Referente QA', :p) RETURNING id"
        ),
        {"l": f"qa12_{uuid.uuid4().hex[:8]}", "p": perfil_id},
    )


def _crear_doc(sesion: Session, datos: SimpleNamespace, titulo: str = "Manual ficticio QA") -> uuid.UUID:
    return service.crear_documento(
        sesion,
        DocumentoCrear(seccion_id=datos.seccion_id, tipo_documento_id=datos.tipo_manual, titulo=titulo),
        datos.usuario,
    ).id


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


def _n_trabajos(conn: Connection, usuario: uuid.UUID) -> int:
    return conn.scalar(text("SELECT count(*) FROM trabajos WHERE creado_por = :u"), {"u": usuario})


def _n_versiones(conn: Connection, doc_id: uuid.UUID) -> int:
    return conn.scalar(
        select(func.count()).select_from(DocumentoVersion).where(DocumentoVersion.documento_id == doc_id)
    )


def _hasta(conn: Connection, version_id: uuid.UUID) -> date | None:
    return conn.scalar(select(DocumentoVersion.vigencia_hasta).where(DocumentoVersion.id == version_id))


def _estado(conn: Connection, version_id: uuid.UUID) -> str:
    return conn.scalar(text("SELECT estado::text FROM documento_versiones WHERE id = :i"), {"i": version_id})


def _archivos(raiz: Path) -> list[Path]:
    return sorted(p for p in raiz.rglob("*") if p.is_file())


# ---------------------------------------------------------------------------- rollback completo
@pytest.mark.parametrize("punto", ["auditoria", "encolado", "commit"])
def test_qa_rollback_completo_sin_archivo_trabajo_auditoria_ni_cierre(
    conn, sesion, datos, tmp_path, monkeypatch, punto
):
    """Falla en cada paso posterior al INSERT: nada debe quedar, ni siquiera el cierre de la anterior."""
    doc_id = _crear_doc(sesion, datos)
    v1 = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1))
    archivos_previos = _archivos(tmp_path)
    auditorias_previas = len(_auditorias(conn, datos.usuario))
    trabajos_previos = _n_trabajos(conn, datos.usuario)

    class Falla(Exception):
        pass

    def fallar(*_a, **_k):
        raise Falla("falla simulada")

    if punto == "auditoria":
        monkeypatch.setattr(service, "registrar", fallar)
    elif punto == "encolado":
        monkeypatch.setattr(service, "_encolar_ingesta", fallar)
    else:
        monkeypatch.setattr(sesion, "commit", fallar)

    with pytest.raises(Falla):
        _cargar(sesion, datos, doc_id, tmp_path, date(2026, 1, 1))  # cerraría v1 si prosperara

    assert _n_versiones(conn, doc_id) == 1
    assert _hasta(conn, v1.id) is None  # el cierre automático también se revirtió
    assert len(_auditorias(conn, datos.usuario)) == auditorias_previas
    assert _n_trabajos(conn, datos.usuario) == trabajos_previos
    assert _archivos(tmp_path) == archivos_previos  # ni el archivo final ni el .tmp


def test_qa_rechazos_previos_al_insert_no_escriben_en_disco(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1), date(2025, 12, 31))
    previos = _archivos(tmp_path)
    auditorias = len(_auditorias(conn, datos.usuario))
    casos = [
        dict(desde=date(2025, 6, 1), hasta=None),  # solapa
        dict(desde=date(2026, 1, 1), hasta=None, nombre="x.exe"),  # formato
        dict(desde=date(2026, 1, 1), hasta=None, contenido=EXE),  # firma
        dict(desde=date(2026, 2, 1), hasta=date(2026, 1, 1)),  # invertida
    ]
    for caso in casos:
        with pytest.raises(AppError):
            _cargar(sesion, datos, doc_id, tmp_path, **caso)
    assert _archivos(tmp_path) == previos
    assert len(_auditorias(conn, datos.usuario)) == auditorias
    assert _n_versiones(conn, doc_id) == 1


def test_qa_documento_inactivo_es_409_sin_efectos(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    sesion.execute(text("UPDATE documentos SET activo = false WHERE id = :i"), {"i": doc_id})
    sesion.commit()
    with pytest.raises(AppError) as exc:
        _cargar(sesion, datos, doc_id, tmp_path, date(2026, 1, 1))
    assert (exc.value.status_code, exc.value.codigo) == (409, "DOCUMENTO_INACTIVO")
    assert _archivos(tmp_path) == []
    assert _n_trabajos(conn, datos.usuario) == 0


# ---------------------------------------------------------------------------- mismo archivo, dos documentos
def test_qa_mismo_archivo_en_dos_documentos_con_nombre_y_extension_distintos(conn, sesion, datos, tmp_path):
    """El hash es del contenido: cambiar el nombre o el documento no evita el 409."""
    doc_a, doc_b = _crear_doc(sesion, datos), _crear_doc(sesion, datos)
    contenido = _txt_unico()
    _cargar(sesion, datos, doc_a, tmp_path, date(2025, 1, 1), contenido=contenido, nombre="a.txt")
    auditorias = len(_auditorias(conn, datos.usuario))
    with pytest.raises(AppError) as exc:
        _cargar(sesion, datos, doc_b, tmp_path, date(2030, 1, 1), contenido=contenido, nombre="otro.csv")
    assert (exc.value.status_code, exc.value.codigo, exc.value.campo) == (409, "ARCHIVO_DUPLICADO", "archivo")
    assert _n_versiones(conn, doc_b) == 0
    assert len(_auditorias(conn, datos.usuario)) == auditorias
    assert not (tmp_path / str(doc_b)).exists()


def test_qa_archivo_de_version_archivada_sigue_siendo_duplicado(conn, sesion, datos, tmp_path):
    # docs/04 desvío "a": UNIQUE global, aun si la versión previa está ARCHIVADA.
    doc_id = _crear_doc(sesion, datos)
    contenido = _pdf_unico()
    v = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1), date(2025, 12, 31), contenido)
    service.dar_de_baja_version(sesion, v.id, datos.usuario)
    with pytest.raises(AppError) as exc:
        _cargar(sesion, datos, _crear_doc(sesion, datos), tmp_path, date(2025, 1, 1), contenido=contenido)
    assert exc.value.codigo == "ARCHIVO_DUPLICADO"


def test_qa_un_byte_distinto_no_es_duplicado(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    base = _pdf_unico()
    v1 = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1), date(2025, 12, 31), base)
    v2 = _cargar(sesion, datos, doc_id, tmp_path, date(2026, 1, 1), None, base + b" ")
    assert v1.hash_sha256 == hashlib.sha256(base).hexdigest() != v2.hash_sha256


# ---------------------------------------------------------------------------- bordes de vigencia
def test_qa_desde_igual_a_hasta_se_acepta_y_bloquea_ese_dia(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    dia = date(2028, 2, 29)  # año bisiesto
    v = _cargar(sesion, datos, doc_id, tmp_path, dia, dia)
    assert (v.vigencia_desde, v.vigencia_hasta) == (dia, dia)
    with pytest.raises(AppError) as exc:
        _cargar(sesion, datos, doc_id, tmp_path, dia, dia)
    assert exc.value.codigo == "VIGENCIA_SOLAPADA"
    _cargar(sesion, datos, doc_id, tmp_path, date(2028, 2, 28), date(2028, 2, 28))  # día anterior
    _cargar(sesion, datos, doc_id, tmp_path, date(2028, 3, 1), None)  # día siguiente, abierta
    assert _n_versiones(conn, doc_id) == 3


def test_qa_abierta_desde_el_dia_siguiente_deja_la_anterior_de_un_dia(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    v1 = _cargar(sesion, datos, doc_id, tmp_path, date(2026, 3, 1))
    v2 = _cargar(sesion, datos, doc_id, tmp_path, date(2026, 3, 2))
    assert v2.version_cerrada_id == v1.id
    assert _hasta(conn, v1.id) == date(2026, 3, 1)  # desde = hasta: respeta el CHECK


def test_qa_abierta_el_mismo_dia_que_la_abierta_es_409(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    v1 = _cargar(sesion, datos, doc_id, tmp_path, date(2026, 3, 1))
    with pytest.raises(AppError) as exc:
        _cargar(sesion, datos, doc_id, tmp_path, date(2026, 3, 1))
    assert exc.value.codigo == "VIGENCIA_SOLAPADA"
    assert _hasta(conn, v1.id) is None


def test_qa_cadena_de_tres_abiertas_cierra_siempre_la_ultima(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    v1 = _cargar(sesion, datos, doc_id, tmp_path, date(2024, 1, 1))
    v2 = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1))
    v3 = _cargar(sesion, datos, doc_id, tmp_path, date(2026, 1, 1))
    assert (v2.version_cerrada_id, v3.version_cerrada_id) == (v1.id, v2.id)
    assert _hasta(conn, v1.id) == date(2024, 12, 31)
    assert _hasta(conn, v2.id) == date(2025, 12, 31)
    assert _hasta(conn, v3.id) is None


def test_qa_retroactiva_cerrada_antes_de_la_abierta_no_la_modifica(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    v1 = _cargar(sesion, datos, doc_id, tmp_path, date(2026, 1, 1))
    v0 = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1), date(2025, 12, 31))
    assert v0.version_cerrada_id is None
    assert v0.numero == 2  # el número es de carga, no cronológico
    assert _hasta(conn, v1.id) is None


def test_qa_retroactiva_abierta_antes_de_la_abierta_es_409(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    _cargar(sesion, datos, doc_id, tmp_path, date(2026, 1, 1))
    with pytest.raises(AppError) as exc:
        _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1))
    assert exc.value.codigo == "VIGENCIA_SOLAPADA"


def test_qa_mensaje_de_solapamiento_no_expone_datos_internos(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    _cargar(sesion, datos, doc_id, tmp_path, date(2026, 1, 1), nombre=NOMBRE_CON_DNI)
    with pytest.raises(AppError) as exc:
        _cargar(sesion, datos, doc_id, tmp_path, date(2026, 1, 1), nombre=NOMBRE_CON_DNI)
    assert str(tmp_path) not in exc.value.mensaje
    assert "30111222" not in exc.value.mensaje


# ---------------------------------------------------------------------------- path traversal
@pytest.mark.parametrize(
    "nombre",
    [
        "../../fuera.pdf",
        "..\\..\\fuera.pdf",
        "/tmp/fuera.pdf",
        "C:\\Windows\\fuera.pdf",
        "sub/../../../fuera.pdf",
        NOMBRE_CON_DNI,
    ],
    ids=[
        "traversal_posix",
        "traversal_windows",
        "absoluta_posix",
        "absoluta_windows",
        "traversal_mixto",
        "con_dni",
    ],
)
def test_qa_nombre_original_no_se_usa_en_la_ruta(conn, sesion, datos, tmp_path, nombre):
    raiz = tmp_path / "archivos"
    raiz.mkdir()
    doc_id = _crear_doc(sesion, datos)
    v = _cargar(sesion, datos, doc_id, raiz, date(2026, 1, 1), nombre=nombre)
    esperado = raiz / str(doc_id) / f"{v.id}.pdf"
    assert _archivos(tmp_path) == [esperado]  # nada fuera de ARCHIVOS_DIR/{doc}/
    ruta = conn.scalar(select(DocumentoVersion.ruta_archivo).where(DocumentoVersion.id == v.id))
    assert ruta == f"{doc_id}/{v.id}.pdf"  # relativa a ARCHIVOS_DIR
    assert service.ruta_absoluta(ruta, raiz) == esperado
    assert "fuera" not in ruta and "30111222" not in ruta and ".." not in ruta


def test_qa_path_traversal_por_http_multipart(conn, sesion, datos, tmp_path, monkeypatch):
    raiz = tmp_path / "archivos"
    raiz.mkdir()
    app = _app_simulada(monkeypatch, raiz)
    app.dependency_overrides[modulo_router.requerir_referente] = lambda: datos.usuario
    app.dependency_overrides[get_db] = lambda: sesion
    doc_id = _crear_doc(sesion, datos)
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.post(
            f"/api/v1/documentos/{doc_id}/versiones",
            files={"archivo": ("../../../fuera.pdf", _pdf_unico(), "application/pdf")},
            data={"vigencia_desde": "2026-01-01"},
        )
    assert r.status_code == 201, r.text
    assert _archivos(tmp_path) == [raiz / str(doc_id) / f"{r.json()['id']}.pdf"]
    assert "fuera" not in r.text


# ---------------------------------------------------------------------------- baja en cada estado
def _forzar_estado(sesion: Session, version_id: uuid.UUID, estado: str) -> None:
    # Por la sesión y con commit: si no, el rollback del servicio (SAVEPOINT) lo desharía.
    sesion.execute(
        text("UPDATE documento_versiones SET estado = CAST(:e AS estado_version) WHERE id = :i"),
        {"e": estado, "i": version_id},
    )
    sesion.commit()


ESPERADO_BAJA = {
    "CARGADA": (200, None),
    "INDEXADA": (200, None),
    "PARA_REVISION": (200, None),
    "VIGENCIA_CERRADA": (200, None),
    "PROCESANDO": (409, "VERSION_EN_PROCESO"),
    "ARCHIVADA": (409, "VERSION_YA_DADA_DE_BAJA"),
}


def test_qa_tabla_de_baja_cubre_todos_los_estados_del_enum():
    assert set(ESPERADO_BAJA) == {e.value for e in EstadoVersion}
    assert set(service.TRANSICIONES_VERSION) == set(EstadoVersion)


@pytest.mark.parametrize("estado", list(ESPERADO_BAJA))
def test_qa_baja_en_cada_estado(conn, sesion, datos, tmp_path, estado):
    doc_id = _crear_doc(sesion, datos)
    v = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1), date(2025, 12, 31))
    _forzar_estado(sesion, v.id, estado)
    auditorias = len(_auditorias(conn, datos.usuario))
    status, codigo = ESPERADO_BAJA[estado]
    if status == 200:
        r = service.dar_de_baja_version(sesion, v.id, datos.usuario)
        assert r.estado == EstadoVersion.ARCHIVADA
        assert _estado(conn, v.id) == "ARCHIVADA"
        ultima = _auditorias(conn, datos.usuario)[-1]
        assert ultima.accion == "VERSION_DADA_DE_BAJA"
        assert ultima.valor_nuevo["estado_anterior"] == estado
        assert len(_auditorias(conn, datos.usuario)) == auditorias + 1
        # La vigencia no se toca: el historial conserva qué rigió y cuándo (HU-08).
        assert _hasta(conn, v.id) == date(2025, 12, 31)
    else:
        with pytest.raises(AppError) as exc:
            service.dar_de_baja_version(sesion, v.id, datos.usuario)
        assert (exc.value.status_code, exc.value.codigo) == (status, codigo)
        assert _estado(conn, v.id) == estado
        assert len(_auditorias(conn, datos.usuario)) == auditorias
    assert (tmp_path / str(doc_id) / f"{v.id}.pdf").exists()  # la baja no borra el original


def test_qa_baja_con_falla_de_auditoria_revierte_estado_y_fragmentos(
    conn, sesion, datos, tmp_path, monkeypatch
):
    doc_id = _crear_doc(sesion, datos)
    v = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1))
    sesion.execute(
        text("INSERT INTO fragmentos (version_id, orden, texto) VALUES (:v, 1, 'Fragmento ficticio')"),
        {"v": v.id},
    )
    _forzar_estado(sesion, v.id, "INDEXADA")

    def fallar(*_a, **_k):
        raise RuntimeError("auditoría caída")

    monkeypatch.setattr(service, "registrar", fallar)
    with pytest.raises(RuntimeError):
        service.dar_de_baja_version(sesion, v.id, datos.usuario)
    assert _estado(conn, v.id) == "INDEXADA"
    activos = conn.scalar(text("SELECT bool_and(activo) FROM fragmentos WHERE version_id = :v"), {"v": v.id})
    assert activos is True


# ---------------------------------------------------------------------------- paginación fuera de rango
def test_qa_pagina_mas_alla_del_total_devuelve_vacia(conn, sesion, datos, tmp_path):
    _crear_doc(sesion, datos)
    total = conn.scalar(text("SELECT count(*) FROM documentos"))
    pagina = service.listar_documentos(sesion, pagina=total + 5, tamano=1)
    assert (pagina.items, pagina.total, pagina.pagina, pagina.tamano) == ([], total, total + 5, 1)


def test_qa_pagina_en_el_tope_no_desborda_y_mas_alla_es_422(conn, sesion, datos, tmp_path, monkeypatch):
    """(pagina-1)*tamano tiene que entrar en el BIGINT del OFFSET: en el tope 200 vacío, después 422."""
    app = _app_simulada(monkeypatch, tmp_path)
    app.dependency_overrides[get_db] = lambda: sesion
    tope = modulo_router.PAGINA_MAX
    with TestClient(app, raise_server_exceptions=False) as c:
        for pagina in (10**12, tope):
            r = c.get("/api/v1/documentos", params={"pagina": pagina, "tamano": 100})
            assert r.status_code == 200, r.text
            assert r.json()["items"] == []
        for pagina in (tope + 1, 10**17, 10**30):
            r = c.get("/api/v1/documentos", params={"pagina": pagina, "tamano": 100})
            assert r.status_code == 422, r.text
            assert r.json()["error"] == {
                "codigo": "DATOS_INVALIDOS",
                "mensaje": "El campo 'pagina' no es válido.",
                "campo": "pagina",
            }


# ---------------------------------------------------------------------------- nada sensible expuesto
def test_qa_respuestas_auditoria_y_logs_sin_ruta_nombre_ni_dni(
    conn, sesion, datos, tmp_path, monkeypatch, capsys
):
    raiz = tmp_path / "archivos_qa_secretos"
    raiz.mkdir()
    app = _app_simulada(monkeypatch, raiz)
    app.dependency_overrides[modulo_router.requerir_referente] = lambda: datos.usuario
    app.dependency_overrides[get_db] = lambda: sesion

    registros: list[str] = []

    class Captura(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            registros.append(JsonFormatter().format(record))

    handler = Captura(level=logging.DEBUG)
    raiz_log = logging.getLogger()
    nivel_previo = raiz_log.level
    raiz_log.addHandler(handler)
    raiz_log.setLevel(logging.INFO)  # nivel de producción
    cuerpos: list[str] = []
    try:
        with TestClient(app, raise_server_exceptions=False) as c:
            r = c.post(
                "/api/v1/documentos",
                json={
                    "seccion_id": datos.seccion_id,
                    "tipo_documento_id": datos.tipo_manual,
                    "titulo": "Manual",
                },
            )
            assert r.status_code == 201
            cuerpos.append(r.text)
            doc_id = r.json()["id"]
            contenido = _pdf_unico()
            for archivo, vigencia in (
                ((NOMBRE_CON_DNI, contenido, "application/pdf"), "2026-01-01"),  # 201
                ((NOMBRE_CON_DNI, contenido, "application/pdf"), "2027-01-01"),  # 409 duplicado
                ((NOMBRE_CON_DNI, _pdf_unico(), "application/pdf"), "2026-01-01"),  # 409 solapada
                ((NOMBRE_CON_DNI, EXE, "application/pdf"), "2028-01-01"),  # 422 firma
                (
                    (NOMBRE_CON_DNI.replace(".pdf", ".exe"), EXE, "application/octet-stream"),
                    "2028-01-01",
                ),  # 422
            ):
                r = c.post(
                    f"/api/v1/documentos/{doc_id}/versiones",
                    files={"archivo": archivo},
                    data={"vigencia_desde": vigencia},
                )
                cuerpos.append(r.text)
            assert [json.loads(x).get("estado") for x in cuerpos[1:2]] == ["CARGADA"]
            version_id = json.loads(cuerpos[1])["id"]
            cuerpos.append(c.get("/api/v1/documentos", params={"tamano": 100}).text)
            cuerpos.append(c.get(f"/api/v1/documentos/{doc_id}/versiones").text)
            cuerpos.append(c.post(f"/api/v1/versiones/{version_id}/baja").text)
            cuerpos.append(c.post(f"/api/v1/versiones/{version_id}/baja").text)
    finally:
        raiz_log.removeHandler(handler)
        raiz_log.setLevel(nivel_previo)

    salida = capsys.readouterr()
    detalle_auditoria = [
        json.dumps(a.valor_nuevo, ensure_ascii=False) + str(a.entidad_id)
        for a in _auditorias(conn, datos.usuario)
    ]
    todo = "\n".join(cuerpos + registros + detalle_auditoria + [salida.out, salida.err])
    assert registros, "el middleware debería haber emitido al menos el log de acceso"
    relativa = f"{doc_id}/{version_id}"
    for prohibido in (
        "ruta_archivo",
        str(raiz),
        "archivos_qa_secretos",
        NOMBRE_CON_DNI,
        "afiliado_",
        relativa,
    ):
        assert prohibido not in todo, prohibido
    for dni in IDENTIFICADORES_SINTETICOS:
        assert dni not in todo, dni


# ============================================================================ vuelta de corrección T-12
# ---------------------------------------------------------------------------- texto cp1252 y controles
@pytest.mark.parametrize(
    ("nombre", "contenido"),
    [
        ("planilla.csv", "código;descripción\nP01;Prestación año ñandú\n".encode("cp1252")),
        ("normativa.txt", "Resolución “ficticia” – vigencia €\n".encode("cp1252")),
        ("normativa.txt", "Tab\tsalto\r\nform\x0cfeed\n".encode()),
        ("planilla.csv", "\ufeffcodigo;desc\nP01;Prestación\n".encode()),  # UTF-8 con BOM (Excel)
    ],
    ids=["csv_cp1252", "txt_cp1252_comillas_euro", "txt_tab_crlf_ff", "csv_utf8_bom"],
)
def test_qa_texto_cp1252_o_utf8_se_acepta(nombre, contenido):
    assert service.detectar_formato(nombre, contenido) == nombre.rsplit(".", 1)[1]


@pytest.mark.parametrize(
    "contenido",
    [
        b"texto\x00nulo",
        b"texto\x01soh",
        b"texto\x08bs",
        b"texto\x0bvt",
        b"texto\x1bescape",
        b"texto\x1fus",
        b"texto\x7fdel",
        b"texto\x81c1",  # C1 crudo: no existe en cp1252 ni es UTF-8 válido
        b"texto\x8dc1",
        b"texto\x8fc1",
        b"texto\x90c1",
        b"texto\x9dc1",
    ],
    ids=["nul", "soh", "bs", "vt", "esc", "us", "del", "c1_81", "c1_8d", "c1_8f", "c1_90", "c1_9d"],
)
@pytest.mark.parametrize("nombre", ["normativa.txt", "planilla.csv"])
def test_qa_controles_c0_c1_se_rechazan(nombre, contenido):
    with pytest.raises(AppError) as exc:
        service.detectar_formato(nombre, contenido)
    assert (exc.value.status_code, exc.value.codigo) == (422, "CONTENIDO_NO_COINCIDE")


@pytest.mark.parametrize(
    "caracter", ["\x80", "\x85", "\x9b", "\x9f"], ids=["u0080", "u0085_nel", "u009b_csi", "u009f"]
)
def test_qa_controles_c1_codificados_en_utf8_se_rechazan(caracter):
    # U+0080..U+009F en UTF-8 (\xc2\x80..\xc2\x9f) son controles C1: no son texto.
    with pytest.raises(AppError) as exc:
        service.detectar_formato("normativa.txt", f"texto{caracter}control".encode())
    assert exc.value.codigo == "CONTENIDO_NO_COINCIDE"


# ---------------------------------------------------------------------------- ruta_absoluta
@pytest.mark.parametrize(
    "ruta",
    [
        "../fuera.pdf",
        "a/../../fuera.pdf",
        "a/../b.pdf",
        "/etc/passwd",
        "C:/Windows/x.pdf",
        "\\\\srv\\share\\x.pdf",
    ],
    ids=[
        "punto_punto",
        "punto_punto_anidado",
        "punto_punto_interno",
        "absoluta_posix",
        "absoluta_windows",
        "unc",
    ],
)
def test_qa_ruta_absoluta_rechaza_salidas_y_absolutas(tmp_path, ruta):
    with pytest.raises(ValueError):
        service.ruta_absoluta(ruta, tmp_path)


def test_qa_ruta_absoluta_resuelve_dentro_de_archivos_dir(tmp_path):
    doc, ver = uuid.uuid4(), uuid.uuid4()
    assert service.ruta_absoluta(f"{doc}/{ver}.pdf", tmp_path) == tmp_path / str(doc) / f"{ver}.pdf"


# ---------------------------------------------------------------------------- 413 siempre con el mismo código
def _app_413(monkeypatch, tmp_path):
    app = _app_simulada(monkeypatch, tmp_path)
    app.dependency_overrides[get_db] = lambda: None
    llamadas: list = []
    monkeypatch.setattr(service, "cargar_version", lambda *a, **k: llamadas.append(k))
    return app, llamadas


def _assert_413(r) -> None:
    assert r.status_code == 413, r.text
    assert r.json()["error"] == {
        "codigo": "ARCHIVO_DEMASIADO_GRANDE",
        "mensaje": modulo_router.MENSAJE_DEMASIADO_GRANDE,
        "campo": "archivo",
    }


def test_qa_413_por_content_length_por_bloques_y_por_archivo_mismo_codigo(monkeypatch, tmp_path):
    app, llamadas = _app_413(monkeypatch, tmp_path)
    url = f"/api/v1/documentos/{uuid.uuid4()}/versiones"
    limite = "q" * 40
    with TestClient(app, raise_server_exceptions=False) as c:
        # 1) Content-Length declarado mayor al tope.
        grande = PDF + b"0" * (modulo_router.TAMANO_MAX_CUERPO + 1)
        _assert_413(
            c.post(
                url,
                files={"archivo": ("m.pdf", grande, "application/pdf")},
                data={"vigencia_desde": "2026-01-01"},
            )
        )

        # 2) Sin Content-Length (chunked): corte contando bloques.
        def cuerpo():
            yield f'--{limite}\r\nContent-Disposition: form-data; name="vigencia_desde"\r\n\r\n2026-01-01\r\n'.encode()
            yield f'--{limite}\r\nContent-Disposition: form-data; name="archivo"; filename="m.pdf"\r\n\r\n'.encode()
            for _ in range(service.TAMANO_MAX_BYTES // (1024 * 1024) + 2):
                yield b"0" * (1024 * 1024)
            yield f"\r\n--{limite}--\r\n".encode()

        _assert_413(
            c.post(url, content=cuerpo(), headers={"Content-Type": f"multipart/form-data; boundary={limite}"})
        )

        # 3) Entra en el tope del cuerpo pero el archivo supera 20 MB.
        apenas = PDF + b"0" * (service.TAMANO_MAX_BYTES + 1 - len(PDF))
        _assert_413(
            c.post(
                url,
                files={"archivo": ("m.pdf", apenas, "application/pdf")},
                data={"vigencia_desde": "2026-01-01"},
            )
        )

        # 4) Content-Length mentiroso (declara poco, manda más): igual se corta.
        r = c.post(
            url,
            content=cuerpo(),
            headers={"Content-Type": f"multipart/form-data; boundary={limite}", "Content-Length": "100"},
        )
        assert r.status_code in (400, 413, 422), r.text
        assert r.status_code != 500
    assert llamadas == []


# ---------------------------------------------------------------------------- 409 con versión dada de baja
def test_qa_vigencia_solapada_con_version_dada_de_baja_lo_aclara(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    v1 = _cargar(sesion, datos, doc_id, tmp_path, date(2026, 1, 1))
    service.dar_de_baja_version(sesion, v1.id, datos.usuario)
    with pytest.raises(AppError) as exc:
        _cargar(sesion, datos, doc_id, tmp_path, date(2026, 1, 1))
    assert (exc.value.status_code, exc.value.codigo) == (409, "VIGENCIA_SOLAPADA")
    assert "versión 1 (dada de baja)" in exc.value.mensaje
    # Una versión activa no lleva la aclaración.
    doc2 = _crear_doc(sesion, datos)
    _cargar(sesion, datos, doc2, tmp_path, date(2026, 1, 1))
    with pytest.raises(AppError) as exc:
        _cargar(sesion, datos, doc2, tmp_path, date(2026, 1, 1))
    assert "dada de baja" not in exc.value.mensaje


def test_qa_auditoria_version_cargada_usa_numero_version_y_formato(conn, sesion, datos, tmp_path):
    doc_id = _crear_doc(sesion, datos)
    v1 = _cargar(sesion, datos, doc_id, tmp_path, date(2025, 1, 1), nombre="n.txt", contenido=_txt_unico())
    v2 = _cargar(sesion, datos, doc_id, tmp_path, date(2026, 1, 1))
    cargas = [a for a in _auditorias(conn, datos.usuario) if a.accion == "VERSION_CARGADA"]
    assert [a.entidad_id for a in cargas] == [str(v1.id), str(v2.id)]
    assert cargas[0].valor_nuevo == {
        "recurso": [f"documento:{doc_id}"],
        "formato": "txt",
        "numero_version": 1,
        "estado": "CARGADA",
    }
    assert cargas[1].valor_nuevo["formato"] == "pdf"
    assert cargas[1].valor_nuevo["numero_version"] == 2
    assert cargas[1].valor_nuevo["recurso"] == [f"documento:{doc_id}", f"version_cerrada:{v1.id}"]


def test_qa_documento_creado_tiene_responsable_igual_al_creador(conn, sesion, datos):
    doc_id = _crear_doc(sesion, datos)
    fila = conn.execute(
        text("SELECT responsable_id, creado_por FROM documentos WHERE id = :i"), {"i": doc_id}
    ).one()
    assert fila.responsable_id == fila.creado_por == datos.usuario


# ---------------------------------------------------------------------------- T-14: seccion_nombre y modulo_id
def _seccion_extra(conn: Connection, datos: SimpleNamespace, nombre: str, activo: bool = True) -> int:
    modulo_id = conn.scalar(text("SELECT modulo_id FROM secciones WHERE id = :s"), {"s": datos.seccion_id})
    return conn.scalar(
        text("INSERT INTO secciones (modulo_id, nombre, activo) VALUES (:m, :n, :a) RETURNING id"),
        {"m": modulo_id, "n": nombre, "a": activo},
    )


def test_qa_t14_documento_en_seccion_dada_de_baja_sigue_mostrando_su_seccion(conn, sesion, datos):
    """Una sección inactiva sale del catálogo, pero sus documentos conservan nombre y módulo en la lista."""
    baja = _seccion_extra(conn, datos, "Seccion QA14 baja", activo=False)
    doc_id = service.crear_documento(
        sesion,
        DocumentoCrear(seccion_id=datos.seccion_id, tipo_documento_id=datos.tipo_manual, titulo="Doc T14"),
        datos.usuario,
    ).id
    conn.execute(text("UPDATE documentos SET seccion_id = :s WHERE id = :i"), {"s": baja, "i": doc_id})
    por_id = {d.id: d for d in service.listar_documentos(sesion, pagina=1, tamano=100).items}
    assert por_id[doc_id].seccion_nombre == "Seccion QA14 baja"
    assert por_id[doc_id].modulo_id is not None
    assert "Seccion QA14 baja" not in [n for _, _, n, _ in service.listar_secciones_activas(sesion)]


def test_qa_t14_nombres_por_documento_y_sin_n_mas_uno(conn, engine, sesion, datos):
    otra = _seccion_extra(conn, datos, "Seccion QA14 otra")
    ids = []
    for i in range(4):
        d = service.crear_documento(
            sesion,
            DocumentoCrear(
                seccion_id=datos.seccion_id if i % 2 else otra,
                tipo_documento_id=datos.tipo_manual,
                titulo=f"Doc {i}",
            ),
            datos.usuario,
        )
        ids.append((d.id, "Seccion QA" if i % 2 else "Seccion QA14 otra"))
    sentencias: list[str] = []

    from sqlalchemy import event

    def contar(_c, _cur, statement, *_a):
        sentencias.append(statement)

    event.listen(conn, "before_cursor_execute", contar)
    try:
        pagina = service.listar_documentos(sesion, pagina=1, tamano=100)
    finally:
        event.remove(conn, "before_cursor_execute", contar)
    por_id = {d.id: d for d in pagina.items}
    for doc_id, nombre in ids:
        assert por_id[doc_id].seccion_nombre == nombre
    assert len(sentencias) <= 5, f"consultas por listado: {len(sentencias)} (¿N+1?)"


def test_qa_t14_catalogo_de_secciones_ordenado_y_con_modulo(conn, sesion, datos):
    _seccion_extra(conn, datos, "AAA QA14 primera")
    filas = service.listar_secciones_activas(sesion)
    nombres = [n for _, _, n, _ in filas]
    assert "AAA QA14 primera" in nombres
    assert all(isinstance(m, int) for *_, m in filas)
    assert all(codigo == str(i) for i, codigo, _, _ in filas)
