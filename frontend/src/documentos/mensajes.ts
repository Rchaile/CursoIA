/** Textos de la pantalla 7 · Documentos (docs/08 "Mensajes"). Sin códigos ni jerga técnica. */
import { formatearFecha, formatearVigencia } from "../consultas/formato";

export const INTERVALO_SONDEO_S = 5;

export const MSJ_DOC = {
  soloReferente: "Solo los referentes pueden gestionar los documentos.",
  cargando: "Cargando documentos…",
  errorLista: "No pudimos cargar los documentos",
  vacio: "Todavía no hay documentos cargados. Creá el primero para que el asistente pueda citarlo.",
  paginaFueraDeRango: "Esta página ya no tiene documentos (puede que la lista haya cambiado).",
  sinVersiones: "Todavía no tiene versiones cargadas: el asistente no lo usa.",
  procesando: `Hay versiones procesándose. La lista se actualiza sola cada ${INTERVALO_SONDEO_S} segundos.`,
  noSePudoActualizar: "No pudimos actualizar la lista. Se muestran los últimos datos; probá con «Actualizar».",
  terminada: (numero: number, titulo: string, estado: string) => `La versión ${numero} de «${titulo}» quedó ${estado}.`,
  queHacerRevision:
    "El asistente no usa esta versión. Si se interrumpió o falló la IA, continuá la indexación. Si no, podés cargar una versión corregida (con una fecha de inicio posterior, la anterior se cierra sola) o darla de baja.",
  bajaEnProceso: "Se podrá dar de baja cuando termine de procesarse.",

  // Nuevo documento
  seccionFalta: "Elegí la sección del documento.",
  tipoFalta: "Elegí el tipo de documento.",
  tituloFalta: "Ingresá el título del documento.",
  tituloLargo: (max: number, actual: number) => `El título puede tener hasta ${max} caracteres (tiene ${actual}).`,
  documentoCreado: (titulo: string) =>
    `Se creó el documento «${titulo}». Cargá ahora su primera versión, o cancelá para hacerlo más tarde.`,

  // Cargar versión
  ayudaArchivo: "PDF, JPG, PNG, CSV o TXT, hasta 20 MB.",
  avisoImagen:
    "Es una imagen: AIMA todavía no puede leer texto de imágenes (no hay OCR), así que la versión quedará Para revisión y el asistente no la usará. Si podés, cargá un PDF con texto.",
  desdeFalta: "Ingresá desde cuándo rige la versión.",
  fechaInvalida: "Ingresá una fecha válida.",
  hastaInvertida: "«Vigente hasta» no puede ser anterior a «Vigente desde».",
  ayudaHasta: "Dejalo vacío si rige hasta nuevo aviso.",
  cierreAutomatico: (numero: number, desde: string, cierre: string) =>
    `Al guardar, la versión ${numero} (vigente desde ${formatearFecha(desde)}) se cerrará automáticamente el ${formatearFecha(cierre)}.`,
  solapada: (numero: number, archivada: boolean, desde: string, hasta: string | null) =>
    `Las fechas se superponen con la versión ${numero}${archivada ? " (dada de baja)" : ""}, vigente ${formatearVigencia(desde, hasta)}. Elegí otras fechas: las versiones de un documento no pueden cruzarse${archivada ? " y las dadas de baja siguen ocupando su período" : ""}.`,
  solapadaGenerica:
    "Las fechas se superponen con otra versión de este documento (las dadas de baja también ocupan su período). Elegí otras fechas.",
  duplicado:
    "Este archivo ya está cargado como versión de algún documento (aunque se haya dado de baja). Si cambió el contenido, elegí el archivo actualizado.",
  demasiadoGrande: "El archivo supera los 20 MB. Reducilo o dividilo y volvé a intentar.",
  contenidoNoCoincide:
    "El contenido del archivo no corresponde a su extensión (por ejemplo, un .pdf que en realidad es otro tipo de archivo). Exportalo de nuevo en el formato correcto.",
  documentoNoExiste: "Este documento ya no existe. Actualizá la lista.",
  subiendo: (nombre: string, tamano: string) => `Subiendo «${nombre}» (${tamano})…`,
  versionCargada: (numero: number, titulo: string) =>
    `Versión ${numero} de «${titulo}» cargada. Se está procesando: en unos segundos va a quedar Indexada o Para revisión.`,
  versionCerrada: (numero: number | null, fecha: string) =>
    numero === null
      ? ` La versión anterior se cerró automáticamente el ${formatearFecha(fecha)}.`
      : ` La versión ${numero} se cerró automáticamente el ${formatearFecha(fecha)}.`,

  avisoCierre: (cerrada: number | null, fecha: string, nueva: number) =>
    cerrada === null
      ? `La versión anterior se cerró automáticamente el ${formatearFecha(fecha)} al cargar la versión ${nueva}.`
      : `La versión ${cerrada} se cerró automáticamente el ${formatearFecha(fecha)} al cargar la versión ${nueva}.`,

  reintentoOk: (numero: number, titulo: string) =>
    `La versión ${numero} de «${titulo}» volvió a la cola: se indexa desde el principio. Va a quedar Indexada o Para revisión.`,

  // Baja
  tituloBaja: (numero: number) => `¿Dar de baja la versión ${numero}?`,
  bajaOk: (numero: number, titulo: string) => `Versión ${numero} de «${titulo}» dada de baja: quedó Archivada y el asistente ya no la usa.`,
};
