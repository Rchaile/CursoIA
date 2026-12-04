"""Cabeceras de seguridad en todas las respuestas de la API (T-25; docs/07 "Cabeceras HTTP").

Middleware ASGI puro (no toca el cuerpo ni lo bufferea, sirve también para descargas):
- `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
  `Cross-Origin-Opener-Policy`/`Cross-Origin-Resource-Policy: same-origin` y `Permissions-Policy`.
- `Content-Security-Policy` estricta para una API JSON: `default-src 'none'; frame-ancestors 'none'; ...`
  (si un payload terminara interpretado como HTML, el navegador no ejecuta nada). Excepción: Swagger
  (`/api/docs`), que solo existe con `API_DOCS_HABILITADA=true` (desarrollo) y necesita scripts.
- `Cache-Control: no-store` si la respuesta no fijó otro: todas las respuestas de la API llevan datos
  de la mesa (o de sesión) y no deben quedar en cachés del navegador ni intermedias.
- `Strict-Transport-Security` solo si `SESION_COOKIE_SECURE=true` (producción, detrás de HTTPS).
Las cabeceras del frontend (CSP de la SPA) las pone Caddy (`infra/Caddyfile`).
"""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import ConfigError, get_settings

CSP_API = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
HSTS = "max-age=31536000"
RUTAS_SWAGGER = ("/api/docs", "/api/openapi.json")


def _es_swagger(path: str) -> bool:
    return any(path == r or path.startswith(r + "/") for r in RUTAS_SWAGGER)


CABECERAS_FIJAS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
}


def _hsts_activo() -> bool:
    try:
        return get_settings().sesion_cookie_secure
    except ConfigError:  # sin configuración válida la app no arranca (lifespan); acá no se rompe
        return True


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        swagger = _es_swagger(str(scope.get("path", "")))
        hsts = _hsts_activo()

        async def enviar(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for nombre, valor in CABECERAS_FIJAS.items():
                    headers[nombre] = valor
                if not swagger:
                    headers["Content-Security-Policy"] = CSP_API
                if "cache-control" not in headers:
                    headers["Cache-Control"] = "no-store"
                if hsts:
                    headers["Strict-Transport-Security"] = HSTS
            await send(message)

        await self.app(scope, receive, enviar)
