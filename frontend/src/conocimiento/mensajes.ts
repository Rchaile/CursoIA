/** Textos de la pantalla 6 (docs/08, tabla de mensajes). */

/** El backend puede mandar `null` (consulta de origen sin número): nunca se muestra "n.º null". */
export const SIN_NUMERO = "sin número";
export const refConsulta = (n: number | null) => (n === null ? "una consulta sin número" : `la consulta n.º ${n}`);
export const nombrePersona = (p: { nombre: string | null }) => p.nombre ?? "Usuario";

export const MSJ_CONOC = {
  cargando: "Cargando los casos de la bandeja de aprobación…",
  errorLista: "No pudimos cargar la bandeja de aprobación",
  sinPermiso: "La bandeja de aprobación es para Supervisores y Referentes.",
  vacioPendientes: "No hay casos pendientes de aprobación.",
  vacioOtros: (plural: string) => `No hay casos ${plural}.`,
  paginaFueraDeRango: "Esta página ya no tiene casos (puede que la lista haya cambiado).",
  propia: "No podés aprobar ni rechazar un caso que redactaste vos: lo tiene que revisar otra persona (segregación de funciones).",
  segregacion: (accion: "aprobar" | "rechazar") =>
    `No podés ${accion} un caso que redactaste vos (segregación de funciones). Pedile a otra persona de la mesa que lo revise.`,
  yaRevisado: "Este caso ya fue revisado por otra persona. Actualizamos la lista.",
  motivoObligatorio: "Escribí el motivo del rechazo.",
  motivoSinTexto: "El motivo tiene que incluir al menos un carácter visible.",
  motivoConDatos:
    "No pudimos quitar del todo los datos personales del motivo. Reescribilo sin nombres ni números de documento y volvé a intentar: no se rechazó nada.",
  avisoDatos: "No escribas datos personales (nombres, DNI, teléfonos): el motivo se anonimiza antes de guardarse.",
  aprobado: (n: number | null, indexado: boolean) =>
    indexado
      ? `Caso de ${refConsulta(n)} aprobado.`
      : `Caso de ${refConsulta(n)} aprobado. Queda pendiente de indexar: el asistente lo va a poder usar cuando termine.`,
  rechazado: (n: number | null) => `Caso de ${refConsulta(n)} rechazado. El motivo quedó registrado, anonimizado.`,
  pendienteIndexar: "Pendiente de indexar",
  indexado: "Indexado",
  explicacionIndexar: "El asistente todavía no usa este caso: se habilita cuando termina la indexación.",
} as const;
