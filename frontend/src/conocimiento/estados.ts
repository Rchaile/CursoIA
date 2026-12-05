/** Estados del caso de conocimiento (docs/04, `estado_conocimiento`) con texto + ícono (WCAG 1.4.1). */
import type { CasoConocimiento, EstadoConocimiento } from "../api/tipos";
import { ORIGENES } from "../consultas/acciones";

interface DatosEstado {
  etiqueta: string;
  icono: string;
  /** Sufijo de la clase CSS `insignia--…`. */
  clase: string;
}

const ESTADOS: Record<EstadoConocimiento, DatosEstado> = {
  PROPUESTA: { etiqueta: "Propuesta", icono: "◔", clase: "procesando" },
  PENDIENTE_APROBACION: { etiqueta: "Pendiente de aprobación", icono: "◔", clase: "procesando" },
  APROBADA: { etiqueta: "Aprobada", icono: "✓", clase: "indexada" },
  RECHAZADA: { etiqueta: "Rechazada", icono: "✕", clase: "rechazada" },
  DADA_DE_BAJA: { etiqueta: "Dada de baja", icono: "■", clase: "archivada" },
};

export function datosEstadoCaso(estado: EstadoConocimiento): DatosEstado {
  return ESTADOS[estado] ?? { etiqueta: String(estado), icono: "•", clase: "archivada" };
}

/** Filtros de la bandeja (el backend filtra `PENDIENTE_APROBACION` si no llega `estado`). */
export const FILTROS_ESTADO: readonly { codigo: EstadoConocimiento; etiqueta: string; plural: string }[] = [
  { codigo: "PENDIENTE_APROBACION", etiqueta: "Pendientes", plural: "pendientes de aprobación" },
  { codigo: "APROBADA", etiqueta: "Aprobados", plural: "aprobados" },
  { codigo: "RECHAZADA", etiqueta: "Rechazados", plural: "rechazados" },
  { codigo: "DADA_DE_BAJA", etiqueta: "Dados de baja", plural: "dados de baja" },
];

export function esFiltroEstado(valor: string | null): valor is EstadoConocimiento {
  return FILTROS_ESTADO.some((f) => f.codigo === valor);
}

/** Solo una aprobación sin worker terminado: el asistente todavía no puede usar el caso como [C#]. */
export function pendienteDeIndexar(c: CasoConocimiento): boolean {
  return c.estado === "APROBADA" && !c.indexado;
}

export function revisable(c: CasoConocimiento): boolean {
  return c.estado === "PENDIENTE_APROBACION";
}

/** Origen legible; si falta o es desconocido, "—" o el código tal cual. */
export function origenCaso(origen: string | null): string {
  return origen === null ? "—" : (ORIGENES[origen] ?? origen);
}
