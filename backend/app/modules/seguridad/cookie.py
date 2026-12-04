"""Cookie de sesión `aima_session` (docs/05, docs/07 "Autenticación y sesión").

- Contenido firmado con itsdangerous (HMAC con `SECRET_KEY` y un `salt` propio de la sesión): el
  cliente puede leerlo pero no alterarlo. No lleva datos personales ni el perfil: solo el
  `usuario_id`, el `id_login`, un identificador aleatorio de sesión (`sid`) y tres marcas de tiempo
  (ingreso, última actividad y última revalidación contra el login institucional).
- Flags: HttpOnly, SameSite=Strict, Secure (configurable solo para desarrollo en http), Path=/.
- El perfil y el estado `activo` se leen de la base en cada pedido (ver `service.validar_sesion`).

Revocación: el `sid` (UUIDv4) es la PK de la tabla `sesiones`; logout y bajas la marcan revocada en la
base (persistente entre reinicios y procesos). Ver `service.validar_sesion`.
"""

import uuid
from dataclasses import dataclass, replace
from typing import Any

from itsdangerous import BadSignature, URLSafeSerializer
from starlette.responses import Response

from app.core.config import get_settings

NOMBRE_COOKIE = "aima_session"
SALT = "aima.sesion.v1"
LARGO_MAXIMO_COOKIE = 1024


@dataclass(frozen=True, slots=True)
class DatosSesion:
    usuario_id: uuid.UUID
    id_login: str
    sid: str  # UUIDv4 canónico (PK de `sesiones`)
    ingreso: int  # epoch (s)
    actividad: int  # epoch (s), se renueva en cada pedido autenticado (expiración deslizante)
    revalidado: int  # epoch (s) de la última confirmación de `esta_activo`

    def con(self, **cambios: Any) -> "DatosSesion":
        return replace(self, **cambios)


def nuevo_sid() -> str:
    return str(uuid.uuid4())


def _serializador() -> URLSafeSerializer:
    return URLSafeSerializer(get_settings().secret_key.get_secret_value(), salt=SALT)


def firmar(datos: DatosSesion) -> str:
    return _serializador().dumps(
        {
            "u": str(datos.usuario_id),
            "l": datos.id_login,
            "s": datos.sid,
            "i": datos.ingreso,
            "a": datos.actividad,
            "r": datos.revalidado,
        }
    )


def _entero(valor: object) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
        raise ValueError
    return valor


def leer(valor: str | None) -> DatosSesion | None:
    """Verifica la firma y la forma. Cualquier problema → `None` (sin detalle: no se informa por qué)."""
    if not valor or len(valor) > LARGO_MAXIMO_COOKIE:
        return None
    try:
        datos = _serializador().loads(valor)
        if not isinstance(datos, dict):
            return None
        id_login, sid = datos["l"], datos["s"]
        if not isinstance(id_login, str) or not isinstance(sid, str) or not id_login:
            return None
        if str(uuid.UUID(sid)) != sid:
            return None
        return DatosSesion(
            usuario_id=uuid.UUID(str(datos["u"])),
            id_login=id_login,
            sid=sid,
            ingreso=_entero(datos["i"]),
            actividad=_entero(datos["a"]),
            revalidado=_entero(datos["r"]),
        )
    except (BadSignature, KeyError, ValueError, TypeError):
        return None


def poner_cookie(response: Response, datos: DatosSesion) -> None:
    settings = get_settings()
    response.set_cookie(
        NOMBRE_COOKIE,
        firmar(datos),
        max_age=settings.sesion_inactividad_min * 60,
        path="/",
        httponly=True,
        secure=settings.sesion_cookie_secure,
        samesite="strict",
    )


def borrar_cookie(response: Response) -> None:
    response.delete_cookie(
        NOMBRE_COOKIE,
        path="/",
        httponly=True,
        secure=get_settings().sesion_cookie_secure,
        samesite="strict",
    )


def cabecera_borrar_cookie() -> dict[str, str]:
    """`Set-Cookie` que borra la sesión, para adjuntar a una respuesta de error (401)."""
    temporal = Response()
    borrar_cookie(temporal)
    return {"set-cookie": temporal.headers["set-cookie"]}
