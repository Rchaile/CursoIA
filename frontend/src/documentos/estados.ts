/**
 * Estados de una versión de documento (docs/04, `estado_version`) con texto + ícono (WCAG 1.4.1) y motivos de
 * `PARA_REVISION`. Mapeo acordado para T-14: Procesando = CARGADA o PROCESANDO; Indexada; Para revisión; Archivada.
 */
import type { EstadoVersion } from "../api/tipos";

interface DatosEstado {
  etiqueta: string;
  icono: string;
  /** Sufijo de la clase CSS `insignia--…`. */
  clase: string;
}

const ESTADOS: Record<EstadoVersion, DatosEstado> = {
  CARGADA: { etiqueta: "Procesando", icono: "◔", clase: "procesando" },
  PROCESANDO: { etiqueta: "Procesando", icono: "◔", clase: "procesando" },
  INDEXADA: { etiqueta: "Indexada", icono: "✓", clase: "indexada" },
  PARA_REVISION: { etiqueta: "Para revisión", icono: "⚠", clase: "para_revision" },
  // Sin uso (ADR-009): el cierre automático cambia solo la fecha. Se muestra por si apareciera.
  VIGENCIA_CERRADA: { etiqueta: "Vigencia cerrada", icono: "◻", clase: "archivada" },
  ARCHIVADA: { etiqueta: "Archivada", icono: "■", clase: "archivada" },
};

export function datosEstadoVersion(estado: EstadoVersion): DatosEstado {
  return ESTADOS[estado] ?? { etiqueta: String(estado), icono: "•", clase: "archivada" };
}

/** La versión todavía se está procesando (la pantalla se refresca sola mientras haya alguna así). */
export function enProceso(estado: EstadoVersion): boolean {
  return estado === "CARGADA" || estado === "PROCESANDO";
}

/** Estados desde los que el backend admite la baja (docs/04): no desde PROCESANDO ni ARCHIVADA. */
export function admiteBaja(estado: EstadoVersion): boolean {
  return estado === "CARGADA" || estado === "INDEXADA" || estado === "PARA_REVISION" || estado === "VIGENCIA_CERRADA";
}

/**
 * RESPALDO: textos claros por código de motivo (`motivo_codigo` de la auditoría `VERSION_PROCESADA`, docs/07).
 * La API **no** expone el código: `motivo_revision` ya trae el texto en español del worker y se muestra tal cual.
 * Este mapa solo se usa si llegara un código crudo en lugar del texto (nunca se muestra un código al usuario).
 */
export const MOTIVOS_REVISION: Record<string, string> = {
  SIN_ARCHIVO: "No se encontró el archivo de la versión en el servidor.",
  ILEGIBLE: "No se pudo leer el archivo: está dañado, protegido o tiene un formato no soportado.",
  EXTRACCION_EXCEDIDA: "No se pudo leer el archivo: está dañado, protegido o tiene un formato no soportado.",
  DEMASIADAS_PAGINAS: "El PDF tiene más páginas de las que se pueden indexar.",
  REQUIERE_OCR: "El archivo es una imagen o un PDF escaneado: no se puede leer el texto.",
  TEXTO_INSUFICIENTE: "El documento casi no tiene texto que se pueda leer (puede ser un escaneo o estar vacío).",
  TEXTO_ILEGIBLE: "El texto del documento parece ilegible: la mayoría de los caracteres no son letras.",
  SIN_FRAGMENTOS: "El documento no tiene texto para indexar.",
  ANONIMIZACION_INCOMPLETA: "No se pudieron ocultar con seguridad los datos personales del documento.",
  AGOTADO_IA: "No se pudo indexar después de 3 intentos: el servicio de IA no estaba disponible.",
  AGOTADO_TIMEOUT: "No se pudo indexar después de 3 intentos: el servicio de IA tardó demasiado.",
  AGOTADO_ERROR: "No se pudo indexar después de 3 intentos por un error interno.",
  AGOTADO_INTERRUMPIDO: "No se pudo indexar después de 3 intentos: el procesamiento se interrumpió.",
};

const MOTIVO_SIN_DETALLE = "El documento necesita revisión.";

/** Texto del motivo para la pantalla: el del worker tal cual; un código crudo se traduce; nunca se muestra un código. */
export function textoMotivo(motivo: string | null | undefined): string {
  const t = (motivo ?? "").trim();
  if (!t) return MOTIVO_SIN_DETALLE;
  if (/^[A-Z][A-Z0-9_]*$/.test(t)) return MOTIVOS_REVISION[t] ?? MOTIVO_SIN_DETALLE;
  return t;
}
