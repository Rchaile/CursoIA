/**
 * Textos de las pantallas 1, 2, 3 y 3b (docs/08 "Mensajes"). Sin jerga técnica ni códigos crudos.
 * Los que no estaban en docs/08 (EX-05, EX-08 sin texto, entrada incompleta, 409) se agregaron allí en T-19.
 */
import { formatearFecha, formatearVigencia } from "./formato";

export const MSJ = {
  generando: (fechaProblema: string) => `Buscando en la documentación vigente al ${formatearFecha(fechaProblema)}…`,
  ex01: "No encontré documentación que respalde una respuesta. Podés registrar tu solución o derivar a Nivel 2.",
  ex03: "El asistente no respondió a tiempo. La consulta quedó guardada como Pendiente de sugerencia. Podés reintentar o resolver a mano.",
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
  cancelado: "Cancelaste la búsqueda. La consulta sigue guardada y podés pedir la sugerencia de nuevo.",
  sinPedir: "Todavía no se pidió una sugerencia para esta consulta.",
  sinSugerencia: "Esta consulta no tiene una sugerencia del asistente para mostrar.",
  bandejaVacia: "No hay consultas abiertas",
  bandejaSinResultados: "No hay consultas que coincidan con los filtros.",
  paginaFueraDeRango: "Esta página ya no tiene consultas (puede que la lista haya cambiado).",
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
  soloLectura: "Solo lectura: las acciones sobre la consulta las realiza un operador.",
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
  largo: (max: number, actual: number) =>
    `Puede tener hasta ${max.toLocaleString("es-AR")} caracteres (tiene ${actual.toLocaleString("es-AR")}).`,
} as const;
