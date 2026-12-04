"""Dependencias de autenticación y autorización (docs/07 "Matriz de permisos", OWASP API5).

- `require_sesion` → `UsuarioAutenticado`. Sin cookie o con cookie inválida/vencida → 401 (borra la
  cookie). Renueva la cookie en cada pedido (expiración deslizante por inactividad).
- `require_perfil(*codigos)` → `UsuarioAutenticado`. Perfil fuera de `codigos` → 403 + auditoría
  `ACCESO_DENEGADO` (en su propia transacción: no hay otra acción que acompañe).
- `verificar_csrf`: en métodos de escritura exige `X-Requested-With: XMLHttpRequest` (docs/07 "CSRF").
  Complementa SameSite=Strict: un formulario HTML de otro sitio no puede enviar esa cabecera y un
  `fetch` de otro origen con cabeceras propias dispara un preflight CORS que el backend no autoriza.
- `get_reloj`: reloj inyectable (los tests de inactividad y revalidación lo reemplazan).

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
    return request.client.host if request.client else None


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
    cookie.poner_cookie(response, datos)
    return usuario


UsuarioSesion = Annotated[UsuarioAutenticado, Depends(require_sesion)]


def require_perfil(*codigos: str) -> Callable[..., UsuarioAutenticado]:
    """Fábrica de dependencias: `Depends(require_perfil("OPERADOR"))`."""
    permitidos = frozenset(codigos)
    if not permitidos or not permitidos <= service.PERFILES_VALIDOS:
        raise ValueError("require_perfil necesita códigos de perfil válidos (docs/04).")

    def dependencia(request: Request, usuario: UsuarioSesion, session: SesionDb) -> UsuarioAutenticado:
        if usuario.perfil_codigo not in permitidos:
            service.registrar_acceso_denegado(
                session, usuario, permitidos, request.method, request.url.path, ip_cliente(request)
            )
            raise HTTPException(status_code=403)
        return usuario

    dependencia.__name__ = "require_perfil_" + "_".join(sorted(permitidos)).lower()
    return dependencia
