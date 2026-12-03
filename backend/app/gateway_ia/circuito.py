"""Circuit breaker en memoria del proceso (ADR-003, docs/06-rag-ia.md).

- `cerrado`: pasan todas las llamadas. `fallos` fallos consecutivos → `abierto`.
- `abierto`: falla rápido durante `abierto_s` segundos sin llamar a Ollama.
- `semiabierto`: vencido el plazo, deja pasar **una** llamada de prueba; las demás fallan rápido.
  Si la prueba sale bien se cierra; si falla se reabre por otros `abierto_s` segundos.

Thread-safe y async-safe: el estado se protege con un `threading.Lock` y ninguna sección crítica
hace `await`. El reloj es inyectable (monotónico) para los tests.
"""

import threading
import time
from collections.abc import Callable
from typing import Literal

EstadoCircuito = Literal["cerrado", "abierto", "semiabierto"]


class CircuitBreaker:
    def __init__(self, fallos: int, abierto_s: float, reloj: Callable[[], float] = time.monotonic) -> None:
        if fallos < 1 or abierto_s <= 0:
            raise ValueError("Parámetros de circuit breaker inválidos.")
        self._umbral = fallos
        self._abierto_s = abierto_s
        self._reloj = reloj
        self._lock = threading.Lock()
        self._fallos_consecutivos = 0
        self._abierto_hasta: float | None = None
        self._prueba_en_curso = False

    def _estado_sin_lock(self) -> EstadoCircuito:
        if self._abierto_hasta is None:
            return "cerrado"
        if self._reloj() < self._abierto_hasta:
            return "abierto"
        return "semiabierto"

    @property
    def estado(self) -> EstadoCircuito:
        with self._lock:
            return self._estado_sin_lock()

    def intentar_paso(self) -> bool:
        """Reserva el paso para una llamada. `False` → fallar rápido sin llamar al servicio."""
        with self._lock:
            estado = self._estado_sin_lock()
            if estado == "cerrado":
                return True
            if estado == "abierto" or self._prueba_en_curso:
                return False
            self._prueba_en_curso = True  # semiabierto: una sola prueba a la vez
            return True

    def registrar_exito(self) -> None:
        with self._lock:
            self._fallos_consecutivos = 0
            self._abierto_hasta = None
            self._prueba_en_curso = False

    def registrar_falla(self) -> None:
        with self._lock:
            self._prueba_en_curso = False
            if self._abierto_hasta is not None:
                # Falló la prueba en semiabierto (o una llamada rezagada): reabrir.
                self._abierto_hasta = self._reloj() + self._abierto_s
                return
            self._fallos_consecutivos += 1
            if self._fallos_consecutivos >= self._umbral:
                self._abierto_hasta = self._reloj() + self._abierto_s

    def liberar(self) -> None:
        """Libera la prueba de semiabierto sin contar éxito ni falla (p. ej. tarea cancelada)."""
        with self._lock:
            self._prueba_en_curso = False
