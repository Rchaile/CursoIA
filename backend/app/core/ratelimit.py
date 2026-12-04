"""Rate limit en memoria del proceso: ventana deslizante por clave (T-25, ADR-017).

Límites (configurables por `.env`, formato `N/second|minute|hour`, ver `core/config.py`):

| Nombre            | Clave                         | Default    | Dónde se aplica                              |
|-------------------|-------------------------------|------------|----------------------------------------------|
| `sugerencias`     | usuario autenticado           | 10/minute  | `POST /consultas/{id}/sugerencias` (docs/05) |
| `login_ip`        | IP de origen (ver `ip_real`)  | 30/minute  | `POST /sesion` (todos los intentos)          |
| `login_usuario`   | hash del usuario tipeado      | 5/minute   | `POST /sesion`: solo intentos **fallidos**   |
| `escrituras`      | usuario autenticado           | 60/minute  | escrituras que pasan perfil y límites propios|

Al exceder → 429 `DEMASIADAS_SOLICITUDES` (formato de error de docs/05) con `Retry-After` en segundos.
El pedido rechazado no cuenta: se consulta primero (`comprobar`) y se anota (`anotar`) solo cuando el
pedido pasó los controles; `verificar` hace las dos cosas juntas. Se loguea solo `evento=ratelimit.excedido` y el nombre del límite:
nunca la clave (usuario, IP ni hash). No se audita: un 429 no cambia nada y auditarlo convertiría el
abuso en escrituras a la base.

Decisiones (ADR-017):
- Sin Redis ni dependencias: un dict de `deque` con timestamps monotónicos por clave, con lock (los
  endpoints sync corren en el threadpool). Con un solo proceso de uvicorn (docker-compose) el límite
  es exacto; con N workers cada uno lleva su cuenta (el límite efectivo se multiplica por N) y un
  reinicio lo pone en cero. Es la misma limitación que la pausa del login (docs/07).
- Memoria acotada: como mucho `MAX_CLAVES` claves por límite; al superarlo se purgan las vencidas y,
  si no alcanza, las más antiguas.
- Los limitadores se reconstruyen si cambia el objeto `Settings` (en los tests, `get_settings` se
  limpia en cada test: cada test arranca con contadores en cero).
"""

import hashlib
import ipaddress
import logging
import math
import threading
import time
from collections import deque
from collections.abc import Callable
from functools import lru_cache

from fastapi import HTTPException, Request

from app.core.config import Settings, get_settings, parsear_limite, parsear_redes

log = logging.getLogger("aima.ratelimit")

MAX_CLAVES = 10_000

SUGERENCIAS = "sugerencias"
LOGIN_IP = "login_ip"
LOGIN_USUARIO = "login_usuario"
ESCRITURAS = "escrituras"

_CAMPO_SETTINGS = {
    SUGERENCIAS: "rate_limit_sugerencias",
    LOGIN_IP: "rate_limit_login_ip",
    LOGIN_USUARIO: "rate_limit_login_usuario",
    ESCRITURAS: "rate_limit_escrituras",
}

MENSAJES = {
    SUGERENCIAS: "Pediste demasiadas sugerencias en poco tiempo. Esperá {s} segundos e intentá de nuevo.",
    LOGIN_IP: "Hubo demasiados intentos de ingreso. Esperá {s} segundos e intentá de nuevo.",
    LOGIN_USUARIO: "Hubo demasiados intentos de ingreso. Esperá {s} segundos e intentá de nuevo.",
    ESCRITURAS: "Hiciste demasiadas operaciones en poco tiempo. Esperá {s} segundos e intentá de nuevo.",
}


def _reloj() -> float:
    """Reloj monotónico (los tests lo reemplazan con `monkeypatch.setattr(ratelimit, "_reloj", ...)`)."""
    return time.monotonic()


class LimitadorVentana:
    """Ventana deslizante: como mucho `cantidad` pedidos aceptados por clave en `ventana_s` segundos."""

    def __init__(
        self,
        cantidad: int,
        ventana_s: float,
        reloj: Callable[[], float] | None = None,
        max_claves: int = MAX_CLAVES,
    ) -> None:
        if cantidad < 1 or ventana_s <= 0 or max_claves < 1:
            raise ValueError("cantidad, ventana y max_claves deben ser positivos")
        self.cantidad = cantidad
        self.ventana_s = ventana_s
        self._reloj = reloj
        self._max_claves = max_claves
        self._marcas: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def registrar(self, clave: str) -> int | None:
        """Si hay cupo, registra el pedido y devuelve `None`; si no, los segundos a esperar (≥ 1)."""
        return self._operar(clave, anotar=True)

    def consultar(self, clave: str) -> int | None:
        """Como `registrar`, pero sin anotar el pedido (para anotarlo después si pasa los controles)."""
        return self._operar(clave, anotar=False)

    def anotar(self, clave: str) -> None:
        """Anota un pedido sin controlar el cupo (p. ej. un intento de login fallido)."""
        ahora = (self._reloj or _reloj)()
        with self._lock:
            marcas = self._marcas.get(clave)
            if marcas is None:
                self._hacer_lugar(ahora - self.ventana_s)
                marcas = self._marcas[clave] = deque()
            marcas.append(ahora)

    def olvidar(self, clave: str) -> None:
        """Pone en cero la cuenta de la clave (p. ej. tras un login correcto)."""
        with self._lock:
            self._marcas.pop(clave, None)

    def _operar(self, clave: str, anotar: bool) -> int | None:
        ahora = (self._reloj or _reloj)()
        limite = ahora - self.ventana_s
        with self._lock:
            marcas = self._marcas.get(clave)
            if marcas is None:
                if not anotar:
                    return None
                self._hacer_lugar(limite)
                marcas = self._marcas[clave] = deque()
            while marcas and marcas[0] <= limite:
                marcas.popleft()
            if len(marcas) >= self.cantidad:
                return max(1, math.ceil(marcas[0] + self.ventana_s - ahora))
            if anotar:
                marcas.append(ahora)
            return None

    def _hacer_lugar(self, limite: float) -> None:
        if len(self._marcas) < self._max_claves:
            return
        for clave in [c for c, m in self._marcas.items() if not m or m[-1] <= limite]:
            del self._marcas[clave]
        while len(self._marcas) >= self._max_claves:
            del self._marcas[next(iter(self._marcas))]  # la clave más antigua (orden de inserción)

    def claves(self) -> int:
        with self._lock:
            return len(self._marcas)


_lock_registro = threading.Lock()
_settings_vigentes: Settings | None = None
_limitadores: dict[str, LimitadorVentana] = {}


def obtener_limitador(nombre: str) -> LimitadorVentana:
    global _settings_vigentes
    settings = get_settings()
    with _lock_registro:
        if settings is not _settings_vigentes:
            _limitadores.clear()
            _settings_vigentes = settings
        lim = _limitadores.get(nombre)
        if lim is None:
            cantidad, ventana = parsear_limite(getattr(settings, _CAMPO_SETTINGS[nombre]))
            lim = _limitadores[nombre] = LimitadorVentana(cantidad, ventana)
        return lim


def reiniciar_limitadores() -> None:
    global _settings_vigentes
    with _lock_registro:
        _limitadores.clear()
        _settings_vigentes = None


def clave_opaca(*partes: str) -> str:
    """Hash de la clave: en memoria no queda el usuario tipeado ni la IP en claro."""
    return hashlib.sha256("\x1f".join(partes).encode("utf-8")).hexdigest()[:32]


def verificar(nombre: str, *partes: str) -> None:
    """Cuenta el pedido en el límite `nombre`; si se excede → 429 con `Retry-After`."""
    _rechazar_si(nombre, obtener_limitador(nombre).registrar(clave_opaca(nombre, *partes)))


def comprobar(nombre: str, *partes: str) -> None:
    """429 si el límite `nombre` ya está lleno para la clave; no anota el pedido."""
    _rechazar_si(nombre, obtener_limitador(nombre).consultar(clave_opaca(nombre, *partes)))


def anotar(nombre: str, *partes: str) -> None:
    obtener_limitador(nombre).anotar(clave_opaca(nombre, *partes))


def olvidar(nombre: str, *partes: str) -> None:
    obtener_limitador(nombre).olvidar(clave_opaca(nombre, *partes))


def _rechazar_si(nombre: str, espera: int | None) -> None:
    if espera is None:
        return
    log.warning("límite de pedidos excedido", extra={"evento": "ratelimit.excedido", "componente": nombre})
    raise HTTPException(
        status_code=429, detail=MENSAJES[nombre].format(s=espera), headers={"Retry-After": str(espera)}
    )


# --------------------------------------------------------------------------- IP real detrás del proxy
@lru_cache(maxsize=8)
def _redes(valor: str) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    return parsear_redes(valor)


def _es_confiable(ip: str, redes: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(addr in red for red in redes)


def ip_real(request: Request) -> str | None:
    """IP del cliente. `X-Forwarded-For` se usa **solo** si el par TCP es un proxy confiable
    (`PROXIES_CONFIABLES`): se recorre de derecha a izquierda salteando proxies confiables y se toma
    la primera IP que no lo es. Un `X-Forwarded-For` enviado directamente por un cliente se ignora,
    así no se puede falsear la IP para esquivar el límite del login.
    """
    par = request.client.host if request.client else None
    redes = _redes(get_settings().proxies_confiables)
    if par is None or not _es_confiable(par, redes):
        return par
    cadena = ",".join(request.headers.getlist("x-forwarded-for"))
    ip = par
    for candidato in reversed([c.strip() for c in cadena.split(",") if c.strip()]):
        try:
            ip = str(ipaddress.ip_address(candidato))
        except ValueError:
            break  # entrada mal formada: no se confía en nada más a la izquierda
        if not _es_confiable(ip, redes):
            break
    return ip
