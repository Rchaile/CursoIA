"""Dependencias de autenticación y autorización (docs/07 "Matriz de permisos", OWASP API5).

- `require_sesion` → `UsuarioAutenticado`. Sin cookie o con cookie inválida/vencida → 401 (borra la
  cookie). Renueva la cookie en cada pedido (expiración deslizante por inactividad).
- `require_perfil(*codigos)` → `UsuarioAutenticado`. Perfil fuera de `codigos` → 403 + auditoría
  `ACCESO_DENEGADO` (en su propia transacción: no hay otra acción que acompañe).
- `verificar_csrf`: en métodos de escritura exige `X-Requested-With: XMLHttpRequest` (docs/07 "CSRF").
  Complementa SameSite=Strict: un formulario HTML de otro sitio no puede enviar esa cabecera y un
  `fetch` de otro origen con cabeceras propias dispara un preflight CORS que el backend no autoriza.
- `get_reloj`: reloj inyectable (los tests de inactividad y revalidación lo reemplazan).
- Rate limit (T-25, `core/ratelimit.py`, ADR-017). Exceder → 429 con `Retry-After`:
  - `escrituras`: `require_sesion` solo comprueba el cupo; la escritura se anota en `require_perfil`
    cuando el perfil es válido. Todas las escrituras autenticadas usan `require_perfil` (hay un test que
    lo verifica). `limitar_sugerencias` anota escrituras y sugerencias recién cuando las dos tienen cupo.
  - Login (`router.py`): `comprobar_login` antes de llamar al login institucional (IP y usuario, sin
    anotar); después anota la IP siempre y el usuario solo si el intento falló
    (`CREDENCIALES_INVALIDAS`); un login correcto pone en cero los fallos de ese usuario.
- `ip_cliente`: IP real; `X-Forwarded-For` solo si viene del proxy confiable (`PROXIES_CONFIABLES`).

LÍMITE DE LA RENOVACIÓN (para quien escriba descargas, CSV u otros endpoints con `Response` propio):
`require_sesion` renueva la cookie en el `Response` que inyecta FastAPI, y FastAPI solo copia esas
cabeceras cuando el endpoint devuelve datos (no un `Response`). Si el endpoint devuelve su propio
`Response`/`StreamingResponse`/`FileResponse`, la renovación se pierde (la sesión no se corta, pero
ese pedido no cuenta como actividad). Para conservarla, recibir `response: Response` no alcanza:
copiar el `Set-Cookie` del inyectado al propio, p. ej.
`propio.headers.append("set-cookie", inyectado.headers["set-cookie"])`.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.core import ratelimit
from app.core.db import get_db
from app.core.errors import AppError
from app.modules.seguridad import cookie, service
from app.modules.seguridad.login_client import LoginInstitucionalClient, get_login_client
from app.modules.seguridad.schemas import UsuarioAutenticado

Reloj = Callable[[], datetime]
METODOS_SEGUROS = frozenset({"GET", "HEAD", "OPTIONS"})
CABECERA_CSRF = "X-Requested-With"
VALOR_CSRF = "xmlhttprequest"
MENSAJE_CSRF = "La solicitud no se pudo verificar. Recargá la página e intentá de nuevo."


def _ahora() -> datetime:
    return datetime.now(UTC)


def get_reloj() -> Reloj:
    return _ahora


def ip_cliente(request: Request) -> str | None:
    return ratelimit.ip_real(request)


def verificar_csrf(request: Request) -> None:
    if request.method in METODOS_SEGUROS:
        return
    if request.headers.get(CABECERA_CSRF, "").strip().lower() != VALOR_CSRF:
        raise AppError("CSRF_INVALIDO", MENSAJE_CSRF, 403)


SesionDb = Annotated[Session, Depends(get_db)]
ClienteLogin = Annotated[LoginInstitucionalClient, Depends(get_login_client)]
RelojDep = Annotated[Reloj, Depends(get_reloj)]


def require_sesion(
    request: Request,
    response: Response,
    session: SesionDb,
    cliente: ClienteLogin,
    reloj: RelojDep,
) -> UsuarioAutenticado:
    valor = request.cookies.get(cookie.NOMBRE_COOKIE)
    if not valor:
        raise HTTPException(status_code=401)
    verificar_csrf(request)
    try:
        usuario, datos = service.validar_sesion(session, cliente, valor, reloj(), ip_cliente(request))
    except service.SesionInvalida as exc:
        raise HTTPException(
            status_code=401, detail=exc.mensaje, headers=cookie.cabecera_borrar_cookie()
        ) from None
    if request.method not in METODOS_SEGUROS:
        ratelimit.comprobar(ratelimit.ESCRITURAS, str(usuario.id))  # se anota en require_perfil
    cookie.poner_cookie(response, datos)
    return usuario


UsuarioSesion = Annotated[UsuarioAutenticado, Depends(require_sesion)]


def limitar_sugerencias(usuario: UsuarioSesion) -> None:
    """10/min por usuario en `POST /consultas/{id}/sugerencias` (docs/05; OWASP API4/LLM10).
    Declararla después de `require_perfil(..., anota_escritura=False)` en el endpoint: así un perfil sin
    permiso recibe 403, y la escritura se anota acá para que un 429 de sugerencias no la consuma."""
    clave = str(usuario.id)
    ratelimit.comprobar(ratelimit.ESCRITURAS, clave)
    ratelimit.verificar(ratelimit.SUGERENCIAS, clave)
    ratelimit.anotar(ratelimit.ESCRITURAS, clave)


def _clave_login(usuario_tipeado: str) -> str:
    # Normalizado y hasheado en memoria (ratelimit.clave_opaca): no se loguea ni se guarda.
    return usuario_tipeado.strip().casefold()


def comprobar_login(request: Request, usuario_tipeado: str) -> None:
    """429 si la IP o el usuario ya agotaron su cupo. No anota nada: un rechazo no consume cupo."""
    ratelimit.comprobar(ratelimit.LOGIN_IP, ip_cliente(request) or "sin-ip")
    ratelimit.comprobar(ratelimit.LOGIN_USUARIO, _clave_login(usuario_tipeado))


def anotar_intento_login(request: Request, usuario_tipeado: str, *, fallido: bool | None) -> None:
    """La IP cuenta todos los intentos. Por usuario: `True` (credenciales inválidas) anota un fallo;
    `False` (ingreso correcto) pone en cero sus fallos; `None` (otro error) no cambia nada."""
    ratelimit.anotar(ratelimit.LOGIN_IP, ip_cliente(request) or "sin-ip")
    if fallido is True:
        ratelimit.anotar(ratelimit.LOGIN_USUARIO, _clave_login(usuario_tipeado))
    elif fallido is False:
        ratelimit.olvidar(ratelimit.LOGIN_USUARIO, _clave_login(usuario_tipeado))


def require_perfil(*codigos: str, anota_escritura: bool = True) -> Callable[..., UsuarioAutenticado]:
    """Fábrica de dependencias: `Depends(require_perfil("OPERADOR"))`.

    En escrituras con perfil válido anota el pedido en el límite `escrituras` (T-25). Con
    `anota_escritura=False` lo anota otra dependencia que agrega su propio límite (`limitar_sugerencias`).
    """
    permitidos = frozenset(codigos)
    if not permitidos or not permitidos <= service.PERFILES_VALIDOS:
        raise ValueError("require_perfil necesita códigos de perfil válidos (docs/04).")

    def dependencia(request: Request, usuario: UsuarioSesion, session: SesionDb) -> UsuarioAutenticado:
        if usuario.perfil_codigo not in permitidos:
            service.registrar_acceso_denegado(
                session, usuario, permitidos, request.method, request.url.path, ip_cliente(request)
            )
            raise HTTPException(status_code=403)
        if anota_escritura and request.method not in METODOS_SEGUROS:
            ratelimit.anotar(ratelimit.ESCRITURAS, str(usuario.id))
        return usuario

    dependencia.__name__ = "require_perfil_" + "_".join(sorted(permitidos)).lower()
    return dependencia
