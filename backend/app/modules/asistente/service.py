"""Servicio del asistente: genera la sugerencia RAG de una consulta (T-18; docs/05, docs/06, docs/07).

FLUJO (`solicitar_sugerencia`), en **una** transacción que se confirma al final:
1. `consultas.obtener_para_actuar` (mesa compartida: cualquier OPERADOR; otro perfil → 403; inexistente
   → 404). Se admite desde `ABIERTA` o `PENDIENTE_SUGERENCIA` (reintento) y, desde el 2026-12-05
   (decisión de la desarrolladora), desde `EN_ANALISIS` **solo si la anterior no sirvió**
   (`_admite_repedir`): no hay sugerencia (p. ej. EX-10, que no guarda fila), o ninguna está `ACEPTADA`
   ni `GENERADA` utilizable (con texto, revisada y sin EX-01). Una entrada revisada a mano
   (`revisada_manualmente`) sigue sin IA (docs/05). Otro caso → 409 `ESTADO_NO_ADMITE_SUGERENCIA`.
   Al guardar la nueva, las anteriores `GENERADA` que no sirvieron pasan a `DESCARTADA` en la misma
   transacción (auditoría `SUGERENCIA_DESCARTADA`, `motivo_codigo=SUGERENCIA_REEMPLAZADA`) y la `version`
   de la consulta sube aunque no cambie de estado (bloqueo optimista: dos re-pedidos a la vez → uno 409).
   Un EX-03 o EX-10 en el re-pedido no guarda fila ni descarta nada: la consulta sigue `EN_ANALISIS`.
   El estado manda: `reintento` solo se registra en el log.
2. **EX-10**: módulo fuera del piloto → `EN_ANALISIS`, `sin_informacion`, aviso `FUERA_DE_ALCANCE`. No
   se llama a la IA.
3. **Anonimización de entrada incompleta** (decisión de la desarrolladora, 2026-12-04): el texto no va a
   la IA y la consulta pasa a `REVISION_ANONIMIZACION` (`motivo_codigo=ANONIMIZACION_INCOMPLETA`).
4. Recuperación por `RecuperadorInterface` con `texto_anonimizado` (truncado a 2000), `fecha_problema`
   y el módulo. La vigencia la resuelve el recuperador en SQL (principio 2). `k_fragmentos`,
   `umbral_recuperacion` y `umbral_confianza` salen de `parametros` si tienen un valor válido; si no,
   los defaults (3, 0.45, 0.55). `k_conocimiento` (T-23, default 2, docs/04 `parametros`): casos de
   conocimiento `APROBADA` e indexados del módulo, con el mismo umbral (docs/06); van al prompt como
   `C1..Cn`, se validan como las `F#` y en la respuesta llevan `consulta_origen_numero` (y `similares`).
5. **EX-01**: sin hallazgos → "No encontré documentación que sustente una respuesta", sin llamar al LLM.
6. Prompt delimitado (`prompt.py`) → `gateway_ia.generar` (max_tokens 120, ADR-003 b).
7. **EX-03**: cualquier `IAError` del embedding o de la generación (timeout, circuito abierto, respuesta
   inválida) → `PENDIENTE_SUGERENCIA` (si ya estaba, queda igual). No se guarda sugerencia.
8. Citas validadas contra las refs enviadas; sin cita válida o `SIN_INFORMACION` → EX-01. Confianza
   determinística; `< umbral_confianza` → `BAJA_CONFIANZA` + `requiere_confirmacion` (**EX-07**). EX-05
   (`CONFLICTO_FUENTES`) con la heurística de docs/06 y EX-06 (`VERSION_NO_VIGENTE_A_LA_FECHA`) si alguna
   fuente enviada viene marcada por el recuperador.
9. **EX-08**: `anonimizar(salida, "salida", texto_original=<original de la consulta>)`; si no es seguro,
   se guarda con los tramos marcados `⟦…⟧`, `anonimizacion_ok=false` y la consulta pasa a
   `REVISION_ANONIMIZACION`. Nunca se libera sola. Desde `PENDIENTE_SUGERENCIA` esa transición no existe
   en docs/04 (duda abierta): la consulta queda `PENDIENTE_SUGERENCIA` y el texto no se devuelve.
10. Bien → `EN_ANALISIS`.

PRIVACIDAD: a la IA (embedding y prompt) solo llega `texto_anonimizado`; `solicitante` y `texto_original`
nunca (el original solo se usa localmente para la doble pasada). Los casos de conocimiento, si llegan,
se re-anonimizan antes del prompt (y se descartan si no quedan completos). Logs y auditoría: códigos,
cantidades y motivos; nunca texto.

AUDITORÍA (misma transacción): `transicionar` audita `CONSULTA_ESTADO_CAMBIADO`; además
`SUGERENCIA_GENERADA` (hay fila en `sugerencias`: OK, EX-01, EX-08) o `SUGERENCIA_NO_GENERADA` (EX-03,
EX-10, entrada incompleta). Detalle: `estado`, `codigo` (resultado), `cantidad` (reemplazos de la
anonimización de salida) y `motivo_codigo` (motivos de anonimización en EX-08; si no, los avisos).

DEPENDENCIAS PROVISORIAS: `modulos` (documentacion), `parametros` (administracion) y los metadatos de
fragmentos para el detalle se leen con funciones aisladas hasta que esos módulos expongan su servicio
(mismo criterio que `consultas/service.py`).

SESIÓN: sincrónica dentro de un flujo `async`. Los `SET LOCAL` de HNSW que fija el recuperador duran
hasta el commit/rollback de esta misma transacción (solo afectan escaneos HNSW). La conexión queda
retenida mientras se espera al gateway (hasta `IA_TIMEOUT_S`): aceptable en el piloto (pool 5+5).
"""

import logging
import math
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import Conflicto
from app.modules.documentacion.service import versiones_actuales
from app.gateway_ia import Generacion, IAError, Mensaje, obtener_gateway
from app.modules.anonimizacion.service import anonimizar, marcar_sospechosos
from app.modules.asistente import prompt as P
from app.modules.asistente.models import EstadoSugerencia, FuenteCitada, Sugerencia
from app.modules.asistente.schemas import (
    AnonimizacionSalida,
    FuenteCitadaDetalle,
    FuenteSugerencia,
    SugerenciaDetalle,
    SugerenciaRespuesta,
    Tokens,
)
from app.modules.auditoria.acciones import Accion
from app.modules.auditoria.service import registrar
from app.modules.conocimiento import service as conocimiento
from app.modules.consultas import service as consultas
from app.modules.consultas.models import EstadoConsulta
from app.modules.seguridad.schemas import UsuarioAutenticado
from app.recuperador import (
    AVISO_VERSION_NO_VIGENTE,
    K_FRAGMENTOS,
    UMBRAL_RECUPERACION,
    ConsultaRecuperacion,
    Hallazgo,
    PgvectorRecuperador,
    RecuperadorInterface,
)

log = logging.getLogger("aima.asistente")

E = EstadoConsulta
ESTADOS_ADMITIDOS = frozenset({E.ABIERTA, E.PENDIENTE_SUGERENCIA})
ESTADOS_REPEDIR = frozenset({E.EN_ANALISIS})  # solo si la anterior no sirvió (`_admite_repedir`)
MOTIVO_REEMPLAZO = "SUGERENCIA_REEMPLAZADA"  # motivo_codigo de la auditoría
MOTIVO_DESCARTE_REEMPLAZO = "Reemplazada por una nueva sugerencia"  # sugerencias.motivo_descarte

UMBRAL_CONFIANZA = 0.55  # docs/06 / docs/04 `parametros`
K_CONOCIMIENTO_DEFECTO = 2  # docs/04 `parametros` (T-23)
LARGO_RESUMEN_SIMILAR = 120
MAX_TOKENS_GENERACION = 120  # ADR-003 b
TEMPERATURA = 0.1
DIFERENCIA_CONFLICTO = 0.05  # EX-05 (heurística MVP, docs/06)

AVISO_BAJA_CONFIANZA = "BAJA_CONFIANZA"
AVISO_CONFLICTO = "CONFLICTO_FUENTES"
AVISO_IA_NO_DISPONIBLE = "IA_NO_DISPONIBLE"
AVISO_FUERA_DE_ALCANCE = "FUERA_DE_ALCANCE"

MENSAJE_SIN_INFORMACION = "No encontré documentación que sustente una respuesta."
MENSAJE_FUERA_DE_ALCANCE = "La consulta corresponde a un módulo que está fuera del alcance del piloto."

# Resultados (códigos de auditoría y de log).
R_OK = "OK"
R_EX01 = "EX-01"
R_EX03 = "EX-03"
R_EX08 = "EX-08"
R_EX10 = "EX-10"
R_ENTRADA_INCOMPLETA = "ANONIMIZACION_INCOMPLETA"

# motivo_codigo de la transición de estado.
MOTIVO_TRANSICION = {
    R_EX01: "SIN_DOCUMENTACION",
    R_EX03: "IA_NO_DISPONIBLE",
    R_EX08: "ANONIMIZACION_SALIDA_INCOMPLETA",
    R_EX10: "FUERA_DE_ALCANCE",
    R_ENTRADA_INCOMPLETA: "ANONIMIZACION_INCOMPLETA",
}

Generador = Callable[[Sequence[Mensaje]], Awaitable[Generacion]]
FabricaRecuperador = Callable[[Session], RecuperadorInterface]


@dataclass(frozen=True, slots=True)
class Parametros:
    k_fragmentos: int = K_FRAGMENTOS
    umbral_recuperacion: float = UMBRAL_RECUPERACION
    umbral_confianza: float = UMBRAL_CONFIANZA
    k_conocimiento: int = K_CONOCIMIENTO_DEFECTO


@dataclass(slots=True)
class _Fuente:
    ref: str
    hallazgo: Hallazgo
    prompt: P.FuentePrompt


@dataclass(slots=True)
class _Resultado:
    codigo: str
    estado_destino: EstadoConsulta | None
    texto: str | None = None
    sin_informacion: bool = False
    confianza: float | None = None
    avisos: list[str] = field(default_factory=list)
    anonimizacion_ok: bool = True
    entidades_salida: list[str] = field(default_factory=list)
    reemplazos_salida: int = 0
    motivos_salida: tuple[str, ...] = ()
    fuentes: list[_Fuente] = field(default_factory=list)
    citadas: tuple[str, ...] = ()
    generacion: Generacion | None = None
    persistir: bool = False
    liberar_texto: bool = True


# ---------------------------------------------------------------------------- dependencias inyectables
def crear_recuperador(session: Session) -> RecuperadorInterface:
    return PgvectorRecuperador(session)


async def generar_texto(mensajes: Sequence[Mensaje]) -> Generacion:
    return await obtener_gateway().generar(mensajes, TEMPERATURA, MAX_TOKENS_GENERACION)


def modelo_embedding() -> str:
    return obtener_gateway().modelo_emb


# ---------------------------------------------------------------------------- dependencias de otros módulos
def _modulo(session: Session, modulo_id: int) -> tuple[str, bool]:
    """PROVISORIO — TODO(deuda): reemplazar por una función de servicio de `documentacion`.

    `modulos` es de `documentacion` (sin función de servicio). Devuelve (código, en_piloto)."""
    from app.modules.documentacion.models import Modulo

    fila = session.execute(
        select(Modulo.codigo, Modulo.en_piloto).where(Modulo.id == modulo_id)
    ).one_or_none()
    if fila is None:
        return "", False
    return fila.codigo, bool(fila.en_piloto)


def _numero(valor: Any, *, entero: bool) -> float | None:
    if isinstance(valor, bool) or not isinstance(valor, int | float):
        return None
    if not math.isfinite(valor):
        return None
    if entero and (not float(valor).is_integer()):
        return None
    return valor


def leer_parametros(session: Session) -> Parametros:
    """PROVISORIO — TODO(deuda): reemplazar por `administracion.service` cuando exista.

    `parametros` es de `administracion` (sin `service`). Valor ausente o inválido → default."""
    from app.modules.administracion.models import Parametro

    claves = ("k_fragmentos", "umbral_recuperacion", "umbral_confianza", "k_conocimiento")
    filas = dict(
        session.execute(select(Parametro.clave, Parametro.valor).where(Parametro.clave.in_(claves))).all()
    )
    base = Parametros()
    k = _numero(filas.get("k_fragmentos"), entero=True)
    umbral = _numero(filas.get("umbral_recuperacion"), entero=False)
    confianza = _numero(filas.get("umbral_confianza"), entero=False)
    k_c = _numero(filas.get("k_conocimiento"), entero=True)
    invalidos = [
        clave
        for clave, ok in (
            ("k_fragmentos", k is not None and 1 <= k <= 10),
            ("umbral_recuperacion", umbral is not None and -1 <= umbral <= 1),
            ("umbral_confianza", confianza is not None and 0 <= confianza <= 1),
            ("k_conocimiento", k_c is not None and 0 <= k_c <= 10),
        )
        if clave in filas and not ok
    ]
    if invalidos:
        log.warning("parámetros inválidos, se usan los valores por defecto (%s)", ",".join(invalidos))
    return Parametros(
        k_fragmentos=int(k) if k is not None and 1 <= k <= 10 else base.k_fragmentos,
        umbral_recuperacion=float(umbral)
        if umbral is not None and -1 <= umbral <= 1
        else base.umbral_recuperacion,
        umbral_confianza=float(confianza)
        if confianza is not None and 0 <= confianza <= 1
        else base.umbral_confianza,
        k_conocimiento=int(k_c) if k_c is not None and 0 <= k_c <= 10 else base.k_conocimiento,
    )


# ---------------------------------------------------------------------------- flujo principal
async def solicitar_sugerencia(
    session: Session,
    consulta_id: uuid.UUID,
    usuario: UsuarioAutenticado,
    contexto: consultas.ContextoPedido,
    *,
    reintento: bool = False,
    recuperador: RecuperadorInterface | None = None,
    generador: Generador | None = None,
) -> SugerenciaRespuesta:
    """Genera la sugerencia de la consulta (flujo en el docstring del módulo) y confirma la transacción.

    - La conexión a la base queda retenida (transacción abierta) mientras se espera al gateway de IA,
      hasta `IA_TIMEOUT_S` por llamada. Aceptable en el piloto; a revisar si crece la concurrencia.
    - Un EX-03 repetido desde `PENDIENTE_SUGERENCIA` no transiciona: la consulta no cambia de estado ni de
      `version` (solo se audita `SUGERENCIA_NO_GENERADA`).
    - Un texto que no se libera (EX-08 desde `PENDIENTE_SUGERENCIA`) no se persiste.
    """
    inicio = time.perf_counter()
    consulta = consultas.obtener_para_actuar(session, consulta_id, usuario, contexto)
    estado_actual = consulta.estado
    anon_entrada: dict[str, Any] = consulta.entidades_detectadas or {}
    repedir = estado_actual in ESTADOS_REPEDIR
    if repedir:
        if anon_entrada.get("revisada_manualmente"):
            raise Conflicto(
                "ESTADO_NO_ADMITE_SUGERENCIA",
                "La consulta tiene el texto revisado a mano: se resuelve sin sugerencia o se deriva.",
                campo="estado",
            )
        if not _admite_repedir(session, consulta_id):
            raise Conflicto(
                "ESTADO_NO_ADMITE_SUGERENCIA",
                "La consulta ya tiene una sugerencia utilizable: descartala si querés pedir otra.",
                campo="estado",
            )
    elif estado_actual not in ESTADOS_ADMITIDOS:
        raise Conflicto(
            "ESTADO_NO_ADMITE_SUGERENCIA",
            "La consulta no admite pedir una sugerencia en su estado actual.",
            campo="estado",
        )
    # Copias locales: `transicionar` expira el objeto.
    version = consulta.version
    fecha_problema = consulta.fecha_problema
    modulo_id = consulta.modulo_id
    texto_anon = consulta.texto_anonimizado or ""
    texto_original = consulta.texto_original
    entidades_entrada = [str(e) for e in anon_entrada.get("entidades", [])]

    try:
        resultado = await _resolver(
            session,
            fecha_problema=fecha_problema,
            modulo_id=modulo_id,
            texto_anon=texto_anon,
            texto_original=texto_original,
            entrada_completa=bool(anon_entrada.get("completo", False)) and bool(texto_anon.strip()),
            recuperador=recuperador or crear_recuperador(session),
            generador=generador or generar_texto,
        )
        estado_final = _aplicar_estado(session, consulta_id, estado_actual, version, resultado, usuario.id)
        if repedir and resultado.persistir:
            if estado_final == estado_actual:
                # Sin transición no hubo `UPDATE ... WHERE version`: se sube igual (bloqueo optimista, así
                # dos re-pedidos simultáneos no guardan dos sugerencias: el segundo recibe 409).
                consultas.tocar_version(session, consulta_id, version_esperada=version, usuario_id=usuario.id)
            _reemplazar_anteriores(session, consulta_id, estado_final, usuario.id)
        sugerencia_id = (
            _persistir(session, consulta_id, resultado, usuario.id) if resultado.persistir else None
        )
        _auditar(session, consulta_id, sugerencia_id, estado_final, resultado, usuario.id)
        casos = conocimiento.origen_de_casos(
            session, {f.hallazgo.id for f in resultado.fuentes if f.hallazgo.tipo == "conocimiento"}
        )
        session.commit()
    except Exception:
        session.rollback()
        raise

    ms = int((time.perf_counter() - inicio) * 1000)
    log.info(
        "sugerencia procesada",
        extra={
            "evento": "asistente.sugerencia",
            "resultado": resultado.codigo,
            "reintento": reintento,
            "ms": ms,
        },
    )
    return _respuesta(sugerencia_id, estado_final, resultado, entidades_entrada, ms, casos)


async def _resolver(
    session: Session,
    *,
    fecha_problema: Any,
    modulo_id: int,
    texto_anon: str,
    texto_original: str,
    entrada_completa: bool,
    recuperador: RecuperadorInterface,
    generador: Generador,
) -> _Resultado:
    codigo_modulo, en_piloto = _modulo(session, modulo_id)
    if not en_piloto:
        return _Resultado(
            R_EX10,
            E.EN_ANALISIS,
            texto=MENSAJE_FUERA_DE_ALCANCE,
            sin_informacion=True,
            avisos=[AVISO_FUERA_DE_ALCANCE],
        )
    if not entrada_completa:
        return _Resultado(
            R_ENTRADA_INCOMPLETA, E.REVISION_ANONIMIZACION, anonimizacion_ok=False, liberar_texto=False
        )

    params = leer_parametros(session)
    consulta_ia = P.truncar_consulta(texto_anon)
    try:
        hallazgos = await recuperador.buscar(
            ConsultaRecuperacion(
                texto=consulta_ia,
                fecha_problema=fecha_problema,
                modulo_id=modulo_id,
                k_fragmentos=params.k_fragmentos,
                k_conocimiento=params.k_conocimiento,
                umbral=params.umbral_recuperacion,
            )
        )
    except IAError:
        return _ex03()

    fuentes = _fuentes(hallazgos)
    if not fuentes:
        return _sin_informacion(fuentes=[], generacion=None)

    mensajes = P.armar_mensajes(codigo_modulo, fecha_problema, [f.prompt for f in fuentes], consulta_ia)
    try:
        generacion = await generador(mensajes)
    except IAError:
        return _ex03()

    citas = P.validar_citas(generacion.texto, [f.ref for f in fuentes])
    if citas.sin_informacion:
        return _sin_informacion(fuentes=fuentes, generacion=generacion)

    sim_max = max(f.hallazgo.score for f in fuentes)
    confianza = P.calcular_confianza(sim_max, P.cobertura_citas(citas.texto), citas.invalidas, citas.total)
    avisos = _avisos(fuentes, citas.validas, confianza, params.umbral_confianza)

    salida = anonimizar(citas.texto, "salida", texto_original=texto_original)
    comun: dict[str, Any] = {
        "sin_informacion": False,
        "confianza": confianza,
        "avisos": avisos,
        "entidades_salida": list(salida.entidades),
        "reemplazos_salida": sum(salida.cantidades.values()),
        "fuentes": fuentes,
        "citadas": citas.validas,
        "generacion": generacion,
        "persistir": True,
    }
    if not salida.completo:
        return _Resultado(
            R_EX08,
            E.REVISION_ANONIMIZACION,
            texto=marcar_sospechosos(salida.texto),
            anonimizacion_ok=False,
            motivos_salida=salida.motivos,
            **comun,
        )
    return _Resultado(R_OK, E.EN_ANALISIS, texto=salida.texto, **comun)


def _utilizable(s: Sugerencia) -> bool:
    """Sirve para responder: `ACEPTADA`, o `GENERADA` con texto, revisada (EX-08) y sin EX-01."""
    if s.estado == EstadoSugerencia.ACEPTADA:
        return True
    return (
        s.estado == EstadoSugerencia.GENERADA
        and s.texto is not None
        and bool(s.anonimizacion_ok)
        and not s.sin_informacion
    )


def _admite_repedir(session: Session, consulta_id: uuid.UUID) -> bool:
    """`EN_ANALISIS`: se puede volver a pedir si ninguna sugerencia de la consulta es utilizable (no hay
    ninguna —EX-10 no guarda fila—, la última fue EX-01, o las que hay están `DESCARTADA`)."""
    sugerencias = session.scalars(
        select(Sugerencia)
        .where(Sugerencia.consulta_id == consulta_id)
        .execution_options(populate_existing=True)
    ).all()
    return not any(_utilizable(s) for s in sugerencias)


def _reemplazar_anteriores(
    session: Session, consulta_id: uuid.UUID, estado_consulta: EstadoConsulta, usuario_id: uuid.UUID
) -> None:
    """Re-pedido con fila nueva: las `GENERADA` anteriores (que no sirvieron, ya validado) → `DESCARTADA`,
    con `UPDATE ... WHERE estado = GENERADA` y auditoría en la misma transacción. Un texto que el
    anonimizador marcó inseguro (`anonimizacion_ok = false`) no se conserva en la fila descartada
    (`texto = NULL`), igual que en el descarte del operador y en la edición de la consulta."""
    session.execute(
        update(Sugerencia)
        .where(
            Sugerencia.consulta_id == consulta_id,
            Sugerencia.estado == EstadoSugerencia.GENERADA,
            Sugerencia.anonimizacion_ok.is_(False),
        )
        .values(texto=None)
        .execution_options(synchronize_session=False)
    )
    filas = (
        session.execute(
            update(Sugerencia)
            .where(Sugerencia.consulta_id == consulta_id, Sugerencia.estado == EstadoSugerencia.GENERADA)
            .values(
                estado=EstadoSugerencia.DESCARTADA,
                motivo_descarte=MOTIVO_DESCARTE_REEMPLAZO,
                modificado_por=usuario_id,
                modificado_en=func.now(),
            )
            .returning(Sugerencia.id)
            .execution_options(synchronize_session=False)
        )
        .scalars()
        .all()
    )
    for sugerencia_id in filas:
        registrar(
            session,
            accion=Accion.SUGERENCIA_DESCARTADA,
            usuario_id=usuario_id,
            entidad="sugerencia",
            entidad_id=sugerencia_id,
            valor_anterior={"estado": EstadoSugerencia.GENERADA.value},
            detalle={
                "estado": estado_consulta.value,
                "estado_anterior": EstadoSugerencia.GENERADA.value,
                "estado_nuevo": EstadoSugerencia.DESCARTADA.value,
                "motivo_codigo": MOTIVO_REEMPLAZO,
            },
        )


def _ex03() -> _Resultado:
    return _Resultado(R_EX03, E.PENDIENTE_SUGERENCIA, avisos=[AVISO_IA_NO_DISPONIBLE], liberar_texto=False)


def _sin_informacion(*, fuentes: list[_Fuente], generacion: Generacion | None) -> _Resultado:
    return _Resultado(
        R_EX01,
        E.EN_ANALISIS,
        texto=MENSAJE_SIN_INFORMACION,
        sin_informacion=True,
        fuentes=fuentes,
        generacion=generacion,
        persistir=True,
    )


def _vigencia(md: dict[str, Any] | Any) -> str:
    desde = md.get("vigencia_desde")
    hasta = md.get("vigencia_hasta")
    if desde is None and hasta is None:
        return ""
    return f"{desde.isoformat() if desde else ''}/{hasta.isoformat() if hasta else ''}"


def _fuentes(hallazgos: Sequence[Hallazgo]) -> list[_Fuente]:
    """Asigna F1..Fn a los fragmentos y C1..Cn a los casos. Los casos de conocimiento se re-anonimizan
    (su `respuesta` puede traer datos personales) y se descartan si no quedan completos."""
    fuentes: list[_Fuente] = []
    nf = nc = 0
    for h in hallazgos:
        md = h.metadatos
        if h.tipo == "fragmento":
            nf += 1
            ref = f"F{nf}"
            fp = P.FuentePrompt(
                ref=ref,
                texto=h.texto,
                documento=str(md.get("titulo") or ""),
                seccion=str(md.get("seccion") or ""),
                version=md.get("version"),
                vigencia=_vigencia(md),
            )
        else:
            respuesta = anonimizar(h.texto, "entrada")
            pregunta = anonimizar(str(md.get("pregunta") or ""), "entrada")
            if not (respuesta.completo and pregunta.completo):
                continue
            nc += 1
            ref = f"C{nc}"
            fp = P.FuentePrompt(ref=ref, texto=respuesta.texto, pregunta=pregunta.texto)
        fuentes.append(_Fuente(ref, h, fp))
    return fuentes


def _avisos(
    fuentes: Sequence[_Fuente],
    citadas: Sequence[str],
    confianza: float,
    umbral_confianza: float,
) -> list[str]:
    avisos: list[str] = []
    if any(AVISO_VERSION_NO_VIGENTE in f.hallazgo.avisos for f in fuentes):
        avisos.append(AVISO_VERSION_NO_VIGENTE)  # EX-06
    # EX-05: las 2 mejor puntuadas, de documentos distintos, ambas citadas y con sim casi igual.
    fragmentos = sorted(
        (f for f in fuentes if f.hallazgo.tipo == "fragmento"), key=lambda f: -f.hallazgo.score
    )
    if len(fragmentos) >= 2:
        a, b = fragmentos[0], fragmentos[1]
        if (
            a.hallazgo.metadatos.get("documento_id") != b.hallazgo.metadatos.get("documento_id")
            and a.ref in citadas
            and b.ref in citadas
            and abs(a.hallazgo.score - b.hallazgo.score) < DIFERENCIA_CONFLICTO
        ):
            avisos.append(AVISO_CONFLICTO)
    if confianza < umbral_confianza:
        avisos.append(AVISO_BAJA_CONFIANZA)  # EX-07
    return avisos


# ---------------------------------------------------------------------------- estado, persistencia, auditoría
def _aplicar_estado(
    session: Session,
    consulta_id: uuid.UUID,
    actual: EstadoConsulta,
    version: int,
    resultado: _Resultado,
    usuario_id: uuid.UUID,
) -> EstadoConsulta:
    destino = resultado.estado_destino
    if destino is None or destino == actual:
        return actual
    if not consultas.transicion_valida(actual, destino) or (
        # ADR-016: EX-08 desde PENDIENTE_SUGERENCIA no transiciona aunque la tabla tenga la arista
        # PENDIENTE_SUGERENCIA → REVISION_ANONIMIZACION (que existe solo para la edición de la consulta).
        actual == E.PENDIENTE_SUGERENCIA and destino == E.REVISION_ANONIMIZACION
    ):
        # EX-03 desde EN_ANALISIS (no hay arista a PENDIENTE_SUGERENCIA) y EX-08 desde
        # PENDIENTE_SUGERENCIA: no se libera nada y la consulta queda donde estaba.
        resultado.liberar_texto = False
        return actual
    return consultas.transicionar(
        session,
        consulta_id,
        destino,
        usuario_id=usuario_id,
        version_esperada=version,
        motivo_codigo=MOTIVO_TRANSICION.get(resultado.codigo),
    )


def _decimal(valor: float | None) -> Decimal | None:
    return None if valor is None else Decimal(str(round(valor, 3)))


def _persistir(session: Session, consulta_id: uuid.UUID, r: _Resultado, usuario_id: uuid.UUID) -> uuid.UUID:
    g = r.generacion
    sugerencia = Sugerencia(
        consulta_id=consulta_id,
        # Texto no liberado (EX-08 desde PENDIENTE_SUGERENCIA): no se persiste, así el detalle tampoco lo muestra.
        texto=r.texto if r.liberar_texto else None,
        confianza=_decimal(r.confianza),
        sin_informacion=r.sin_informacion,
        version_modelo=g.modelo if g else None,
        modelo_embedding=modelo_embedding(),
        anonimizacion_ok=r.anonimizacion_ok,
        avisos=list(r.avisos),
        tokens_entrada=g.tokens_in if g else None,
        tokens_salida=g.tokens_out if g else None,
        tiempo_ms=g.ms if g else None,
        creado_por=usuario_id,
    )
    session.add(sugerencia)
    session.flush()
    citadas = set(r.citadas) if not r.sin_informacion else set()
    for f in r.fuentes:
        es_fragmento = f.hallazgo.tipo == "fragmento"
        session.add(
            FuenteCitada(
                sugerencia_id=sugerencia.id,
                fragmento_id=f.hallazgo.id if es_fragmento else None,
                conocimiento_id=None if es_fragmento else f.hallazgo.id,
                relevancia=_decimal(min(max(f.hallazgo.score, 0.0), 1.0)),
                citada_por_modelo=f.ref in citadas,
                ref=f.ref,
                creado_por=usuario_id,
            )
        )
    session.flush()
    return sugerencia.id


def _auditar(
    session: Session,
    consulta_id: uuid.UUID,
    sugerencia_id: uuid.UUID | None,
    estado_final: EstadoConsulta,
    r: _Resultado,
    usuario_id: uuid.UUID,
) -> None:
    motivos = list(r.motivos_salida) if r.codigo == R_EX08 else list(r.avisos)
    registrar(
        session,
        accion=Accion.SUGERENCIA_GENERADA if sugerencia_id is not None else Accion.SUGERENCIA_NO_GENERADA,
        usuario_id=usuario_id,
        entidad="sugerencia" if sugerencia_id is not None else "consulta",
        entidad_id=sugerencia_id or consulta_id,
        detalle={
            "estado": estado_final.value,
            "codigo": r.codigo,
            "cantidad": r.reemplazos_salida,
            "motivo_codigo": motivos,
        },
    )


# ---------------------------------------------------------------------------- respuesta
def _fuente_respuesta(f: _Fuente, casos: dict[uuid.UUID, tuple[int | None, str]]) -> FuenteSugerencia:
    md = f.hallazgo.metadatos
    if f.hallazgo.tipo == "fragmento":
        version_id = md.get("version_id")
        return FuenteSugerencia(
            ref=f.ref,
            tipo="FRAGMENTO",
            documento=md.get("titulo"),
            seccion=md.get("seccion"),
            version=md.get("version"),
            vigencia=_vigencia(md) or None,
            version_actual=md.get("version_actual"),
            version_id=version_id if isinstance(version_id, uuid.UUID) else None,
            vigente_a_la_fecha=md.get("vigente_a_la_fecha"),
        )
    return FuenteSugerencia(
        ref=f.ref, tipo="CONOCIMIENTO", consulta_origen_numero=casos.get(f.hallazgo.id, (None, ""))[0]
    )


def _similares(
    fuentes: Sequence[_Fuente], citadas: set[str], casos: dict[uuid.UUID, tuple[int | None, str]]
) -> list[dict[str, object]]:
    """HU-10: casos de conocimiento citados, con el número de la consulta de origen y un resumen corto
    de la pregunta **anonimizada** (re-anonimizada al armar el prompt)."""
    similares: list[dict[str, object]] = []
    for f in fuentes:
        if f.hallazgo.tipo != "conocimiento" or f.ref not in citadas:
            continue
        numero = casos.get(f.hallazgo.id, (None, ""))[0]
        resumen = f.prompt.pregunta.strip()
        if len(resumen) > LARGO_RESUMEN_SIMILAR:
            resumen = resumen[: LARGO_RESUMEN_SIMILAR - 1].rstrip() + "…"
        similares.append({"numero": numero, "resumen": resumen})
    return similares


def _respuesta(
    sugerencia_id: uuid.UUID | None,
    estado_final: EstadoConsulta,
    r: _Resultado,
    entidades_entrada: list[str],
    ms: int,
    casos: dict[uuid.UUID, tuple[int | None, str]] | None = None,
) -> SugerenciaRespuesta:
    liberar = r.liberar_texto
    casos = casos or {}
    entidades = list(dict.fromkeys([*entidades_entrada, *r.entidades_salida]))
    citadas = set(r.citadas) if not r.sin_informacion else set()
    g = r.generacion
    return SugerenciaRespuesta(
        sugerencia_id=sugerencia_id,
        estado_consulta=estado_final,
        texto_sugerido=r.texto if liberar else None,
        sin_informacion=r.sin_informacion,
        confianza=r.confianza,
        requiere_confirmacion=AVISO_BAJA_CONFIANZA in r.avisos,
        anonimizacion=AnonimizacionSalida(ok=r.anonimizacion_ok, entidades=entidades),
        avisos=list(r.avisos),
        fuentes=[_fuente_respuesta(f, casos) for f in r.fuentes if f.ref in citadas] if liberar else [],
        similares=_similares(r.fuentes, citadas, casos) if liberar else [],
        clasificacion_sugerida=None,
        modelo=g.modelo if g else None,
        tokens=Tokens(entrada=g.tokens_in, salida=g.tokens_out) if g else None,
        tiempo_procesamiento_ms=ms,
    )


# ---------------------------------------------------------------------------- detalle de la consulta
def _vigente_en(md: dict[str, Any], fecha: date | None) -> bool | None:
    """Determinístico (SQL/Python, sin LLM): la vigencia de la versión contiene la fecha del problema."""
    desde, hasta = md.get("vigencia_desde"), md.get("vigencia_hasta")
    if fecha is None or desde is None:
        return None
    return desde <= fecha and (hasta is None or fecha <= hasta)


def sugerencias_de_consulta(
    session: Session, consulta_id: uuid.UUID, fecha_problema: date | None = None
) -> list[SugerenciaDetalle]:
    """Para `GET /consultas/{id}` (lo llama `consultas.service`). Más reciente primero.

    `ref` sale de la columna `fuentes_citadas.ref` (NULL en filas previas a la migración 0005)."""
    sugerencias = session.scalars(
        select(Sugerencia)
        .where(Sugerencia.consulta_id == consulta_id)
        .order_by(Sugerencia.creado_en.desc(), Sugerencia.id)
    ).all()
    if not sugerencias:
        return []
    fuentes = session.scalars(
        select(FuenteCitada)
        .where(FuenteCitada.sugerencia_id.in_([s.id for s in sugerencias]))
        .order_by(FuenteCitada.relevancia.desc().nulls_last(), FuenteCitada.id)
    ).all()
    metadatos = _metadatos_fragmentos(session, {f.fragmento_id for f in fuentes if f.fragmento_id})
    casos = conocimiento.origen_de_casos(session, {f.conocimiento_id for f in fuentes if f.conocimiento_id})
    actuales = versiones_actuales(session, {m["version_id"] for m in metadatos.values()})
    por_sugerencia: dict[uuid.UUID, list[FuenteCitadaDetalle]] = {}
    for f in fuentes:
        md = metadatos.get(f.fragmento_id) if f.fragmento_id else None
        extra: dict[str, Any] = {}
        if md:
            extra = {
                "version_actual": actuales.get(md["version_id"]),
                "vigente_a_la_fecha": _vigente_en(md, fecha_problema),
            }
        elif f.conocimiento_id:
            extra = {"consulta_origen_numero": casos.get(f.conocimiento_id, (None, ""))[0]}
        por_sugerencia.setdefault(f.sugerencia_id, []).append(
            FuenteCitadaDetalle(
                ref=f.ref,
                tipo="FRAGMENTO" if f.fragmento_id else "CONOCIMIENTO",
                fragmento_id=f.fragmento_id,
                conocimiento_id=f.conocimiento_id,
                relevancia=float(f.relevancia) if f.relevancia is not None else None,
                citada_por_modelo=f.citada_por_modelo,
                **(md or {}),
                **extra,
            )
        )
    return [
        SugerenciaDetalle(
            id=s.id,
            creado_en=s.creado_en,
            texto=s.texto,
            sin_informacion=s.sin_informacion,
            confianza=float(s.confianza) if s.confianza is not None else None,
            requiere_confirmacion=AVISO_BAJA_CONFIANZA in (s.avisos or []),
            anonimizacion_ok=s.anonimizacion_ok,
            avisos=list(s.avisos or []),
            estado=s.estado,
            version_modelo=s.version_modelo,
            fuentes=por_sugerencia.get(s.id, []),
        )
        for s in sugerencias
    ]


def _metadatos_fragmentos(session: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
    """PROVISORIO — TODO(deuda): reemplazar por una función de servicio de `documentacion`.

    Fragmentos, versiones y documentos son de `documentacion` (sin función de servicio)."""
    if not ids:
        return {}
    from app.modules.documentacion.models import Documento, DocumentoVersion, Fragmento, Seccion

    filas = session.execute(
        select(
            Fragmento.id,
            Documento.titulo,
            Seccion.nombre.label("seccion"),
            DocumentoVersion.id.label("version_id"),
            DocumentoVersion.numero,
            DocumentoVersion.vigencia_desde,
            DocumentoVersion.vigencia_hasta,
        )
        .join(DocumentoVersion, DocumentoVersion.id == Fragmento.version_id)
        .join(Documento, Documento.id == DocumentoVersion.documento_id)
        .join(Seccion, Seccion.id == Documento.seccion_id)
        .where(Fragmento.id.in_(ids))
    ).all()
    return {
        f.id: {
            "documento": f.titulo,
            "seccion": f.seccion,
            "version": f.numero,
            "version_id": f.version_id,
            "vigencia_desde": f.vigencia_desde,
            "vigencia_hasta": f.vigencia_hasta,
        }
        for f in filas
    }


# ---------------------------------------------------------------------------- acciones del operador (T-21)
# `EstadoSugerencia` (importado arriba) se expone desde acá para que otros módulos no importen `models`.
# Las orquesta `consultas.service` (estado de la consulta, auditoría, commit); acá solo se toca la tabla
# `sugerencias`, que es de este módulo. Las escrituras usan `UPDATE ... WHERE estado/condición esperada`
# (0 filas → el llamador responde 409 `CONFLICTO_CONCURRENTE`). Nunca se loguea texto.
@dataclass(frozen=True, slots=True)
class SugerenciaParaAccion:
    id: uuid.UUID
    estado: EstadoSugerencia
    texto: str | None
    sin_informacion: bool
    anonimizacion_ok: bool
    baja_confianza: bool


def obtener_para_accion(
    session: Session, consulta_id: uuid.UUID, sugerencia_id: uuid.UUID
) -> SugerenciaParaAccion | None:
    """La sugerencia si existe **y** es de esa consulta; si no, `None` (el llamador responde 404)."""
    s = session.scalar(
        select(Sugerencia)
        .where(Sugerencia.id == sugerencia_id, Sugerencia.consulta_id == consulta_id)
        .execution_options(populate_existing=True)
    )
    if s is None:
        return None
    return SugerenciaParaAccion(
        id=s.id,
        estado=s.estado,
        texto=s.texto,
        sin_informacion=s.sin_informacion,
        anonimizacion_ok=s.anonimizacion_ok,
        baja_confianza=AVISO_BAJA_CONFIANZA in (s.avisos or []),
    )


def vigentes_de_consulta(session: Session, consulta_id: uuid.UUID) -> list[SugerenciaParaAccion]:
    """Sugerencias `GENERADA`/`ACEPTADA` de la consulta (las que una edición de la consulta descarta)."""
    filas = session.scalars(
        select(Sugerencia)
        .where(
            Sugerencia.consulta_id == consulta_id,
            Sugerencia.estado.in_((EstadoSugerencia.GENERADA, EstadoSugerencia.ACEPTADA)),
        )
        .order_by(Sugerencia.creado_en, Sugerencia.id)
        .execution_options(populate_existing=True)
    ).all()
    return [
        SugerenciaParaAccion(
            id=s.id,
            estado=s.estado,
            texto=s.texto,
            sin_informacion=s.sin_informacion,
            anonimizacion_ok=s.anonimizacion_ok,
            baja_confianza=AVISO_BAJA_CONFIANZA in (s.avisos or []),
        )
        for s in filas
    ]


def cambiar_estado(
    session: Session,
    sugerencia_id: uuid.UUID,
    *,
    desde: frozenset[EstadoSugerencia],
    hacia: EstadoSugerencia,
    usuario_id: uuid.UUID,
    motivo_descarte: str | None = None,
    borrar_texto: bool = False,
) -> bool:
    """`estado` → `hacia` solo si sigue en `desde`. `False` si no tocó la fila (concurrencia).
    `borrar_texto`: deja `texto = NULL` (descarte de una EX-08 sin revisar: el marcado no se conserva)."""
    valores: dict[str, Any] = {"estado": hacia, "modificado_por": usuario_id, "modificado_en": func.now()}
    if hacia == EstadoSugerencia.DESCARTADA:
        valores["motivo_descarte"] = motivo_descarte
    if borrar_texto:
        valores["texto"] = None
    resultado = session.execute(
        update(Sugerencia)
        .where(Sugerencia.id == sugerencia_id, Sugerencia.estado.in_(desde))
        .values(**valores)
        .execution_options(synchronize_session=False)
    )
    return resultado.rowcount == 1  # type: ignore[attr-defined]


def guardar_revision_anonimizacion(
    session: Session, sugerencia_id: uuid.UUID, texto_revisado: str, *, usuario_id: uuid.UUID
) -> bool:
    """EX-08: reemplaza el texto marcado por el revisado (ya re-anonimizado y seguro, lo valida el
    llamador) y pone `anonimizacion_ok = true`. El texto marcado no se conserva en ningún lado.
    `False` si la sugerencia ya no estaba pendiente de revisión."""
    resultado = session.execute(
        update(Sugerencia)
        .where(
            Sugerencia.id == sugerencia_id,
            Sugerencia.anonimizacion_ok.is_(False),
            Sugerencia.texto.is_not(None),
            Sugerencia.estado == EstadoSugerencia.GENERADA,
        )
        .values(
            texto=texto_revisado,
            anonimizacion_ok=True,
            modificado_por=usuario_id,
            modificado_en=func.now(),
        )
        .execution_options(synchronize_session=False)
    )
    return resultado.rowcount == 1  # type: ignore[attr-defined]


def descartar_pendientes(session: Session, consulta_id: uuid.UUID, *, usuario_id: uuid.UUID) -> int:
    """Resolución manual (HU-18): las sugerencias `GENERADA`/`ACEPTADA` de la consulta pasan a
    `DESCARTADA` (el motivo queda en la respuesta final). Devuelve cuántas cambió."""
    resultado = session.execute(
        update(Sugerencia)
        .where(
            Sugerencia.consulta_id == consulta_id,
            Sugerencia.estado.in_((EstadoSugerencia.GENERADA, EstadoSugerencia.ACEPTADA)),
        )
        .values(estado=EstadoSugerencia.DESCARTADA, modificado_por=usuario_id, modificado_en=func.now())
        .execution_options(synchronize_session=False)
    )
    return int(resultado.rowcount or 0)  # type: ignore[attr-defined]


def descartar_por_reapertura(session: Session, consulta_id: uuid.UUID, *, usuario_id: uuid.UUID) -> None:
    """La respuesta no resolvió el problema: ninguna sugerencia anterior queda utilizable, así se puede
    pedir otra. Incluye la `CORREGIDA`. **Sin commit.**"""
    session.execute(
        update(Sugerencia)
        .where(Sugerencia.consulta_id == consulta_id, Sugerencia.estado != EstadoSugerencia.DESCARTADA)
        .values(
            estado=EstadoSugerencia.DESCARTADA,
            motivo_descarte="No resolvió el problema",
            modificado_por=usuario_id,
            modificado_en=func.now(),
        )
        .execution_options(synchronize_session=False)
    )


# ---------------------------------------------------------------------------- indicadores (T-27, módulo `reportes`)
def consultas_sin_buena_fuente(
    session: Session, inicio: datetime | None, fin: datetime | None, limite: int
) -> tuple[int, list[tuple[uuid.UUID, str, datetime]]]:
    """Consultas cuya **última** sugerencia, pedida en `[inicio, fin)`, no encontró documentación o tuvo
    confianza baja (RF-20). Devuelve el total y las `limite` más recientes `(consulta_id, motivo, fecha)`."""
    orden = func.row_number().over(
        partition_by=Sugerencia.consulta_id, order_by=(Sugerencia.creado_en.desc(), Sugerencia.id)
    )
    ultimas = select(
        Sugerencia.consulta_id,
        Sugerencia.creado_en,
        Sugerencia.sin_informacion,
        Sugerencia.avisos.contains(["BAJA_CONFIANZA"]).label("baja"),
        orden.label("orden"),
    )
    if inicio is not None:
        ultimas = ultimas.where(Sugerencia.creado_en >= inicio)
    if fin is not None:
        ultimas = ultimas.where(Sugerencia.creado_en < fin)
    u = ultimas.subquery()
    faltantes = select(u).where(u.c.orden == 1, u.c.sin_informacion.is_(True) | u.c.baja.is_(True))
    total = session.scalar(select(func.count()).select_from(faltantes.subquery())) or 0
    filas = session.execute(faltantes.order_by(u.c.creado_en.desc()).limit(limite)).all()
    return total, [
        (f.consulta_id, "SIN_DOCUMENTACION" if f.sin_informacion else "BAJA_CONFIANZA", f.creado_en)
        for f in filas
    ]
