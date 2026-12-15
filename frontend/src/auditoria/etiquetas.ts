/** Textos de la pantalla 9: acciones (`Accion`, docs/07), entidades y claves del detalle en lenguaje claro. */

export const ACCIONES: Record<string, string> = {
  LOGIN_OK: "Ingreso",
  LOGIN_FALLIDO: "Ingreso fallido",
  LOGOUT: "Salida",
  LOGIN_SERVICIO_NO_DISPONIBLE: "Ingreso institucional sin servicio",
  ACCESO_DENEGADO: "Acceso denegado",
  CONSULTA_REGISTRADA: "Consulta registrada",
  CONSULTA_MODIFICADA: "Consulta editada",
  CONSULTA_ESTADO_CAMBIADO: "Cambio de estado de la consulta",
  CONSULTA_DERIVADA: "Derivación a Nivel 2",
  RETORNO_NIVEL2_REGISTRADO: "Retorno de Nivel 2",
  RESPUESTA_REGISTRADA: "Respuesta registrada",
  CONSULTA_CERRADA: "Consulta cerrada",
  CONSULTA_REABIERTA: "Respuesta que no resolvió",
  SUGERENCIA_GENERADA: "Sugerencia generada",
  SUGERENCIA_NO_GENERADA: "Sugerencia no generada",
  SUGERENCIA_ACEPTADA: "Sugerencia aceptada",
  SUGERENCIA_DESCARTADA: "Sugerencia descartada",
  ANONIMIZACION_REVISADA: "Anonimización revisada",
  DOCUMENTO_CREADO: "Documento creado",
  VERSION_CARGADA: "Versión cargada",
  VERSION_PROCESADA: "Versión procesada",
  VERSION_REINTENTADA: "Indexación reintentada",
  VERSION_DADA_DE_BAJA: "Versión dada de baja",
  CONOCIMIENTO_PROPUESTO: "Caso propuesto",
  CONOCIMIENTO_APROBADO: "Caso aprobado",
  CONOCIMIENTO_RECHAZADO: "Caso rechazado",
  CONOCIMIENTO_INDEXADO: "Caso indexado",
  CONOCIMIENTO_DADO_DE_BAJA: "Caso dado de baja",
};

const ENTIDADES: Record<string, string> = {
  consulta: "Consulta",
  sugerencia: "Sugerencia",
  respuesta_final: "Respuesta",
  derivacion: "Derivación",
  documento: "Documento",
  documento_version: "Versión de documento",
  conocimiento: "Caso de conocimiento",
  usuario: "Usuario",
  sesion: "Sesión",
};

const CLAVES: Record<string, string> = {
  motivo_codigo: "Motivo",
  codigo: "Código",
  perfil: "Perfil",
  perfil_requerido: "Perfil requerido",
  metodo: "Operación",
  ruta: "Dirección",
  recurso: "Recurso",
  estado: "Estado",
  estado_anterior: "Estado anterior",
  estado_nuevo: "Estado nuevo",
  servicio: "Servicio",
  campo: "Campos",
  cantidad: "Cantidad",
  numero_version: "Versión",
  formato: "Formato",
  conocimiento: "Conocimiento",
};

export function etiquetaAccion(accion: string): string {
  return ACCIONES[accion] ?? accion;
}

export function etiquetaEntidad(entidad: string | null): string {
  return entidad ? (ENTIDADES[entidad] ?? entidad) : "—";
}

/** Pares legibles del detalle; se omiten los vacíos. El backend garantiza que no hay texto libre ni datos personales. */
export function lineasDetalle(valor: Record<string, unknown> | null): [string, string][] {
  return Object.entries(valor ?? {})
    .filter(([, v]) => v !== null && v !== "" && !(Array.isArray(v) && v.length === 0))
    .map(([k, v]) => [CLAVES[k] ?? k, Array.isArray(v) ? v.join(", ") : String(v)]);
}
