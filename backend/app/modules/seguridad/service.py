"""Servicio de seguridad: login delegado, sesión, logout y menú por perfil (T-08, HU-01, docs/07).

Reglas:
- Las credenciales solo pasan al adaptador `LoginInstitucionalClient`; no se guardan ni se loguean.
  `LOGIN_FALLIDO` nunca lleva el usuario tipeado: solo `motivo_codigo`.
- AIMA decide el perfil con su propia tabla `usuarios` (el `rol` del login institucional se ignora):
  usuario válido afuera pero sin alta en AIMA → 403 `NO_HABILITADO`, sin crear el usuario.
- Cada pedido autenticado valida contra la base que el usuario siga activo y con un perfil conocido;
  la expiración por inactividad es deslizante y `esta_activo` se revalida cada
  `SESION_REVALIDACION_MIN` minutos.
- Cada sesión es una fila de `sesiones` (sid = PK). Logout, baja en el login institucional, usuario
  desactivado o perfil inválido en AIMA la revocan en la base: la revocación sobrevive a reinicios.
- Login institucional caído al revalidar: la falla se recuerda en el proceso `PAUSA_TRAS_FALLA_LOGIN_S`
  (como el circuit breaker de la IA) y en ese lapso no se vuelve a llamar; se usa la gracia. Vencida la
  gracia → 503 EX-04, auditado como máximo una vez por sid (por proceso).
- La auditoría va en la misma transacción que la acción (principio 7): se hace commit acá.
"""

import logging
import threading
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.auditoria import service as auditoria
from app.modules.auditoria.acciones import Accion
from app.modules.auditoria.service import AuditoriaInvalida
from app.modules.seguridad import cookie
from app.modules.seguridad.login_client import LoginInstitucionalClient, LoginNoDisponible
from app.modules.seguridad.models import Perfil, Sesion, Usuario
from app.modules.seguridad.schemas import (
    ClaveMenu,
    Credenciales,
    PerfilYo,
    SesionYo,
    UsuarioAutenticado,
    UsuarioYo,
)

log = logging.getLogger("aima.seguridad")

SERVICIO_LOGIN = "login_institucional"

MENSAJE_LOGIN_NO_DISPONIBLE = "El sistema de ingreso institucional no responde. Intentá en unos minutos."
MENSAJE_CREDENCIALES_INVALIDAS = "Usuario o contraseña incorrectos."
MENSAJE_NO_HABILITADO = "Tu usuario no está habilitado en AIMA. Pedile acceso al administrador."
MENSAJE_INACTIVO = "Tu usuario está inactivo en AIMA. Pedile al administrador que lo reactive."
MENSAJE_SESION_INVALIDA = "Tu sesión no es válida. Ingresá de nuevo."
MENSAJE_SESION_VENCIDA = "Tu sesión venció por inactividad. Ingresá de nuevo."
MENSAJE_USUARIO_DADO_DE_BAJA = (
    "Tu usuario ya no está habilitado. Ingresá de nuevo o consultá al administrador."
)

# Matriz de permisos de docs/07 traducida a entradas de menú (claves de frontend/src/api/tipos.ts).
# ADMIN no tiene entrada: catálogos y parámetros (HU-13) no tienen pantalla en el MVP.
MENU_POR_PERFIL: dict[str, tuple[ClaveMenu, ...]] = {
    "OPERADOR": ("consultas", "nueva_consulta"),
    "SUPERVISOR": ("consultas", "nueva_consulta", "aprobaciones", "tablero"),
    "REFERENTE": ("aprobaciones", "documentos"),
    "ADMIN": (),
    "AUDITOR": ("auditoria",),
}
PERFILES_VALIDOS = frozenset(MENU_POR_PERFIL)

PAUSA_TRAS_FALLA_LOGIN_S = 60  # igual que IA_CB_OPEN_S por defecto
MAX_SIDS_AUDITADOS = 10_000


class _EstadoLogin:
    """Estado del proceso sobre el login institucional durante la revalidación (thread-safe)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._caido_hasta = 0
        self._sids_auditados: set[str] = set()

    def en_pausa(self, t: int) -> bool:
        with self._lock:
            return t < self._caido_hasta

    def registrar_falla(self, t: int) -> None:
        with self._lock:
            self._caido_hasta = t + PAUSA_TRAS_FALLA_LOGIN_S

    def registrar_exito(self) -> None:
        with self._lock:
            self._caido_hasta = 0

    def primera_auditoria(self, sid: str) -> bool:
        """True solo la primera vez para cada sid (cota de memoria: se vacía al superar el máximo)."""
        with self._lock:
            if sid in self._sids_auditados:
                return False
            if len(self._sids_auditados) >= MAX_SIDS_AUDITADOS:
                self._sids_auditados.clear()
            self._sids_auditados.add(sid)
            return True

    def reiniciar(self) -> None:
        with self._lock:
            self._caido_hasta = 0
            self._sids_auditados.clear()


ESTADO_LOGIN = _EstadoLogin()


class SesionInvalida(Exception):
    """La cookie no sirve (ausente, alterada, vencida, revocada o usuario dado de baja) → 401."""

    def __init__(self, mensaje: str = MENSAJE_SESION_INVALIDA) -> None:
        super().__init__(mensaje)
        self.mensaje = mensaje


def _epoch(momento: datetime) -> int:
    return int(momento.timestamp())


def _login_no_disponible() -> AppError:
    return AppError("LOGIN_NO_DISPONIBLE", MENSAJE_LOGIN_NO_DISPONIBLE, 503)


def _auditar_y_confirmar(session: Session, **kwargs: Any) -> None:
    auditoria.registrar(session, **kwargs)
    session.commit()


def _auditar_login_no_disponible(
    session: Session, motivo: str, ip: str | None, usuario_id: uuid.UUID | None = None
) -> None:
    log.warning("login institucional no disponible", extra={"evento": "login.no_disponible"})
    _auditar_y_confirmar(
        session,
        accion=Accion.LOGIN_SERVICIO_NO_DISPONIBLE,
        usuario_id=usuario_id,
        detalle={"servicio": SERVICIO_LOGIN, "motivo_codigo": motivo},
        ip=ip,
    )


def _buscar_por_login(session: Session, id_login: str) -> tuple[Usuario, Perfil] | None:
    fila = session.execute(
        select(Usuario, Perfil)
        .join(Perfil, Usuario.perfil_id == Perfil.id)
        .where(Usuario.id_login == id_login)
    ).first()
    return (fila[0], fila[1]) if fila else None


def _buscar_por_id(session: Session, usuario_id: uuid.UUID) -> tuple[Usuario, Perfil] | None:
    fila = session.execute(
        select(Usuario, Perfil).join(Perfil, Usuario.perfil_id == Perfil.id).where(Usuario.id == usuario_id)
    ).first()
    return (fila[0], fila[1]) if fila else None


def _autenticado(usuario: Usuario, perfil: Perfil) -> UsuarioAutenticado:
    return UsuarioAutenticado(
        id=usuario.id,
        id_login=usuario.id_login,
        nombre=usuario.nombre,
        perfil_codigo=perfil.codigo,
        perfil_nombre=perfil.nombre,
    )


def sesion_yo(usuario: UsuarioAutenticado) -> SesionYo:
    return SesionYo(
        usuario=UsuarioYo(id=usuario.id, nombre=usuario.nombre, login=usuario.id_login),
        perfil=PerfilYo(codigo=usuario.perfil_codigo, nombre=usuario.perfil_nombre),
        menu=list(MENU_POR_PERFIL.get(usuario.perfil_codigo, ())),
        pendientes={},
    )


# ---------------------------------------------------------------------------- login
@dataclass(frozen=True, slots=True)
class SesionIniciada:
    yo: SesionYo
    datos: cookie.DatosSesion


def iniciar_sesion(
    session: Session,
    cliente: LoginInstitucionalClient,
    credenciales: Credenciales,
    ahora: datetime,
    ip: str | None = None,
) -> SesionIniciada:
    """`POST /sesion`. Lanza `AppError` 401/403/503 (auditados) o devuelve la sesión nueva."""
    try:
        identidad = cliente.autenticar(credenciales.usuario, credenciales.password)
    except LoginNoDisponible as exc:
        _auditar_login_no_disponible(session, exc.motivo, ip)
        raise _login_no_disponible() from None

    if identidad is None:
        _auditar_y_confirmar(
            session,
            accion=Accion.LOGIN_FALLIDO,
            detalle={"motivo_codigo": "CREDENCIALES_INVALIDAS"},
            ip=ip,
        )
        raise AppError("CREDENCIALES_INVALIDAS", MENSAJE_CREDENCIALES_INVALIDAS, 401)

    encontrado = _buscar_por_login(session, identidad.id_login)
    if encontrado is None or encontrado[1].codigo not in PERFILES_VALIDOS:
        _auditar_y_confirmar(
            session,
            accion=Accion.LOGIN_FALLIDO,
            detalle={"motivo_codigo": "NO_HABILITADO"},
            ip=ip,
        )
        raise AppError("NO_HABILITADO", MENSAJE_NO_HABILITADO, 403)

    usuario, perfil = encontrado
    if not usuario.activo:
        _auditar_y_confirmar(
            session,
            accion=Accion.LOGIN_FALLIDO,
            usuario_id=usuario.id,
            detalle={"motivo_codigo": "INACTIVO"},
            ip=ip,
        )
        raise AppError("USUARIO_INACTIVO", MENSAJE_INACTIVO, 403)

    usuario.ultimo_ingreso = ahora
    usuario.modificado_por = usuario.id
    sid = cookie.nuevo_sid()  # sid nuevo en cada ingreso (sin fijación de sesión)
    session.add(Sesion(sid=uuid.UUID(sid), usuario_id=usuario.id, creada_en=ahora))
    auditoria.registrar(
        session,
        accion=Accion.LOGIN_OK,
        usuario_id=usuario.id,
        entidad="usuario",
        entidad_id=usuario.id,
        detalle={"perfil": perfil.codigo},
        ip=ip,
    )
    session.commit()

    t = _epoch(ahora)
    datos = cookie.DatosSesion(
        usuario_id=usuario.id,
        id_login=usuario.id_login,
        sid=sid,
        ingreso=t,
        actividad=t,
        revalidado=t,
    )
    return SesionIniciada(yo=sesion_yo(_autenticado(usuario, perfil)), datos=datos)


# ---------------------------------------------------------------------------- validación por pedido
def _leer_vigente(valor_cookie: str | None, ahora: datetime) -> cookie.DatosSesion:
    datos = cookie.leer(valor_cookie)
    if datos is None:
        raise SesionInvalida()
    if _epoch(ahora) - datos.actividad >= get_settings().sesion_inactividad_min * 60:
        raise SesionInvalida(MENSAJE_SESION_VENCIDA)
    return datos


def _sesion_no_revocada(session: Session, datos: cookie.DatosSesion) -> Sesion | None:
    fila = session.get(Sesion, uuid.UUID(datos.sid))
    if fila is None or fila.revocada_en is not None or fila.usuario_id != datos.usuario_id:
        return None
    return fila


def revocar_sesiones_de_usuario(session: Session, usuario_id: uuid.UUID, motivo: str, ahora: datetime) -> int:
    """Revoca todas las sesiones vigentes del usuario. **No hace commit.**

    Para el futuro ABM de usuarios (HU-13): llamarla al desactivar o cambiar el perfil, en la misma
    transacción, para cortar las sesiones abiertas sin esperar al próximo pedido.
    """
    resultado = session.execute(
        update(Sesion)
        .where(Sesion.usuario_id == usuario_id, Sesion.revocada_en.is_(None))
        .values(revocada_en=ahora, motivo_revocacion=motivo)
    )
    return int(resultado.rowcount or 0)  # type: ignore[attr-defined]


def _revocar_y_rechazar(
    session: Session, usuario_id: uuid.UUID, motivo: str, ahora: datetime
) -> SesionInvalida:
    revocar_sesiones_de_usuario(session, usuario_id, motivo, ahora)
    session.commit()
    return SesionInvalida(MENSAJE_USUARIO_DADO_DE_BAJA)


def validar_sesion(
    session: Session,
    cliente: LoginInstitucionalClient,
    valor_cookie: str | None,
    ahora: datetime,
    ip: str | None = None,
) -> tuple[UsuarioAutenticado, cookie.DatosSesion]:
    """Valida la cookie y devuelve el usuario y los datos renovados (actividad = ahora).

    Lanza `SesionInvalida` (→ 401) o `AppError` 503 si el login institucional lleva caído más que el
    margen de gracia al momento de revalidar.
    """
    settings = get_settings()
    datos = _leer_vigente(valor_cookie, ahora)
    if _sesion_no_revocada(session, datos) is None:
        raise SesionInvalida()

    encontrado = _buscar_por_id(session, datos.usuario_id)
    if encontrado is None:
        raise SesionInvalida()
    usuario, perfil = encontrado
    if usuario.id_login != datos.id_login:
        raise SesionInvalida()
    if not usuario.activo:
        raise _revocar_y_rechazar(session, usuario.id, "USUARIO_DESACTIVADO", ahora)
    if perfil.codigo not in PERFILES_VALIDOS:
        raise _revocar_y_rechazar(session, usuario.id, "PERFIL_INVALIDO", ahora)

    t = _epoch(ahora)
    revalidado = datos.revalidado
    desde_revalidacion = t - datos.revalidado
    if desde_revalidacion >= settings.sesion_revalidacion_min * 60:
        activo: bool | None = None
        motivo_falla = "PAUSA_TRAS_FALLA"
        if not ESTADO_LOGIN.en_pausa(t):
            try:
                activo = cliente.esta_activo(usuario.id_login)
                ESTADO_LOGIN.registrar_exito()
            except LoginNoDisponible as exc:
                ESTADO_LOGIN.registrar_falla(t)
                motivo_falla = exc.motivo
        if activo is None:
            limite = (settings.sesion_revalidacion_min + settings.sesion_revalidacion_gracia_min) * 60
            if desde_revalidacion >= limite:
                if ESTADO_LOGIN.primera_auditoria(datos.sid):
                    _auditar_login_no_disponible(session, motivo_falla, ip, usuario.id)
                raise _login_no_disponible()
            # Dentro del margen: la sesión sigue; se reintenta cuando termine la pausa.
            log.warning("revalidación de sesión pospuesta", extra={"evento": "sesion.revalidacion_pospuesta"})
        elif not activo:
            raise _revocar_y_rechazar(session, usuario.id, "INACTIVO_INSTITUCIONAL", ahora)
        else:
            revalidado = t

    return _autenticado(usuario, perfil), datos.con(actividad=t, revalidado=revalidado)


# ---------------------------------------------------------------------------- logout
def cerrar_sesion(session: Session, valor_cookie: str | None, ahora: datetime, ip: str | None = None) -> None:
    """`DELETE /sesion`. Idempotente: sin sesión vigente (o ya revocada) no audita y no falla."""
    try:
        datos = _leer_vigente(valor_cookie, ahora)
    except SesionInvalida:
        return
    fila = _sesion_no_revocada(session, datos)
    if fila is None:
        return
    fila.revocada_en = ahora
    fila.motivo_revocacion = "LOGOUT"
    auditoria.registrar(
        session,
        accion=Accion.LOGOUT,
        usuario_id=datos.usuario_id,
        entidad="usuario",
        entidad_id=datos.usuario_id,
        ip=ip,
    )
    session.commit()


# ---------------------------------------------------------------------------- autorización
def nombres_de_usuarios(session: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    """`usuario_id` → nombre visible (T-23: autor y revisor en la bandeja de aprobación). Los que no
    existen no aparecen."""
    if not ids:
        return {}
    filas = session.execute(select(Usuario.id, Usuario.nombre).where(Usuario.id.in_(ids))).all()
    return {f.id: f.nombre for f in filas}


def registrar_acceso_denegado(
    session: Session,
    usuario: UsuarioAutenticado,
    perfiles_requeridos: Iterable[str],
    metodo: str,
    ruta: str,
    ip: str | None = None,
) -> None:
    """Audita (y confirma) un 403 por perfil incorrecto (matriz de permisos, docs/07)."""
    detalle: dict[str, Any] = {
        "perfil": usuario.perfil_codigo,
        "perfil_requerido": sorted(perfiles_requeridos),
        "metodo": metodo,
        "ruta": ruta,
    }
    try:
        auditoria.validar_detalle(detalle)
    except AuditoriaInvalida:
        # Una ruta con caracteres fuera del alfabeto de auditoría no debe impedir auditar el intento.
        detalle.pop("ruta")
    _auditar_y_confirmar(
        session,
        accion=Accion.ACCESO_DENEGADO,
        usuario_id=usuario.id,
        detalle=detalle,
        ip=ip,
    )
