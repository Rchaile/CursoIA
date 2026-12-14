"""Endpoints de documentación (perfil Referente, HU-07, CU-06, docs/05):

- `POST /documentos` · `GET /documentos` (paginado)
- `POST /documentos/{id}/versiones` (multipart) · `GET /documentos/{id}/versiones`
- `POST /versiones/{id}/baja` · `POST /versiones/{id}/reintento`
- `GET /versiones/{id}/original` (también Operador y Supervisor: abren la fuente citada)

PERMISOS (T-08): `requerir_referente` usa `require_perfil("REFERENTE")` y devuelve el `usuario_id`.
Sin sesión → 401; otro perfil → 403 + auditoría `ACCESO_DENEGADO`; escritura sin `X-Requested-With`
→ 403 (CSRF, docs/07). Montado en `app/main.py`.

TOPE DE TAMAÑO: FastAPI parsea el multipart **antes** de resolver dependencias, así que el tope no
puede ser una dependencia. `_RutaConTope` corta la lectura del cuerpo a `TAMANO_MAX_CUERPO` (por
`Content-Length` y contando los bloques recibidos) con 413; después el archivo se lee por bloques y
`service.detectar_formato` aplica el límite exacto de 20 MB. Nunca se loguea el nombre ni el contenido
del archivo. Ninguna respuesta expone `ruta_archivo`.
"""

import uuid
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.types import Message

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.modules.documentacion import service
from app.modules.seguridad.deps import require_perfil
from app.modules.seguridad.schemas import UsuarioAutenticado
from app.modules.documentacion.schemas import (
    TAMANO_PAGINA_DEFECTO,
    TAMANO_PAGINA_MAX,
    DocumentoCrear,
    DocumentoCreado,
    PaginaDocumentos,
    VersionCargada,
    VersionResumen,
)

# Margen para los campos de texto y los delimitadores del multipart.
TAMANO_MAX_CUERPO = service.TAMANO_MAX_BYTES + 64 * 1024
TAMANO_BLOQUE = 1024 * 1024
MENSAJE_DEMASIADO_GRANDE = "El archivo supera el tamaño máximo de 20 MB."
# Tope de `pagina`: (pagina - 1) * TAMANO_PAGINA_MAX tiene que entrar en el BIGINT del OFFSET (si no → 500).
PAGINA_MAX = (2**63 - 1) // TAMANO_PAGINA_MAX


_perfil_referente = require_perfil("REFERENTE")


def requerir_referente(
    usuario: Annotated[UsuarioAutenticado, Depends(_perfil_referente)],
) -> uuid.UUID:
    """`require_perfil("REFERENTE")` que devuelve el `usuario_id` del referente autenticado."""
    return usuario.id


def _demasiado_grande() -> AppError:
    return AppError("ARCHIVO_DEMASIADO_GRANDE", MENSAJE_DEMASIADO_GRANDE, 413, campo="archivo")


class _CuerpoDemasiadoGrande(HTTPException):
    """Señal interna: FastAPI solo deja pasar `HTTPException` desde el parseo del cuerpo (cualquier otra
    excepción la convierte en 400). El handler de `_RutaConTope` la traduce a `_demasiado_grande()`."""

    def __init__(self) -> None:
        super().__init__(status_code=413)


class _RutaConTope(APIRoute):
    """Corta el cuerpo de la request en `TAMANO_MAX_CUERPO` bytes (413) antes de que se parsee entero.

    Siempre responde `ARCHIVO_DEMASIADO_GRANDE` (campo `archivo`), igual que el corte por bloques.
    """

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            largo = request.headers.get("content-length")
            if largo is not None and largo.isdigit() and int(largo) > TAMANO_MAX_CUERPO:
                raise _demasiado_grande()
            recibir = request.receive
            total = 0

            async def recibir_con_tope() -> Message:
                nonlocal total
                mensaje = await recibir()
                if mensaje["type"] == "http.request":
                    total += len(mensaje.get("body", b""))
                    if total > TAMANO_MAX_CUERPO:
                        raise _CuerpoDemasiadoGrande()
                return mensaje

            try:
                return await original(Request(request.scope, recibir_con_tope))
            except _CuerpoDemasiadoGrande:
                raise _demasiado_grande() from None

        return handler


UsuarioReferente = Annotated[uuid.UUID, Depends(requerir_referente)]
SesionDb = Annotated[Session, Depends(get_db)]

router = APIRouter(
    tags=["documentacion"], dependencies=[Depends(requerir_referente)], route_class=_RutaConTope
)
# Lectura del original: router aparte porque `router` exige REFERENTE en todas sus rutas.
router_lectura = APIRouter(
    tags=["documentacion"], dependencies=[Depends(require_perfil("OPERADOR", "SUPERVISOR", "REFERENTE"))]
)


@router_lectura.get("/versiones/{version_id}/original", response_class=FileResponse)
def ver_original(version_id: uuid.UUID, session: SesionDb) -> FileResponse:
    original = service.obtener_original(session, version_id, get_settings().archivos_dir)
    return FileResponse(
        original.ruta,
        media_type=original.tipo_mime,
        filename=original.nombre,
        content_disposition_type="inline" if original.en_linea else "attachment",
        headers={"Cache-Control": "no-store"},
    )


@router.post("/documentos", response_model=DocumentoCreado, status_code=201)
def crear_documento(
    datos: DocumentoCrear, usuario_id: UsuarioReferente, session: SesionDb
) -> DocumentoCreado:
    return service.crear_documento(session, datos, usuario_id)


@router.get("/documentos", response_model=PaginaDocumentos)
def listar_documentos(
    session: SesionDb,
    pagina: Annotated[int, Query(ge=1, le=PAGINA_MAX)] = 1,
    tamano: Annotated[int, Query(ge=1, le=TAMANO_PAGINA_MAX)] = TAMANO_PAGINA_DEFECTO,
) -> PaginaDocumentos:
    return service.listar_documentos(session, pagina, tamano)


@router.get("/documentos/{documento_id}/versiones", response_model=list[VersionResumen])
def listar_versiones(documento_id: uuid.UUID, session: SesionDb) -> list[VersionResumen]:
    return service.listar_versiones(session, documento_id)


async def _leer_por_bloques(archivo: UploadFile) -> bytes:
    """Lee el archivo en bloques; corta apenas supera el máximo (no carga más de 20 MB + 1 bloque)."""
    partes: list[bytes] = []
    total = 0
    while bloque := await archivo.read(TAMANO_BLOQUE):
        total += len(bloque)
        if total > service.TAMANO_MAX_BYTES:
            raise _demasiado_grande()
        partes.append(bloque)
    return b"".join(partes)


@router.post("/documentos/{documento_id}/versiones", response_model=VersionCargada, status_code=201)
async def cargar_version(
    documento_id: uuid.UUID,
    archivo: Annotated[UploadFile, File(description="PDF, JPG, PNG, CSV o TXT; máximo 20 MB.")],
    vigencia_desde: Annotated[date, Form()],
    usuario_id: UsuarioReferente,
    session: SesionDb,
    vigencia_hasta: Annotated[date | None, Form()] = None,
) -> VersionCargada:
    contenido = await _leer_por_bloques(archivo)
    # El servicio es sincrónico (SQLAlchemy + disco); se ejecuta en el threadpool.
    return await run_in_threadpool(
        service.cargar_version,
        session,
        documento_id=documento_id,
        nombre_archivo=archivo.filename,
        contenido=contenido,
        vigencia_desde=vigencia_desde,
        vigencia_hasta=vigencia_hasta,
        usuario_id=usuario_id,
        archivos_dir=get_settings().archivos_dir,
    )


@router.post("/versiones/{version_id}/reintento", response_model=VersionResumen)
def reintentar_ingesta(
    version_id: uuid.UUID, usuario_id: UsuarioReferente, session: SesionDb
) -> VersionResumen:
    return service.reintentar_ingesta(session, version_id, usuario_id)


@router.post("/versiones/{version_id}/baja", response_model=VersionResumen)
def dar_de_baja_version(
    version_id: uuid.UUID, usuario_id: UsuarioReferente, session: SesionDb
) -> VersionResumen:
    return service.dar_de_baja_version(session, version_id, usuario_id)
