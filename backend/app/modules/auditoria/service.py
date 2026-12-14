r"""Servicio de auditoría (RF-23, HU-14; CLAUDE.md principio 7).

`registrar(...)` es la única forma en que los demás módulos escriben en `auditoria`:

- Hace el INSERT con la **sesión del llamador** y un `flush()`, **sin commit**: la fila queda en la
  misma transacción que la acción auditada. Si el llamador hace rollback, no queda registro; si
  hace commit, quedan ambas cosas. La tabla es de solo inserción (REVOKE + triggers, docs/04 "c").
- `accion` debe pertenecer al catálogo cerrado `Accion` (acciones.py).
- `detalle` se guarda en la columna `valor_nuevo` (contexto del evento, o el valor nuevo si la
  acción es un cambio) y `valor_anterior` en su columna. Ambos pasan por `validar_detalle`.

REGLA DE DATOS EN EL DETALLE (sin datos personales, Ley 25.326 / docs/07):
1. Debe ser un dict **plano** con claves de `CLAVES_DETALLE` (lista blanca). Clave desconocida → error.
2. Valores permitidos: `None`, `bool`, números, strings "de código" y listas (≤ 20 elementos) de esos
   escalares. Sin dicts anidados.
   - Enteros: `abs(n) <= MAX_ENTERO` (6 dígitos; 7+ podría ser un DNI).
   - Floats (ninguna clave de la lista blanca los necesita, se toleran para conteos/promedios):
     finitos, `abs(x) <= MAX_ENTERO` **y** con menos de 7 dígitos significativos en su `repr`
     (así no entra un DNI ni como `30111222.0` ni escondido en los decimales, `30.111222`).
3. Un string de código tiene ≤ 200 caracteres y solo `A-Z a-z 0-9 _ . : / -` (validado con
   `fullmatch`: tampoco se acepta un salto de línea final): **sin espacios**, así que no entra texto
   libre (consultas, respuestas, nombres completos) ni emails (`@`).
4. Se quitan los UUID canónicos y las fechas ISO **plausibles** (`AAAA-MM-DD`, año 19xx/20xx,
   mes 01-12, día 01-31), ambos solo si no están pegados a otros dígitos/hex (bordes con
   lookaround), reemplazándolos por un espacio para no unir lo de ambos lados. En lo que queda se
   rechaza:
   - el patrón de N.º de afiliado (`\d{6,10}/\d{2}`, docs/07);
   - cualquier tramo de dígitos unidos por separadores del alfabeto (`. - _ : /`) que sume 7 o más
     dígitos (DNI `30.111.222`, `30/111/222`, `30_111_222`, CUIL, teléfono `381-455-6677`).
   Límite conocido (documentado): una ruta con varios segmentos numéricos cortos separados por `/`
   se cuenta como un único tramo (`/a/123/4567` → 7 dígitos → rechazo). Es falla cerrada: preferimos
   rechazar un código legítimo a auditar un documento; los recursos se identifican por UUID.
   Una fecha ISO pegada a letras (`x2026-12-03`) sí se quita: no puede ocultar dígitos extra
   porque los bordes exigen que no haya dígitos alrededor.
   Residuales que no se pueden cerrar sin perder fechas/UUID legítimos (documentados y probados):
   un DNI que casualmente forma una fecha válida (`20111222` escrito `2011-12-22`) o un valor con
   forma exacta de UUID canónico se aceptan como identificadores opacos. Un hora con fracción
   (`10:15:30.123`, 9 dígitos) se rechaza (falla cerrada).
La misma regla de strings se aplica a `entidad_id`. `entidad` es un nombre técnico (`[a-z_]`).
Los mensajes de error nombran la clave, **nunca el valor** (que podría ser el dato personal).

TEXTO LIBRE: nunca va a auditoría. La clave es `motivo_codigo` (un código de catálogo, p. ej.
`NO_PERTENECE`), no `motivo`: el motivo escrito por un usuario (rechazo, descarte, revisión) se
guarda en la tabla del módulo dueño; a lo sumo se audita su largo (`cantidad`) o un hash en `codigo`.

`ip` inválida (p. ej. el host ficticio de un cliente de pruebas) se guarda como NULL en lugar de
abortar la acción auditada.
"""

import ipaddress
import math
import re
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.auditoria.acciones import Accion
from app.modules.auditoria.models import Auditoria
from app.modules.auditoria.schemas import (
    FiltrosAuditoria,
    PaginaAuditoria,
    Paginacion,
    RegistroAuditoria,
    UsuarioAuditoria,
)

CLAVES_DETALLE = frozenset(
    {
        "motivo_codigo",
        "codigo",
        "perfil",
        "perfil_requerido",
        "metodo",
        "ruta",
        "recurso",
        "estado",
        "estado_anterior",
        "estado_nuevo",
        "servicio",
        "campo",
        "cantidad",
        "numero_version",  # T-12: número de versión de un documento
        "formato",  # T-12: formato de archivo (pdf, jpg, png, csv, txt)
        "conocimiento",  # T-21: PROPUESTO / NO_APLICA / ANONIMIZACION_INCOMPLETA al registrar respuesta
    }
)
MAX_LARGO_STRING = 200
MAX_ELEMENTOS_LISTA = 20
MAX_ENTERO = 999_999  # 7+ dígitos podría ser un DNI

ZONA_ARGENTINA = timezone(timedelta(hours=-3))

_STRING_CODIGO = re.compile(r"[A-Za-z0-9_.:/\-]*")
_UUID = re.compile(
    r"(?<![0-9A-Fa-f])[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
    r"(?![0-9A-Fa-f])"
)
# Solo fechas plausibles (año 19xx/20xx, mes 01-12, día 01-31) y sin dígitos pegados: no sirven de
# escape a un DNI.
_FECHA_ISO = re.compile(r"(?<!\d)(?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])(?!\d)")
_EMAIL = re.compile(r"[^\s@]+@[^\s@]+")
# Dígitos unidos por cualquier separador del alfabeto permitido (`. - _ : /`).
_TRAMO_NUMERICO = re.compile(r"\d(?:[.\-_:/]*\d)*")
_AFILIADO = re.compile(r"\d{6,10}/\d{2}")
_ENTIDAD = re.compile(r"[a-z_]{1,50}")


class AuditoriaInvalida(ValueError):
    """Error de programación al auditar (acción fuera de catálogo o detalle con datos no permitidos).

    El mensaje nunca incluye el valor rechazado.
    """


# ---------------------------------------------------------------------------- validación
def _validar_string(valor: str, campo: str) -> None:
    if len(valor) > MAX_LARGO_STRING:
        raise AuditoriaInvalida(f"El valor de '{campo}' es demasiado largo para auditoría.")
    if _EMAIL.search(valor):
        raise AuditoriaInvalida(f"El valor de '{campo}' parece un email: no se audita.")
    if not _STRING_CODIGO.fullmatch(valor):
        raise AuditoriaInvalida(f"El valor de '{campo}' no es un código (texto libre no permitido).")
    # Se reemplaza por un espacio (fuera del alfabeto) para no unir tramos de ambos lados.
    sin_uuid = _FECHA_ISO.sub(" ", _UUID.sub(" ", valor))
    if _AFILIADO.search(sin_uuid):
        raise AuditoriaInvalida(f"El valor de '{campo}' parece un número de afiliado: no se audita.")
    for tramo in _TRAMO_NUMERICO.findall(sin_uuid):
        if sum(c.isdigit() for c in tramo) >= 7:
            raise AuditoriaInvalida(f"El valor de '{campo}' parece un DNI, CUIL o teléfono: no se audita.")


def _validar_escalar(valor: Any, campo: str) -> None:
    if valor is None or isinstance(valor, bool):
        return
    if isinstance(valor, int):
        if abs(valor) > MAX_ENTERO:
            raise AuditoriaInvalida(f"El valor de '{campo}' parece un documento: no se audita.")
        return
    if isinstance(valor, float):
        if not math.isfinite(valor):
            raise AuditoriaInvalida(f"El valor de '{campo}' no es un número válido.")
        # Dígitos de la mantisa sin ceros decimales finales (`999999.0` cuenta 6, no 7).
        mantisa = repr(valor).split("e")[0]
        if "." in mantisa:
            mantisa = mantisa.rstrip("0").rstrip(".")
        if abs(valor) > MAX_ENTERO or sum(c.isdigit() for c in mantisa) >= 7:
            raise AuditoriaInvalida(f"El valor de '{campo}' parece un documento: no se audita.")
        return
    if isinstance(valor, str):
        _validar_string(valor, campo)
        return
    raise AuditoriaInvalida(f"El tipo del valor de '{campo}' no está permitido en auditoría.")


def validar_detalle(detalle: dict[str, Any] | None) -> dict[str, Any] | None:
    """Aplica la regla del docstring del módulo. Devuelve una copia o lanza `AuditoriaInvalida`."""
    if detalle is None:
        return None
    if not isinstance(detalle, dict):
        raise AuditoriaInvalida("El detalle de auditoría debe ser un objeto plano.")
    limpio: dict[str, Any] = {}
    for clave, valor in detalle.items():
        if not isinstance(clave, str) or clave not in CLAVES_DETALLE:
            raise AuditoriaInvalida("El detalle de auditoría tiene una clave no permitida.")
        if isinstance(valor, list | tuple):
            if len(valor) > MAX_ELEMENTOS_LISTA:
                raise AuditoriaInvalida(f"La lista de '{clave}' es demasiado larga para auditoría.")
            for elemento in valor:
                _validar_escalar(elemento, clave)
            limpio[clave] = list(valor)
        else:
            _validar_escalar(valor, clave)
            limpio[clave] = valor
    return limpio


def _validar_accion(accion: Accion | str) -> Accion:
    try:
        return Accion(accion)
    except ValueError:
        raise AuditoriaInvalida("La acción no pertenece al catálogo de auditoría.") from None


def _normalizar_entidad_id(entidad_id: uuid.UUID | int | str | None) -> str | None:
    if entidad_id is None:
        return None
    if isinstance(entidad_id, uuid.UUID):
        return str(entidad_id)
    if isinstance(entidad_id, bool):
        raise AuditoriaInvalida("El tipo de 'entidad_id' no está permitido en auditoría.")
    if isinstance(entidad_id, int):
        _validar_escalar(entidad_id, "entidad_id")
        return str(entidad_id)
    if isinstance(entidad_id, str):
        _validar_string(entidad_id, "entidad_id")
        return entidad_id
    raise AuditoriaInvalida("El tipo de 'entidad_id' no está permitido en auditoría.")


def _normalizar_ip(ip: str | None) -> str | None:
    if not ip:
        return None
    try:
        return str(ipaddress.ip_address(ip))
    except ValueError:
        return None


# ---------------------------------------------------------------------------- escritura
def registrar(
    session: Session,
    *,
    accion: Accion | str,
    usuario_id: uuid.UUID | None = None,
    entidad: str | None = None,
    entidad_id: uuid.UUID | int | str | None = None,
    detalle: dict[str, Any] | None = None,
    valor_anterior: dict[str, Any] | None = None,
    ip: str | None = None,
) -> None:
    """Inserta un registro de auditoría en la transacción de `session`. **No hace commit.**

    Lanza `AuditoriaInvalida` (antes de tocar la base) si la acción no está en el catálogo o si el
    detalle no cumple la regla de datos.
    """
    accion_valida = _validar_accion(accion)
    if entidad is not None and not _ENTIDAD.fullmatch(entidad):
        raise AuditoriaInvalida("El nombre de 'entidad' no es válido para auditoría.")
    if usuario_id is not None and not isinstance(usuario_id, uuid.UUID):
        raise AuditoriaInvalida("'usuario_id' debe ser un UUID.")
    fila = Auditoria(
        usuario_id=usuario_id,
        ip=_normalizar_ip(ip),
        accion=accion_valida.value,
        entidad=entidad,
        entidad_id=_normalizar_entidad_id(entidad_id),
        valor_anterior=validar_detalle(valor_anterior),
        valor_nuevo=validar_detalle(detalle),
    )
    session.add(fila)
    # flush (no commit): errores de la base aparecen acá y la fila queda en la transacción abierta.
    session.flush()


# ---------------------------------------------------------------------------- lectura
def _con_zona(valor: datetime) -> datetime:
    return valor if valor.tzinfo is not None else valor.replace(tzinfo=ZONA_ARGENTINA)


def _inicio_del_dia(dia: date) -> datetime:
    return datetime.combine(dia, time.min, tzinfo=ZONA_ARGENTINA)


def _nombres(ids: set[uuid.UUID], session: Session) -> dict[uuid.UUID, str]:
    # Import diferido: `seguridad.service` importa este módulo para auditar.
    from app.modules.seguridad.service import nombres_de_usuarios

    return nombres_de_usuarios(session, ids)


def listar_usuarios(session: Session) -> list[UsuarioAuditoria]:
    """Usuarios que aparecen en la auditoría, por nombre (filtro de la pantalla 9)."""
    ids = set(
        session.scalars(select(Auditoria.usuario_id).where(Auditoria.usuario_id.is_not(None)).distinct())
    )
    nombres = _nombres({i for i in ids if i is not None}, session)
    return [UsuarioAuditoria(id=i, nombre=n) for i, n in sorted(nombres.items(), key=lambda x: x[1].lower())]


def listar(session: Session, filtros: FiltrosAuditoria, paginacion: Paginacion) -> PaginaAuditoria:
    """Registros que cumplen los filtros, del más reciente al más antiguo, paginados.

    `desde`/`hasta` como datetime: bordes exactos e inclusivos. Como fecha sola (`date`, hora
    Argentina): `desde` = 00:00 de ese día; `hasta` = todo ese día (`fecha_hora < día+1 00:00`).
    `desde > hasta` → 422 `DATOS_INVALIDOS` (campo `hasta`).
    """
    desde: datetime | None = None
    if isinstance(filtros.desde, datetime):
        desde = _con_zona(filtros.desde)
    elif isinstance(filtros.desde, date):
        desde = _inicio_del_dia(filtros.desde)

    hasta: datetime | None = None  # borde inclusivo (<=)
    hasta_exclusivo: datetime | None = None  # borde exclusivo (<), para fecha sola
    if isinstance(filtros.hasta, datetime):
        hasta = _con_zona(filtros.hasta)
    elif isinstance(filtros.hasta, date):
        hasta_exclusivo = _inicio_del_dia(filtros.hasta + timedelta(days=1))

    if desde is not None and (
        (hasta is not None and desde > hasta) or (hasta_exclusivo is not None and desde >= hasta_exclusivo)
    ):
        raise AppError(
            "DATOS_INVALIDOS", "La fecha 'hasta' no puede ser anterior a 'desde'.", 422, campo="hasta"
        )

    condiciones = []
    if filtros.usuario is not None:
        condiciones.append(Auditoria.usuario_id == filtros.usuario)
    if filtros.accion is not None:
        condiciones.append(Auditoria.accion == filtros.accion.value)
    if desde is not None:
        condiciones.append(Auditoria.fecha_hora >= desde)
    if hasta is not None:
        condiciones.append(Auditoria.fecha_hora <= hasta)
    if hasta_exclusivo is not None:
        condiciones.append(Auditoria.fecha_hora < hasta_exclusivo)

    total = session.scalar(select(func.count()).select_from(Auditoria).where(*condiciones)) or 0
    filas = session.scalars(
        select(Auditoria)
        .where(*condiciones)
        .order_by(Auditoria.fecha_hora.desc(), Auditoria.id.desc())
        .limit(paginacion.tamano)
        .offset((paginacion.pagina - 1) * paginacion.tamano)
    ).all()
    nombres = _nombres({f.usuario_id for f in filas if f.usuario_id is not None}, session)
    items = [
        RegistroAuditoria(
            id=f.id,
            usuario_id=f.usuario_id,
            usuario_nombre=nombres.get(f.usuario_id) if f.usuario_id is not None else None,
            fecha_hora=f.fecha_hora,
            ip=str(f.ip) if f.ip is not None else None,
            accion=f.accion,
            entidad=f.entidad,
            entidad_id=f.entidad_id,
            valor_anterior=f.valor_anterior,
            valor_nuevo=f.valor_nuevo,
        )
        for f in filas
    ]
    return PaginaAuditoria(items=items, total=total, pagina=paginacion.pagina, tamano=paginacion.tamano)
