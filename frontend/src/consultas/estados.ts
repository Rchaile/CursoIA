import type { EstadoConsulta, SugerenciaDetalle } from "../api/tipos";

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

/**
 * Sugerencia que todavía sirve para responder (misma regla que `_utilizable` del backend, docs/05):
 * `ACEPTADA`, o `GENERADA` con texto, revisada (EX-08) y sin EX-01.
 */
export function sugerenciaUtilizable(s: SugerenciaDetalle): boolean {
  if (s.estado === "ACEPTADA") return true;
  return s.estado === "GENERADA" && !!s.texto && s.anonimizacion_ok && !s.sin_informacion;
}

/**
 * Se puede pedir una sugerencia (docs/05 "Contrato central", `ESTADO_NO_ADMITE_SUGERENCIA`): en `ABIERTA` o
 * `PENDIENTE_SUGERENCIA` siempre; en `EN_ANALISIS` solo si la entrada no se revisó a mano
 * (`anonimizacion.revisada_manualmente`) y ninguna sugerencia es utilizable (ajuste 2026-12-05: re-pedido
 * tras EX-01, EX-10 o un descarte). Si igual llega un 409, la pantalla avisa y recarga (respaldo).
 */
export function admiteSugerencia(c: {
  estado: EstadoConsulta;
  sugerencias: readonly SugerenciaDetalle[];
  anonimizacion?: { revisada_manualmente?: boolean };
}): boolean {
  if (c.estado === "ABIERTA" || c.estado === "PENDIENTE_SUGERENCIA") return true;
  if (c.estado === "EN_ANALISIS") return !c.anonimizacion?.revisada_manualmente && !c.sugerencias.some(sugerenciaUtilizable);
  return false;
}

/** Estados en los que el operador puede editar la consulta (`PATCH /consultas/{id}`, docs/05). */
export const ESTADOS_EDITABLES: readonly EstadoConsulta[] = ["ABIERTA", "PENDIENTE_SUGERENCIA", "EN_ANALISIS"];

export function admiteEdicion(estado: EstadoConsulta): boolean {
  return ESTADOS_EDITABLES.includes(estado);
}

/** Sugerencias que una edición de texto, fecha o módulo descarta (`GENERADA`/`ACEPTADA`, docs/05). */
export function sugerenciasVigentes(sugerencias: readonly SugerenciaDetalle[]): SugerenciaDetalle[] {
  return sugerencias.filter((s) => s.estado === "GENERADA" || s.estado === "ACEPTADA");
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
