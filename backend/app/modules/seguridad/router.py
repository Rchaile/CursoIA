"""`/sesion` (docs/05): `POST` (login delegado), `GET /sesion/yo` y `DELETE` (logout)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.core.errors import AppError
from app.modules.seguridad import cookie, service
from app.modules.seguridad.deps import (
    ClienteLogin,
    RelojDep,
    SesionDb,
    UsuarioSesion,
    anotar_intento_login,
    comprobar_login,
    ip_cliente,
    verificar_csrf,
)
from app.modules.seguridad.schemas import Credenciales, SesionYo

router = APIRouter(prefix="/sesion", tags=["sesion"])

CsrfVerificado = Annotated[None, Depends(verificar_csrf)]


@router.post("", response_model=SesionYo)
def iniciar_sesion(
    credenciales: Credenciales,
    request: Request,
    response: Response,
    session: SesionDb,
    cliente: ClienteLogin,
    reloj: RelojDep,
    _csrf: CsrfVerificado,
) -> SesionYo:
    # Rate limit (T-25): 429 antes de llamar al login institucional; solo los fallos cuentan por usuario.
    comprobar_login(request, credenciales.usuario)
    try:
        iniciada = service.iniciar_sesion(session, cliente, credenciales, reloj(), ip_cliente(request))
    except AppError as exc:
        # Solo la contraseña/usuario incorrectos cuentan como fallo (no habilitado, inactivo o EX-04, no).
        fallido = True if exc.codigo == "CREDENCIALES_INVALIDAS" else None
        anotar_intento_login(request, credenciales.usuario, fallido=fallido)
        raise
    anotar_intento_login(request, credenciales.usuario, fallido=False)
    cookie.poner_cookie(response, iniciada.datos)
    return iniciada.yo


@router.get("/yo", response_model=SesionYo)
def sesion_yo(usuario: UsuarioSesion) -> SesionYo:
    return service.sesion_yo(usuario)


@router.delete("", status_code=204, response_class=Response)
def cerrar_sesion(
    request: Request,
    session: SesionDb,
    reloj: RelojDep,
    _csrf: CsrfVerificado,
) -> Response:
    service.cerrar_sesion(session, request.cookies.get(cookie.NOMBRE_COOKIE), reloj(), ip_cliente(request))
    respuesta = Response(status_code=204)
    cookie.borrar_cookie(respuesta)
    return respuesta
