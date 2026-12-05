/**
 * Regla de vigencias de `documentacion/service.py::_planificar_vigencia` (docs/04, ADR-009), replicada para
 * avisar ANTES de enviar (heurística 5). El backend es la fuente de verdad: vuelve a validar y responde 409
 * `VIGENCIA_SOLAPADA`. Fechas AAAA-MM-DD (se comparan como texto). Rangos cerrados, como el `EXCLUDE`.
 */
import type { EstadoVersion } from "../api/tipos";

export interface VersionConVigencia {
  id: string;
  numero: number;
  vigencia_desde: string;
  vigencia_hasta: string | null;
  estado: EstadoVersion;
}

export interface Plan<V extends VersionConVigencia> {
  /** Versión abierta que se cerrará automáticamente (y en qué fecha), si corresponde. */
  aCerrar: V | null;
  nuevoHasta: string | null;
  /** Primera versión (por número) que se superpone, con el "hasta" que tendría; `null` si no hay. */
  solapada: { version: V; hasta: string | null } | null;
}

/** "2026-03-01" → "2026-02-28". En UTC para no correr el día por zona horaria. */
export function diaAnterior(fecha: string): string {
  const d = new Date(`${fecha}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - 1);
  return d.toISOString().slice(0, 10);
}

function seSolapan(aDesde: string, aHasta: string | null, bDesde: string, bHasta: string | null): boolean {
  return (bHasta === null || aDesde <= bHasta) && (aHasta === null || bDesde <= aHasta);
}

export function planificarVigencia<V extends VersionConVigencia>(existentes: readonly V[], desde: string, hasta: string | null): Plan<V> {
  const abierta = existentes.find((v) => v.vigencia_hasta === null) ?? null;
  let aCerrar: V | null = null;
  let nuevoHasta: string | null = null;
  if (hasta === null && abierta && abierta.vigencia_desde < desde) {
    aCerrar = abierta;
    nuevoHasta = diaAnterior(desde);
  }
  for (const v of [...existentes].sort((a, b) => a.numero - b.numero)) {
    const vHasta = v === aCerrar ? nuevoHasta : v.vigencia_hasta;
    if (seSolapan(v.vigencia_desde, vHasta, desde, hasta)) return { aCerrar, nuevoHasta, solapada: { version: v, hasta: vHasta } };
  }
  return { aCerrar, nuevoHasta, solapada: null };
}

/**
 * Número de versión del mensaje de `VIGENCIA_SOLAPADA` del backend (`documentacion/service.py`,
 * `_planificar_vigencia`): "…se superpone con la versión {n}[ (dada de baja)] del documento (desde … hasta …)."
 * La API no manda el número aparte; un test fija este formato contra el código del backend.
 */
export function numeroVersionSolapada(mensaje: string): number | null {
  const m = /se superpone con la versión ([0-9]+)(?![0-9])/.exec(mensaje);
  return m?.[1] ? Number(m[1]) : null;
}
