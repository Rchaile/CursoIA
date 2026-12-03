"""Logging estructurado JSON a stdout (solo stdlib).

Campos por línea: timestamp, nivel, logger, mensaje, request_id y, en el log de acceso,
ruta, metodo, status, duracion_ms.

REGLAS DE PRIVACIDAD (Ley 25.326, docs/07-seguridad.md) — obligatorias para todo el backend:
- Nunca se loguean cuerpos de request ni de response (pueden traer `texto_original`, DNI, nombres).
- Nunca se loguea la query string: `ruta` es solo el path. Los filtros de bandejas e indicadores
  pueden contener datos y no hacen falta para operar.
- Nunca se loguean cabeceras (cookies de sesión, credenciales) ni valores de configuración.
- De las excepciones se loguea el tipo y la pila, no el mensaje (puede contener parámetros SQL o
  texto del usuario). SQLAlchemy además corre con `hide_parameters=True`.
- Para agregar contexto usar `extra={...}` solo con identificadores opacos (UUID, códigos de estado).
- El log de acceso de uvicorn se desactiva porque imprime la query string; lo reemplaza
  `RequestIdMiddleware`.
"""

import json
import logging
import re
import sys
import time
import traceback
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

CABECERA_REQUEST_ID = "X-Request-ID"
_REQUEST_ID_VALIDO = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)

# Únicos campos extra que el formateador emite; cualquier otro `extra` se ignora a propósito.
# Desde `modelo`, campos del log del gateway de IA (valores no sensibles: nombre de modelo,
# conteos de tokens, resultado y estado del circuito). La operación del gateway viaja en `evento`
# (`ia.generar`, `ia.embeddings`...).
# `resultado` admite SOLO códigos cortos (`ok`, `timeout`, `circuito_abierto`...), NUNCA texto:
# ni respuestas del modelo, ni mensajes de excepción, ni nada derivado de la consulta.
CAMPOS_PERMITIDOS = (
    "ruta",
    "metodo",
    "status",
    "duracion_ms",
    "evento",
    "componente",
    "modelo",
    "tokens_in",
    "tokens_out",
    "resultado",
    "circuito",
)

log_acceso = logging.getLogger("aima.http")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        datos: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds"),
            "nivel": record.levelname,
            "logger": record.name,
            "mensaje": record.getMessage(),
            "request_id": getattr(record, "request_id", None) or request_id_ctx.get(),
        }
        for campo in CAMPOS_PERMITIDOS:
            valor = getattr(record, campo, None)
            if valor is not None:
                datos[campo] = valor
        if record.exc_info and record.exc_info[0] is not None:
            tipo, _, tb = record.exc_info
            # Solo tipo + pila: el mensaje de la excepción puede contener datos personales.
            datos["excepcion"] = tipo.__name__
            datos["pila"] = "".join(traceback.format_tb(tb))[-4000:]
        return json.dumps(datos, ensure_ascii=False, default=str)


def configurar_logging(nivel: str = "INFO") -> None:
    """Instala el formateador JSON en el logger raíz y alinea los loggers de uvicorn."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    raiz = logging.getLogger()
    for h in list(raiz.handlers):
        if isinstance(h.formatter, JsonFormatter):
            raiz.removeHandler(h)
    raiz.addHandler(handler)
    raiz.setLevel(nivel)

    for nombre in ("uvicorn", "uvicorn.error"):
        lg = logging.getLogger(nombre)
        lg.handlers.clear()
        lg.propagate = True
    acceso = logging.getLogger("uvicorn.access")
    acceso.handlers.clear()
    acceso.propagate = False
    acceso.disabled = True
    # Evita que httpx/httpcore logueen URLs completas en INFO.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def _request_id_entrante(scope: Scope) -> str | None:
    for nombre, valor in scope.get("headers", []):
        if nombre == b"x-request-id":
            candidato = valor.decode("latin-1").strip()
            return candidato if _REQUEST_ID_VALIDO.match(candidato) else None
    return None


class RequestIdMiddleware:
    """ASGI puro: asigna request_id, lo devuelve en `X-Request-ID` y emite una línea de acceso.

    Se acepta el `X-Request-ID` entrante solo si es corto y alfanumérico (evita inyección en logs);
    si no, se genera un UUIDv4.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _request_id_entrante(scope) or str(uuid.uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
        token = request_id_ctx.set(request_id)
        inicio = time.perf_counter()
        status = 500

        async def send_con_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"]
                headers.append((b"x-request-id", request_id.encode("latin-1")))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_con_id)
        finally:
            duracion = round((time.perf_counter() - inicio) * 1000, 1)
            nivel = logging.ERROR if status >= 500 else logging.INFO
            log_acceso.log(
                nivel,
                "request",
                extra={
                    "request_id": request_id,
                    "ruta": scope.get("path", ""),  # sin query string, a propósito
                    "metodo": scope.get("method", ""),
                    "status": status,
                    "duracion_ms": duracion,
                },
            )
            request_id_ctx.reset(token)
