"""Schemas del módulo `consultas` (HU-02, RF-03; docs/05, docs/08 pantallas 1, 2 y 3).

- `ConsultaCrear`: cuerpo de `POST /consultas`. `hide_input_in_errors`: un 422 nunca devuelve ni loguea
  el texto recibido (puede traer datos del afiliado).
- `ConsultaResumen`: ítem de la bandeja. **No** incluye `texto_original` ni `texto_anonimizado`.
- `ConsultaDetalle`: `GET /consultas/{id}`. Lo ven OPERADOR y SUPERVISOR (mesa compartida, decisión
  2026-12-04); ningún otro perfil recibe `texto_original`.
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.modules.asistente.schemas import SugerenciaDetalle
from app.modules.consultas.models import EstadoConsulta, OrigenRespuesta

TAMANO_PAGINA_DEFECTO = 50
TAMANO_PAGINA_MAX = 100
# Tope de `pagina`: (pagina - 1) * TAMANO_PAGINA_MAX tiene que entrar en el BIGINT del OFFSET.
PAGINA_MAX = (2**63 - 1) // TAMANO_PAGINA_MAX

LARGO_MAX_SOLICITANTE = 200
# Propuesta (docs no fija un tope): suficiente para una consulta de mesa de ayuda y muy por debajo del
# máximo del anonimizador (100.000, `TEXTO_EXCEDIDO`).
LARGO_MAX_TEXTO = 10_000
ID_CATALOGO_MAX = 32767  # smallint


def _sin_nul(valor: str) -> str:
    # PostgreSQL no admite el byte NUL en `text`: sin esta validación sería un 500.
    if "\x00" in valor:
        raise ValueError("El texto contiene caracteres no permitidos.")
    return valor


# `solicitante` es dato personal (puede ser el nombre del afiliado): se guarda y se muestra al operador y
# al supervisor, pero nunca va a prompts, embeddings ni logs (T-18: a la IA solo `texto_anonimizado`).
Solicitante = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=LARGO_MAX_SOLICITANTE),
    AfterValidator(_sin_nul),
]
TextoConsulta = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=LARGO_MAX_TEXTO),
    AfterValidator(_sin_nul),
]
# `asunto`: título corto para identificar la consulta en la bandeja. Se guarda **solo anonimizado** (nunca
# con datos personales): el service lo pasa por el anonimizador y rechaza si no queda completo.
LARGO_MIN_ASUNTO = 3
LARGO_MAX_ASUNTO = 120
Asunto = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=LARGO_MIN_ASUNTO, max_length=LARGO_MAX_ASUNTO),
    AfterValidator(_sin_nul),
]
IdCatalogo = Annotated[int, Field(ge=1, le=ID_CATALOGO_MAX)]


class ConsultaCrear(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    fecha_problema: date
    canal_id: IdCatalogo
    area_id: IdCatalogo
    modulo_id: IdCatalogo
    solicitante: Solicitante
    asunto: Asunto
    texto: TextoConsulta


class ConsultaResumen(BaseModel):
    """Fila de la bandeja (docs/08, pantalla 1)."""

    id: uuid.UUID
    numero: int
    fecha_registro: datetime
    fecha_problema: date
    canal_id: int
    canal_codigo: str | None
    solicitante: str
    asunto: str | None  # NULL en las consultas anteriores a la migración 0006
    estado: EstadoConsulta
    marca_codigo: str | None
    operador_id: uuid.UUID
    con_retorno_nivel2: bool = False  # hay una respuesta de Nivel 2 para usar


class PaginaConsultas(BaseModel):
    items: list[ConsultaResumen]
    total: int
    pagina: int
    tamano: int


class DerivacionDetalle(BaseModel):
    id: uuid.UUID
    area_destino_id: int
    area_destino_codigo: str | None = None
    motivo: str
    fecha_envio: datetime
    fecha_retorno: datetime | None
    respuesta_nivel_2: str | None
    observacion: str | None


class RespuestaDetalle(BaseModel):
    id: uuid.UUID
    sugerencia_id: uuid.UUID | None
    texto: str
    origen: OrigenRespuesta
    marca_codigo: str | None
    motivo: str | None
    operador_id: uuid.UUID
    fecha_envio: datetime
    # T-21: estado del caso de conocimiento propuesto con esta respuesta (`PENDIENTE_APROBACION`, ...);
    # `None` si no se propuso (origen ACEPTADA, o anonimización incompleta).
    conocimiento_estado: str | None = None


class RespuestaDescartada(RespuestaDetalle):
    """Respuesta que no resolvió el problema (`POST /consultas/{id}/reapertura`)."""

    motivo_descarte: str
    descartada_por: uuid.UUID
    descartada_en: datetime


class AnonimizacionEntrada(BaseModel):
    """Resultado de la anonimización de entrada: tipos y cantidades, nunca valores (docs/07)."""

    completa: bool
    entidades: list[str]
    cantidades: dict[str, int]
    motivos: list[str]
    # La entrada incompleta se revisó a mano (`PATCH /consultas/{id}/anonimizacion`): la consulta sigue
    # sin IA (volver a pedir la sugerencia → 409). Se pierde si se edita el texto.
    revisada_manualmente: bool = False


class ConsultaDetalle(BaseModel):
    id: uuid.UUID
    numero: int
    fecha_registro: datetime
    fecha_problema: date
    canal_id: int
    canal_codigo: str | None
    area_id: int
    area_codigo: str | None
    modulo_id: int
    modulo_codigo: str | None
    solicitante: str
    asunto: str | None  # solo anonimizado; NULL en las consultas anteriores a la migración 0006
    texto_original: str
    texto_anonimizado: str | None
    anonimizacion: AnonimizacionEntrada
    estado: EstadoConsulta
    operador_id: uuid.UUID
    fecha_cierre: datetime | None
    version: int
    derivaciones: list[DerivacionDetalle]
    respuesta: RespuestaDetalle | None  # la vigente
    respuestas_descartadas: list[RespuestaDescartada] = []  # más reciente primero
    sugerencias: list[SugerenciaDetalle] = []  # T-18: las arma `asistente.service`, más reciente primero


# ---------------------------------------------------------------------------- T-21: acciones del operador
# Textos libres del operador (motivo, respuesta, Nivel 2): pueden traer datos del afiliado. Se guardan en
# las tablas de `consultas` y se muestran a operador y supervisor (mesa compartida), pero nunca van a logs
# ni a auditoría; un 422 no devuelve el valor (`hide_input_in_errors`).
LARGO_MAX_MOTIVO = 2_000
LARGO_MAX_RESPUESTA = 10_000

Motivo = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=LARGO_MAX_MOTIVO),
    AfterValidator(_sin_nul),
]
TextoLargo = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=LARGO_MAX_RESPUESTA),
    AfterValidator(_sin_nul),
]
# `version` del detalle que vio el operador (bloqueo optimista). Opcional: si falta, igual se protege la
# transición con `UPDATE ... WHERE estado AND version` leídos en el mismo pedido.
VersionEsperada = Annotated[int | None, Field(ge=1, le=2_147_483_647)]
CodigoMarca = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9_]{1,50}$")]


class _Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class AccionSugerencia(_Entrada):
    """`PATCH /consultas/{id}/sugerencias/{sid}`."""

    accion: Literal["ACEPTAR", "DESCARTAR"]
    motivo: Motivo | None = None
    version_esperada: VersionEsperada = None


class RevisionAnonimizacion(_Entrada):
    """`PATCH /consultas/{id}/sugerencias/{sid}/anonimizacion` (EX-08)."""

    texto_revisado: TextoLargo
    version_esperada: VersionEsperada = None


class DerivacionCrear(_Entrada):
    """`POST /consultas/{id}/derivaciones`."""

    area_destino_id: IdCatalogo
    motivo: Motivo
    version_esperada: VersionEsperada = None


class RetornoNivel2(_Entrada):
    """`PATCH /consultas/{id}/derivaciones/{did}`."""

    respuesta_nivel_2: TextoLargo
    observacion: Motivo | None = None
    version_esperada: VersionEsperada = None


class RespuestaCrear(_Entrada):
    """`POST /consultas/{id}/respuesta`."""

    texto: TextoLargo
    origen: OrigenRespuesta
    sugerencia_id: uuid.UUID | None = None
    marca_codigo: CodigoMarca | None = None
    motivo: Motivo | None = None
    confirmo_baja_confianza: bool = False
    version_esperada: VersionEsperada = None


class ConsultaModificar(_Entrada):
    """`PATCH /consultas/{id}` (ajuste 2026-12-05): todos los campos opcionales; los que no vienen no se
    tocan. Mismas reglas de formato que el alta. `null` explícito → 422 (ningún campo es anulable)."""

    asunto: Asunto | None = None
    texto: TextoConsulta | None = None
    fecha_problema: date | None = None
    modulo_id: IdCatalogo | None = None
    canal_id: IdCatalogo | None = None
    area_id: IdCatalogo | None = None
    solicitante: Solicitante | None = None
    version_esperada: VersionEsperada = None

    @field_validator(
        "asunto", "texto", "fecha_problema", "modulo_id", "canal_id", "area_id", "solicitante", mode="before"
    )
    @classmethod
    def _no_nulo(cls, valor: object) -> object:
        if valor is None:
            raise ValueError("El campo no puede quedar vacío.")
        return valor


class CierreConsulta(_Entrada):
    """`POST /consultas/{id}/cierre` (cuerpo opcional)."""

    version_esperada: VersionEsperada = None


class Reapertura(_Entrada):
    """`POST /consultas/{id}/reapertura` ("No se resolvió")."""

    motivo: Motivo
    version_esperada: VersionEsperada = None
