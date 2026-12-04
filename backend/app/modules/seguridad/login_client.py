"""Adaptador del login institucional (docs/05 "Contratos internos" y "API del login institucional").

Contrato estable (el resto de AIMA solo conoce esto):

    LoginInstitucionalClient.autenticar(usuario, password) -> IdentidadExterna | None
    LoginInstitucionalClient.esta_activo(id_login) -> bool

- `autenticar` devuelve `None` si las credenciales son inválidas (401/403 del login).
- Cualquier otra falla (timeout, conexión rechazada, 5xx, respuesta mal formada, 4xx inesperado)
  lanza `LoginNoDisponible` con un `motivo` de catálogo: el llamador responde EX-04 (503).
- Las credenciales solo viajan en el cuerpo del POST al login institucional: no se guardan, no se
  loguean y no aparecen en excepciones (los mensajes son fijos, sin valores ni trazas de httpx).

El contrato real "está a definir con la institución": si cambia, se escribe otro adaptador que
cumpla `LoginInstitucionalClient` y se cambia `get_login_client`.
"""

from dataclasses import dataclass
from functools import lru_cache
import unicodedata
from typing import Protocol
from urllib.parse import quote

import httpx

from app.core.config import get_settings

LARGO_MAXIMO_ID_LOGIN = 100


@dataclass(frozen=True, slots=True)
class IdentidadExterna:
    id_login: str
    nombre: str
    rol: str | None = None


class LoginNoDisponible(Exception):
    """El login institucional no respondió o respondió algo inesperado (EX-04).

    `motivo` es un código (`TIMEOUT`, `ERROR_CONEXION`, `ERROR_SERVIDOR`, `RESPUESTA_INVALIDA`), apto
    para auditoría. El mensaje nunca incluye credenciales ni el detalle de httpx.
    """

    def __init__(self, motivo: str) -> None:
        super().__init__(motivo)
        self.motivo = motivo


class LoginInstitucionalClient(Protocol):
    def autenticar(self, usuario: str, password: str) -> IdentidadExterna | None: ...

    def esta_activo(self, id_login: str) -> bool: ...


def _texto_valido(valor: object, largo_max: int) -> bool:
    """String no vacío, acotado y sin caracteres de control/formato (NUL, saltos, ancho cero...).

    Un `id_login` con NUL llegaría a PostgreSQL y daría 500: se trata como respuesta inválida (503).
    """
    if not isinstance(valor, str) or not 0 < len(valor.strip()) <= largo_max:
        return False
    return not any(unicodedata.category(c).startswith("C") for c in valor)


class HttpLoginInstitucionalClient:
    """Implementación HTTP (httpx, sincrónica, timeout corto) contra la API de docs/05."""

    def __init__(self, base_url: str, timeout_s: float, transport: httpx.BaseTransport | None = None) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = httpx.Timeout(timeout_s)
        self._transport = transport

    def _cliente(self) -> httpx.Client:
        # Sin seguir redirecciones (una redirección inesperada no debe llevar la contraseña a otro host).
        return httpx.Client(
            base_url=self._base_url,
            timeout=self._timeout,
            transport=self._transport,
            follow_redirects=False,
        )

    def _pedir(self, metodo: str, ruta: str, **kwargs: object) -> httpx.Response:
        try:
            with self._cliente() as cliente:
                respuesta = cliente.request(metodo, ruta, **kwargs)  # type: ignore[arg-type]
        except httpx.TimeoutException:
            raise LoginNoDisponible("TIMEOUT") from None
        except httpx.HTTPError:
            raise LoginNoDisponible("ERROR_CONEXION") from None
        if respuesta.status_code >= 500:
            raise LoginNoDisponible("ERROR_SERVIDOR")
        return respuesta

    @staticmethod
    def _json(respuesta: httpx.Response) -> dict[str, object]:
        try:
            datos = respuesta.json()
        except ValueError:
            raise LoginNoDisponible("RESPUESTA_INVALIDA") from None
        if not isinstance(datos, dict):
            raise LoginNoDisponible("RESPUESTA_INVALIDA")
        return datos

    def autenticar(self, usuario: str, password: str) -> IdentidadExterna | None:
        respuesta = self._pedir("POST", "/auth/login", json={"usuario": usuario, "password": password})
        if respuesta.status_code in (401, 403):
            return None
        if respuesta.status_code != 200:
            raise LoginNoDisponible("RESPUESTA_INVALIDA")
        datos = self._json(respuesta)
        id_login, nombre, rol = datos.get("id_login"), datos.get("nombre"), datos.get("rol")
        if not _texto_valido(id_login, LARGO_MAXIMO_ID_LOGIN) or not _texto_valido(nombre, 200):
            raise LoginNoDisponible("RESPUESTA_INVALIDA")
        return IdentidadExterna(
            id_login=str(id_login),
            nombre=str(nombre),
            rol=rol if isinstance(rol, str) else None,
        )

    def esta_activo(self, id_login: str) -> bool:
        respuesta = self._pedir("GET", f"/auth/usuarios/{quote(id_login, safe='')}/estado")
        if respuesta.status_code == 404:
            return False
        if respuesta.status_code != 200:
            raise LoginNoDisponible("RESPUESTA_INVALIDA")
        activo = self._json(respuesta).get("activo")
        if not isinstance(activo, bool):
            raise LoginNoDisponible("RESPUESTA_INVALIDA")
        return activo


@lru_cache
def _cliente_por_defecto(base_url: str, timeout_s: float) -> HttpLoginInstitucionalClient:
    return HttpLoginInstitucionalClient(base_url, timeout_s)


def get_login_client() -> LoginInstitucionalClient:
    """Dependencia FastAPI (los tests la reemplazan con `dependency_overrides`)."""
    settings = get_settings()
    return _cliente_por_defecto(settings.login_api_url, settings.login_timeout_s)
