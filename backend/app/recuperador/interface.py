"""Contrato del recuperador (docs/05 "Contratos internos", docs/06, RNF-08).

El resto del sistema solo conoce `RecuperadorInterface`, `ConsultaRecuperacion` y `Hallazgo`: no
sabe que abajo hay pgvector (Etapa 2: Qdrant/Weaviate sin tocar al llamador).

Reglas que cumple toda implementación:
- `texto` llega YA anonimizado (CLAUDE.md, principio 3). El recuperador no anonimiza.
- La vigencia a `fecha_problema` se resuelve en el motor de búsqueda (SQL), antes del ranking por
  similitud (principio 2). Nunca la decide el LLM.
- Sin hallazgos que superen `umbral` → lista vacía; el asistente dispara EX-01 (principio 5).
- Cada hallazgo trae el `id` real del fragmento/caso para validar citas (principio 4). Nunca trae
  rutas de archivo.
"""

import math
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal, Protocol, runtime_checkable

# Valores iniciales. Los definitivos vienen de la tabla `parametros` (módulo `administracion`) y los
# pasa el llamador: el recuperador no lee tablas de otros módulos.
K_FRAGMENTOS = 3  # ADR-003 (actualización 2026-12-03): k=3 en VPS sin GPU.
K_CONOCIMIENTO = 0  # Casos resueltos (RF-10): el asistente pasa `k_conocimiento` cuando corresponda.
UMBRAL_RECUPERACION = 0.45  # docs/06: inicial 0.45, calibrar con el set de evaluación (T-26).
K_RRF = 60  # docs/06: constante de Reciprocal Rank Fusion.
CANDIDATOS_POR_RANKING = 20  # docs/06: LIMIT 20 en cada ranking (vectorial y léxico) antes de fusionar.

# Avisos (docs/02 EX-06, docs/04 `sugerencias.avisos`).
AVISO_VERSION_NO_VIGENTE = "VERSION_NO_VIGENTE_A_LA_FECHA"

TipoHallazgo = Literal["fragmento", "conocimiento"]


@dataclass(frozen=True)
class ConsultaRecuperacion:
    """Entrada de `buscar`.

    - `texto`: consulta anonimizada (se usa para el ranking léxico y, si falta `embedding`, para
      pedir el embedding al gateway de IA).
    - `embedding`: opcional; si el asistente ya lo calculó, se reutiliza (dimensión 1024).
    - `permitir_no_vigente`: habilita EX-06 (si no hay ningún fragmento vigente a la fecha para el
      módulo, ofrecer la versión más cercana de cada documento, marcada como no vigente).
    """

    texto: str
    fecha_problema: date
    modulo_id: int
    embedding: Sequence[float] | None = None
    k_fragmentos: int = K_FRAGMENTOS
    k_conocimiento: int = K_CONOCIMIENTO
    umbral: float = UMBRAL_RECUPERACION
    permitir_no_vigente: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.texto, str) or not self.texto.strip():
            raise ValueError("La consulta de recuperación necesita texto.")
        if "\x00" in self.texto:
            raise ValueError("El texto de la consulta contiene caracteres nulos.")
        # `datetime` es subclase de `date`: se rechaza porque, con zona, su conversión a fecha en SQL
        # depende del TimeZone de la sesión. El llamador calcula la fecha en la zona de la obra social.
        if not isinstance(self.fecha_problema, date) or isinstance(self.fecha_problema, datetime):
            raise TypeError("fecha_problema debe ser una fecha (date), no un datetime.")
        if self.k_fragmentos < 0 or self.k_conocimiento < 0:
            raise ValueError("k_fragmentos y k_conocimiento no pueden ser negativos.")
        if not (math.isfinite(self.umbral) and -1.0 <= self.umbral <= 1.0):
            raise ValueError("umbral debe estar entre -1 y 1 (similitud coseno).")


@dataclass(frozen=True)
class Hallazgo:
    """Resultado de la búsqueda (docs/05: `Hallazgo(tipo, id, texto, score, metadatos)`).

    - `score`: similitud coseno con la consulta (0..1 en la práctica). Es la señal de recuperación
      para la confianza (ADR-004) y la que se compara con el umbral.
    - `metadatos` de un fragmento: `documento_id`, `titulo`, `seccion`, `version_id`, `version`
      (número), `titulo_seccion`, `pagina`, `vigencia_desde`, `vigencia_hasta`, `vigente_a_la_fecha`,
      `version_actual` (número de la versión más nueva indexada del documento, RF-11),
      `version_actual_id`, `es_version_actual`, `rrf`, `rango_vectorial`, `rango_lexico`.
    - `metadatos` de un caso de conocimiento: `pregunta`, `vigencia_desde`, `vigencia_hasta`.
    - `avisos`: p. ej. `VERSION_NO_VIGENTE_A_LA_FECHA` (EX-06).
    """

    tipo: TipoHallazgo
    id: uuid.UUID
    texto: str
    score: float
    metadatos: Mapping[str, Any] = field(default_factory=dict)
    avisos: tuple[str, ...] = ()


@runtime_checkable
class RecuperadorInterface(Protocol):
    async def buscar(self, q: ConsultaRecuperacion) -> list[Hallazgo]:
        """Fragmentos (hasta `k_fragmentos`, ordenados por relevancia) seguidos de casos de
        conocimiento (hasta `k_conocimiento`). Lista vacía = sin fuente que supere el umbral (EX-01).

        Puede propagar los errores del gateway de IA (`IATimeout`, `IACircuitoAbierto`, `IAError`)
        si tuvo que pedir el embedding: el asistente los traduce a `PENDIENTE_SUGERENCIA` (EX-03).
        """
        ...
