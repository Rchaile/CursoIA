import type { EstadoConsulta } from "../api/tipos";

/** Estados de la consulta (docs/04) con texto e ícono: el estado nunca se comunica solo por color. */
export const ESTADOS: readonly { codigo: EstadoConsulta; etiqueta: string; icono: string }[] = [
  { codigo: "ABIERTA", etiqueta: "Abierta", icono: "○" },
  { codigo: "PENDIENTE_SUGERENCIA", etiqueta: "Pendiente de sugerencia", icono: "◔" },
  { codigo: "EN_ANALISIS", etiqueta: "En análisis", icono: "◑" },
  { codigo: "REVISION_ANONIMIZACION", etiqueta: "En revisión de anonimización", icono: "⚠" },
  { codigo: "DERIVADA", etiqueta: "Derivada a Nivel 2", icono: "↗" },
  { codigo: "RESPONDIDA", etiqueta: "Respondida", icono: "✓" },
  { codigo: "CERRADA", etiqueta: "Cerrada", icono: "■" },
];

export function datosEstado(codigo: EstadoConsulta): { etiqueta: string; icono: string } {
  return ESTADOS.find((e) => e.codigo === codigo) ?? { etiqueta: codigo, icono: "•" };
}

export function esEstadoConsulta(valor: string | null): valor is EstadoConsulta {
  return ESTADOS.some((e) => e.codigo === valor);
}

/** Estados en los que se puede pedir una sugerencia (docs/05, `ESTADO_NO_ADMITE_SUGERENCIA`). */
export function admiteSugerencia(estado: EstadoConsulta): boolean {
  return estado === "ABIERTA" || estado === "PENDIENTE_SUGERENCIA";
}

/** Marcas de resolución (catálogo `MARCA_RESOLUCION`, seed). Si llega un código nuevo se muestra tal cual. */
const MARCAS: Record<string, string> = {
  SIN_DOCUMENTACION: "Sin documentación",
  RESOLUCION_MANUAL: "Resolución manual",
  RESOLUCION_NIVEL_2: "Resolución de Nivel 2",
  FUERA_DE_ALCANCE: "Fuera de alcance",
  CONTROL_SUPERVISOR: "Control de supervisor",
};

export function etiquetaMarca(codigo: string | null): string {
  if (!codigo) return "—";
  return MARCAS[codigo] ?? codigo;
}
