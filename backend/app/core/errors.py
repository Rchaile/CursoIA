"""Manejo global de errores con el formato único de docs/05-api.md:

    {"error": {"codigo": "...", "mensaje": "...", "campo": "..." | null}}

Mensajes en español, sin trazas ni detalles internos. El 500 incluye el request_id para que
soporte pueda correlacionarlo con el log.
"""

import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import CABECERA_REQUEST_ID

log = logging.getLogger("aima.errores")


class AppError(Exception):
    """Error de negocio que llega al cliente tal cual (mensaje en español, apto para el usuario)."""

    def __init__(self, codigo: str, mensaje: str, status_code: int = 400, campo: str | None = None) -> None:
        super().__init__(codigo)
        self.codigo = codigo
        self.mensaje = mensaje
        self.status_code = status_code
        self.campo = campo


class NoEncontrado(AppError):
    def __init__(self, mensaje: str = "El recurso solicitado no existe.") -> None:
        super().__init__("NO_ENCONTRADO", mensaje, 404)


class Conflicto(AppError):
    def __init__(
        self,
        codigo: str = "CONFLICTO",
        mensaje: str = "La operación no es válida en el estado actual.",
        campo: str | None = None,
    ) -> None:
        super().__init__(codigo, mensaje, 409, campo)


_MENSAJES_HTTP: dict[int, tuple[str, str]] = {
    400: ("SOLICITUD_INVALIDA", "La solicitud no es válida."),
    401: ("NO_AUTENTICADO", "Tenés que iniciar sesión para continuar."),
    403: ("SIN_PERMISO", "No tenés permiso para realizar esta acción."),
    404: ("NO_ENCONTRADO", "El recurso solicitado no existe."),
    405: ("METODO_NO_PERMITIDO", "Método no permitido para este recurso."),
    409: ("CONFLICTO", "La operación no es válida en el estado actual."),
    413: ("CONTENIDO_DEMASIADO_GRANDE", "El contenido enviado supera el tamaño permitido."),
    415: ("TIPO_NO_SOPORTADO", "El tipo de contenido no está soportado."),
    429: ("DEMASIADAS_SOLICITUDES", "Hiciste demasiadas solicitudes. Esperá un momento e intentá de nuevo."),
    503: (
        "SERVICIO_NO_DISPONIBLE",
        "El servicio no está disponible en este momento. Intentá en unos minutos.",
    ),
}


def cuerpo_error(codigo: str, mensaje: str, campo: str | None = None) -> dict[str, Any]:
    return {"error": {"codigo": codigo, "mensaje": mensaje, "campo": campo}}


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _respuesta(
    status: int, cuerpo: dict[str, Any], request: Request, headers: dict[str, str] | None = None
) -> JSONResponse:
    h = dict(headers or {})
    if rid := _request_id(request):
        h[CABECERA_REQUEST_ID] = rid
    return JSONResponse(status_code=status, content=cuerpo, headers=h or None)


async def _app_error(request: Request, exc: AppError) -> JSONResponse:
    return _respuesta(exc.status_code, cuerpo_error(exc.codigo, exc.mensaje, exc.campo), request)


async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    codigo, mensaje = _MENSAJES_HTTP.get(exc.status_code, ("ERROR", "No se pudo procesar la solicitud."))
    # Si el código lanzó HTTPException con un detalle en español (str), se respeta.
    if (
        isinstance(exc.detail, str)
        and exc.detail
        and exc.status_code < 500
        and exc.detail != _default_detail(exc)
    ):
        mensaje = exc.detail
    headers = getattr(exc, "headers", None)
    return _respuesta(exc.status_code, cuerpo_error(codigo, mensaje), request, headers)


def _default_detail(exc: StarletteHTTPException) -> str:
    # Starlette completa `detail` con la frase HTTP en inglés si no se pasó uno ("Not Found").
    try:
        return HTTPStatus(exc.status_code).phrase
    except ValueError:
        return ""


async def _validacion(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Nunca se devuelve el `input` recibido (podría ser texto del afiliado).
    errores = exc.errors()
    campo = None
    if errores and errores[0].get("type") == "extra_forbidden":
        # El nombre de un campo desconocido lo eligió el cliente (podría ser "DNI 30.111.222"): no se
        # devuelve ni en `campo` ni en el mensaje.
        return _respuesta(
            422,
            cuerpo_error("DATOS_INVALIDOS", "La solicitud tiene campos que no se admiten.", None),
            request,
        )
    if errores:
        loc = [str(p) for p in errores[0].get("loc", ()) if p not in ("body", "query", "path", "header")]
        campo = ".".join(loc) or None
    mensaje = f"El campo '{campo}' no es válido." if campo else "Los datos enviados no son válidos."
    return _respuesta(422, cuerpo_error("DATOS_INVALIDOS", mensaje, campo), request)


async def _no_manejado(request: Request, exc: Exception) -> JSONResponse:
    rid = _request_id(request)
    # El tipo y la pila quedan en el log (sin el mensaje, ver core/logging.py); al cliente, nada interno.
    log.error("error no manejado", exc_info=exc, extra={"request_id": rid})
    sufijo = f" Código de seguimiento: {rid}." if rid else ""
    return _respuesta(
        500,
        cuerpo_error(
            "ERROR_INTERNO", "Ocurrió un error inesperado. Intentá de nuevo en unos minutos." + sufijo
        ),
        request,
    )


def registrar_manejadores(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, _http_error)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _validacion)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, _no_manejado)
