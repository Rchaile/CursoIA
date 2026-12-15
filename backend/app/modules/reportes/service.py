"""Servicio del tablero (HU-11, RF-19/20). `reportes` no tiene tablas: combina lo que calculan
`consultas.service` y `asistente.service`, cada uno sobre las suyas (docs/03)."""

from datetime import date

from sqlalchemy.orm import Session

from app.modules.asistente import service as asistente
from app.modules.consultas import service as consultas
from app.modules.consultas.models import EstadoConsulta, OrigenRespuesta
from app.modules.reportes.schemas import Cantidad, Faltante, Faltantes, Indicadores

MAX_FALTANTES = 50


def _cantidad(parte: int, total: int) -> Cantidad:
    return Cantidad(cantidad=parte, porcentaje=round(100 * parte / total, 1) if total else None)


def indicadores(session: Session, desde: date | None, hasta: date | None) -> Indicadores:
    datos = consultas.indicadores(session, *consultas.rango_de_fechas(desde, hasta))
    total = sum(datos.por_estado.values())
    respondidas = sum(datos.por_origen.values())
    return Indicadores(
        total=total,
        por_estado={e: datos.por_estado.get(e, 0) for e in EstadoConsulta},
        respondidas=respondidas,
        por_origen={o: datos.por_origen.get(o, 0) for o in OrigenRespuesta},
        minutos_medios_respuesta=datos.minutos_medios_respuesta,
        aceptadas=_cantidad(datos.por_origen.get(OrigenRespuesta.ACEPTADA, 0), respondidas),
        derivadas=_cantidad(datos.derivadas, total),
        reabiertas=_cantidad(datos.reabiertas, total),
    )


def faltantes(session: Session, desde: date | None, hasta: date | None) -> Faltantes:
    inicio, fin = consultas.rango_de_fechas(desde, hasta)
    total, filas = asistente.consultas_sin_buena_fuente(session, inicio, fin, MAX_FALTANTES)
    datos = consultas.datos_minimos(session, {cid for cid, _, _ in filas})
    items = [
        Faltante(
            consulta_id=cid,
            numero=datos[cid].numero,
            asunto=datos[cid].asunto,
            estado=datos[cid].estado,
            motivo=motivo,  # type: ignore[arg-type]
            fecha=fecha,
        )
        for cid, motivo, fecha in filas
    ]
    return Faltantes(total=total, items=items)
