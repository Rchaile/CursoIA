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
} as const;
