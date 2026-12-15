/**
 * Textos de las pantallas 1, 2, 3 y 3b (docs/08 "Mensajes"). Sin jerga técnica ni códigos crudos.
 * Los que no estaban en docs/08 (EX-05, EX-08 sin texto, entrada incompleta, 409) se agregaron allí en T-19.
 */
import { formatearFecha, formatearVigencia } from "./formato";

export const MSJ = {
  generando: (fechaProblema: string) => `Buscando en la documentación vigente al ${formatearFecha(fechaProblema)}…`,
  ex01: "No encontré documentación que respalde una respuesta. Podés registrar tu solución o derivar a Nivel 2.",
  ex03: "El asistente no respondió a tiempo. La consulta quedó guardada como Pendiente de sugerencia. Podés reintentar o resolver a mano.",
  /** EX-03 al volver a pedir en EN_ANALISIS: la consulta no cambia de estado y la sugerencia anterior queda. */
  ex03EnAnalisis:
    "El asistente no respondió a tiempo. La consulta sigue en análisis y la sugerencia anterior se conserva: podés volver a intentarlo, resolverla a mano o derivarla.",
  ex05: "Las fuentes encontradas no dicen lo mismo. Revisá las citas antes de usar la respuesta.",
  ex06: (version: number | null, desde: string | null, hasta: string | null) =>
    version === null
      ? "No hay una versión vigente para la fecha del problema. Te muestro la más cercana."
      : `No hay una versión vigente para la fecha del problema. Te muestro la más cercana (v${version}, vigente ${formatearVigencia(desde, hasta)}).`,
  rf11: (version: number, actual: number) =>
    `Esta respuesta usa la versión ${version}, vigente a la fecha del problema. La versión actual es la ${actual}.`,
  ex07: "Confianza baja: revisá la respuesta antes de usarla. Quedará marcada para control del supervisor.",
  ex08SinTexto:
    "La sugerencia quedó en revisión: no pudimos asegurar que no contenga datos de afiliados, por eso no se muestra.",
  ex10: (modulo: string) => `La consulta corresponde al módulo ${modulo}, que todavía no está en el asistente.`,
  entradaIncompleta:
    "No pudimos ocultar con seguridad todos los datos personales del texto, así que la consulta no se envió al asistente. Quedó en revisión de anonimización.",
  conflictoConcurrente: "Otra persona modificó esta consulta mientras tanto. Actualizamos la pantalla con los datos más recientes.",
  estadoNoAdmite:
    "Esta consulta ya no admite pedir una sugerencia porque cambió de estado. Actualizamos la pantalla con los datos más recientes.",
  noAdmiteRepedir:
    "El asistente no puede volver a sugerir para esta consulta: ya tiene una sugerencia que se puede usar o su texto se revisó a mano. Podés resolverla a mano o derivarla.",
  cancelado: "Cancelaste la búsqueda. La consulta sigue guardada y podés pedir la sugerencia de nuevo.",
  sinPedir: "Todavía no se pidió una sugerencia para esta consulta.",
  sinSugerencia: "Esta consulta no tiene una sugerencia del asistente para mostrar.",
  bandejaVacia: "No hay consultas abiertas",
  bandejaSinResultados: "No hay consultas que coincidan con los filtros.",
  paginaFueraDeRango: "Esta página ya no tiene consultas (puede que la lista haya cambiado).",
  accionNoDisponible: (numero: number) => `La consulta #${numero} cambió y ya no admite esa acción. Actualizamos la lista.`,
  copiado: "Sugerencia copiada al portapapeles.",
  noCopiado: "No se pudo copiar. Seleccioná el texto y copialo a mano.",
  // T-22: pantallas 4 y 5 (resolución, derivación, cierre y revisión de anonimización).
  descartada: "La sugerencia del asistente se descartó.",
  recargado: "Actualizamos la pantalla con los datos más recientes.",
  otroOperador: "Otro operador modificó esta consulta. Actualizamos la pantalla con los datos más recientes; revisala antes de seguir.",
  ex08: "Revisá los datos resaltados antes de usar la respuesta: no pudimos asegurar que no contenga datos de afiliados.",
  revisionEntrada:
    "Corregí el texto anonimizado: reemplazá o borrá los datos personales que hayan quedado (nombres, documentos, teléfonos, direcciones). El texto original no cambia.",
  marcasSinResolver: "Todavía quedan fragmentos marcados con ⟦ ⟧. Reemplazalos o borralos antes de guardar.",
  anonimizacionInsegura:
    "El texto todavía puede contener datos de afiliados (por ejemplo, un nombre o un documento). Revisalo y volvé a intentar: no se guardó nada.",
  confirmacionRequerida: "Marcá la casilla para confirmar que revisaste la respuesta.",
  igualASugerencia: "El texto es igual al de la sugerencia. Cambialo, o usá la sugerencia con «Usar».",
  respuestaCopiada: "Respuesta copiada al portapapeles.",
  soloLectura: "Solo lectura: esta consulta la registró otra persona y la atiende un operador.",
  sinAcciones: {
    ABIERTA: "Pedí una sugerencia para empezar a resolver la consulta.",
    CERRADA: "La consulta está cerrada.",
  } as Partial<Record<string, string>>,
  exito: {
    usar: "Respuesta registrada con la sugerencia. La consulta quedó Respondida.",
    corregir: "Respuesta corregida registrada. La consulta quedó Respondida.",
    manual: "Respuesta manual registrada. La consulta quedó Respondida.",
    nivel2: "Respuesta de Nivel 2 registrada. La consulta quedó Respondida.",
    descartar: "Sugerencia descartada.",
    derivar: (area: string) => `Consulta derivada a ${area}.`,
    retorno: "Retorno de Nivel 2 registrado. La consulta volvió a En análisis.",
    cerrar: (numero: number) => `Consulta #${numero} cerrada.`,
    reabrir: (numero: number) =>
      `La consulta #${numero} volvió a En análisis. Si falta información, agregala con «Editar» antes de pedir otra sugerencia.`,
    revisarSugerencia: "Revisión guardada. La sugerencia ya se puede usar.",
    revisarEntrada: "Texto anonimizado corregido. La consulta pasó a En análisis.",
    conocimiento: " Se propuso como caso para la base de conocimiento (queda pendiente de aprobación).",
  },
  obligatorio: {
    texto: "Escribí la respuesta.",
    motivo: "Escribí el motivo.",
    marca: "Elegí la marca de resolución.",
    area: "Elegí el área de Nivel 2.",
    respuestaNivel2: "Escribí la respuesta de Nivel 2.",
    textoRevisado: "Escribí el texto revisado.",
  },
  // Ajuste 2026-12-05: edición de la consulta (PATCH /consultas/{id}).
  edicion: {
    sinCambios: "No cambiaste ningún dato.",
    avisoDescarte:
      "Cambiaste el texto, la fecha del problema o el módulo: al guardar, la sugerencia actual se descarta y vas a poder pedir una nueva.",
    notaDescarte: "Si cambiás el texto, la fecha del problema o el módulo, la sugerencia actual se descarta.",
    notaTexto: "Si cambiás el texto, se vuelve a anonimizar antes de enviarse al asistente.",
    conflicto:
      "Otro operador modificó esta consulta mientras la editabas. Actualizá para ver los datos más recientes: los cambios que no guardaste se pierden.",
    noEditable: "La consulta cambió de estado y ya no se puede editar. Actualizá para ver los datos más recientes.",
    exito: "Consulta actualizada.",
    exitoDescarte: "Consulta actualizada. La sugerencia anterior se descartó: podés pedir una nueva.",
    exitoRevision:
      "Consulta actualizada. No pudimos ocultar con seguridad todos los datos personales del texto nuevo: quedó en revisión de anonimización.",
  },
  largo: (max: number, actual: number) =>
    `Puede tener hasta ${max.toLocaleString("es-AR")} caracteres (tiene ${actual.toLocaleString("es-AR")}).`,
} as const;
