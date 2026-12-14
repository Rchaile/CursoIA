/**
 * MOCK de la documentación (docs/05) para `npm run dev` sin backend. Datos sintéticos, en memoria (se pierden al
 * recargar). Reproduce los códigos y mensajes de `app/modules/documentacion/service.py` y del worker (T-13).
 *
 * Cómo provocar cada caso en la demo:
 * - Carga OK: cualquier PDF/CSV/TXT → "Procesando" ~6 s y después "Indexada" (la pantalla se refresca sola).
 * - Para revisión: una imagen (PNG/JPG, sin OCR), un archivo cuyo nombre contenga "escaneado", o "largo"
 *   (motivo con "Página N: …" al inicio, como lo escribe el worker).
 * - Duplicado: volver a subir el mismo archivo (mismo nombre y tamaño) o uno cuyo nombre contenga "duplicado".
 * - 413: un archivo cuyo nombre contenga "grande" (el front ya corta los > 20 MB antes de enviar).
 * - Vigencia solapada: fechas que se crucen con otra versión del documento (incluidas las archivadas, ADR-009).
 * - Baja: "Dar de baja" en cualquier versión que no esté procesando.
 */
import { ErrorApi } from "../client";
import type { DocumentoCrear, DocumentoCreado, DocumentoResumen, EstadoVersion, Pagina, VersionCargada, VersionNueva, VersionResumen } from "../tipos";
import { esExtensionAdmitida, esImagen, extension, TAMANO_MAX_BYTES } from "../../documentos/archivo";
import { planificarVigencia } from "../../documentos/vigencia";
import { CATALOGOS_MOCK } from "./catalogos";

const RETARDO_MS = 300;
/** Tiempos simulados de la cola y del worker. */
export const MOCK_EN_COLA_MS = 1500;
export const MOCK_PROCESO_MS = 6000;

/** Textos que escribe el worker en `motivo_revision` (`workers/ingesta.py`, `workers/extraccion.py`). */
export const MOTIVO_REQUIERE_OCR =
  "La imagen solo es legible con OCR, que todavía no está disponible. Revisar el documento o cargarlo en un formato con texto.";
export const MOTIVO_TEXTO_INSUFICIENTE =
  "El documento tiene menos de 200 caracteres de texto extraíble (puede ser un escaneo o estar vacío).";
/** Con la página del problema al inicio ("Página N: …", `motivo_con_pagina` del worker). */
export const MOTIVO_PAGINA_ANONIMIZACION =
  "Página 3: una parte del texto del documento es demasiado larga para anonimizarla de forma segura. Dividí el documento en archivos más chicos y volvé a cargarlos.";

interface VersionMock {
  id: string;
  numero: number;
  vigencia_desde: string;
  vigencia_hasta: string | null;
  formato: string;
  hash_sha256: string;
  creado_en: string;
  /** Estado fijo, o `null` si se calcula por tiempo desde `cargadaMs`. */
  estado: EstadoVersion | null;
  cargadaMs: number;
  final: { estado: EstadoVersion; motivo: string | null };
}

interface DocumentoMock {
  id: string;
  seccion_id: number;
  tipo_documento_id: number;
  titulo: string;
  creado_en: string;
  versiones: VersionMock[];
}

let documentos: DocumentoMock[] = [];
let secuencia = 0;

function uuid(): string {
  secuencia += 1;
  return `d0c00000-0000-4000-8000-${String(secuencia).padStart(12, "0")}`;
}

function hashFalso(semilla: string): string {
  let h = 0;
  for (const c of semilla) h = (Math.imul(h, 31) + c.charCodeAt(0)) | 0;
  return (Math.abs(h).toString(16).padStart(8, "0") + "0".repeat(56)).slice(0, 64);
}

function fija(numero: number, desde: string, hasta: string | null, estado: EstadoVersion, motivo: string | null = null, formato = "pdf"): VersionMock {
  return {
    id: uuid(),
    numero,
    vigencia_desde: desde,
    vigencia_hasta: hasta,
    formato,
    hash_sha256: hashFalso(`seed-${secuencia}`),
    creado_en: "2026-12-01T12:00:00+00:00",
    estado,
    cargadaMs: 0,
    final: { estado, motivo },
  };
}

/** Datos iniciales (también para tests). La versión de "Errores frecuentes" se indexa a los pocos segundos. */
export function reiniciarDocumentosMock(ahora: number = Date.now()): void {
  secuencia = 0;
  const procesando: VersionMock = { ...fija(1, "2026-11-01", null, "INDEXADA"), estado: null, cargadaMs: ahora - MOCK_EN_COLA_MS };
  documentos = [
    {
      id: uuid(),
      seccion_id: 1,
      tipo_documento_id: 40,
      titulo: "Manual de Circuitos SIA",
      creado_en: "2026-11-20T12:00:00+00:00",
      versiones: [fija(1, "2025-01-01", "2025-12-31", "INDEXADA"), fija(2, "2026-01-01", null, "INDEXADA")],
    },
    {
      id: uuid(),
      seccion_id: 2,
      tipo_documento_id: 41,
      titulo: "Guía de internación domiciliaria",
      creado_en: "2026-11-21T12:00:00+00:00",
      versiones: [fija(1, "2025-06-01", null, "PARA_REVISION", MOTIVO_REQUIERE_OCR, "png")],
    },
    {
      id: uuid(),
      seccion_id: 3,
      tipo_documento_id: 42,
      titulo: "Resolución sintética 45/2024 de afiliaciones",
      creado_en: "2026-11-22T12:00:00+00:00",
      versiones: [fija(1, "2024-03-01", "2024-12-31", "ARCHIVADA"), fija(2, "2025-01-01", null, "INDEXADA")],
    },
    { id: uuid(), seccion_id: 4, tipo_documento_id: 43, titulo: "Instructivo de facturación", creado_en: "2026-11-23T12:00:00+00:00", versiones: [] },
    { id: uuid(), seccion_id: 5, tipo_documento_id: 45, titulo: "Errores frecuentes del SIA", creado_en: "2026-11-24T12:00:00+00:00", versiones: [procesando] },
  ];
}
reiniciarDocumentosMock();

function estadoActual(v: VersionMock, ahora: number): EstadoVersion {
  if (v.estado) return v.estado;
  const pasado = ahora - v.cargadaMs;
  if (pasado < MOCK_EN_COLA_MS) return "CARGADA";
  if (pasado < MOCK_PROCESO_MS) return "PROCESANDO";
  return v.final.estado;
}

function resumenVersion(d: DocumentoMock, v: VersionMock, ahora: number): VersionResumen {
  const estado = estadoActual(v, ahora);
  return {
    id: v.id,
    documento_id: d.id,
    numero: v.numero,
    vigencia_desde: v.vigencia_desde,
    vigencia_hasta: v.vigencia_hasta,
    formato: v.formato,
    hash_sha256: v.hash_sha256,
    estado,
    motivo_revision: estado === "PARA_REVISION" ? v.final.motivo : null,
    creado_en: v.creado_en,
  };
}

function resumenDocumento(d: DocumentoMock, ahora: number): DocumentoResumen {
  const ultima = [...d.versiones].sort((a, b) => b.numero - a.numero)[0];
  const seccion = CATALOGOS_MOCK.seccion.find((s) => s.id === d.seccion_id);
  return {
    id: d.id,
    seccion_id: d.seccion_id,
    seccion_nombre: seccion?.nombre ?? null,
    modulo_id: seccion?.modulo_id ?? null,
    tipo_documento_id: d.tipo_documento_id,
    titulo: d.titulo,
    activo: true,
    creado_en: d.creado_en,
    cantidad_versiones: d.versiones.length,
    ultima_version: ultima ? resumenVersion(d, ultima, ahora) : null,
  };
}

const esperar = () => new Promise((r) => setTimeout(r, RETARDO_MS));

function noEncontrado(): ErrorApi {
  return new ErrorApi(404, "NO_ENCONTRADO", "No encontramos lo que buscabas.");
}

export async function listarDocumentosMock(pagina: number, tamano: number): Promise<Pagina<DocumentoResumen>> {
  await esperar();
  const ahora = Date.now();
  const orden = [...documentos].sort((a, b) => b.creado_en.localeCompare(a.creado_en));
  const items = orden.slice((pagina - 1) * tamano, pagina * tamano).map((d) => resumenDocumento(d, ahora));
  return { items, total: documentos.length, pagina, tamano };
}

export async function listarVersionesMock(documentoId: string): Promise<VersionResumen[]> {
  await esperar();
  const d = documentos.find((x) => x.id === documentoId);
  if (!d) throw noEncontrado();
  const ahora = Date.now();
  return [...d.versiones].sort((a, b) => b.numero - a.numero).map((v) => resumenVersion(d, v, ahora));
}

export async function crearDocumentoMock(datos: DocumentoCrear): Promise<DocumentoCreado> {
  await esperar();
  if (!CATALOGOS_MOCK.seccion.some((s) => s.id === datos.seccion_id)) {
    throw new ErrorApi(422, "SECCION_INVALIDA", "La sección indicada no existe o no está activa.", "seccion_id");
  }
  if (!CATALOGOS_MOCK.tipo_documento.some((t) => t.id === datos.tipo_documento_id)) {
    throw new ErrorApi(422, "TIPO_DOCUMENTO_INVALIDO", "El tipo de documento indicado no existe o no está activo.", "tipo_documento_id");
  }
  const titulo = datos.titulo.trim();
  if (!titulo || [...titulo].length > 200) throw new ErrorApi(422, "DATOS_INVALIDOS", "Revisá el título.", "titulo");
  const d: DocumentoMock = {
    id: uuid(),
    seccion_id: datos.seccion_id,
    tipo_documento_id: datos.tipo_documento_id,
    titulo,
    creado_en: new Date().toISOString(),
    versiones: [],
  };
  documentos.push(d);
  return { id: d.id, seccion_id: d.seccion_id, tipo_documento_id: d.tipo_documento_id, titulo: d.titulo, activo: true };
}

export async function cargarVersionMock(documentoId: string, nueva: VersionNueva): Promise<VersionCargada> {
  await esperar();
  const d = documentos.find((x) => x.id === documentoId);
  if (!d) throw noEncontrado();
  const { archivo, vigencia_desde } = nueva;
  const vigencia_hasta = nueva.vigencia_hasta || null;
  const nombre = archivo.name.toLowerCase();
  if (archivo.size > TAMANO_MAX_BYTES || nombre.includes("grande")) {
    throw new ErrorApi(413, "ARCHIVO_DEMASIADO_GRANDE", "El archivo supera el tamaño máximo de 20 MB.", "archivo");
  }
  if (!esExtensionAdmitida(archivo.name)) {
    throw new ErrorApi(422, "FORMATO_NO_PERMITIDO", "Formato no permitido. Se aceptan archivos PDF, JPG, PNG, CSV o TXT.", "archivo");
  }
  if (archivo.size === 0) throw new ErrorApi(422, "ARCHIVO_VACIO", "El archivo está vacío.", "archivo");
  if (vigencia_hasta !== null && vigencia_hasta < vigencia_desde) {
    throw new ErrorApi(422, "VIGENCIA_INVERTIDA", "La fecha de fin de vigencia no puede ser anterior a la de inicio.", "vigencia_hasta");
  }
  const hash = hashFalso(`${archivo.name}|${archivo.size}`);
  const repetido = documentos.some((x) => x.versiones.some((v) => v.hash_sha256 === hash));
  if (repetido || nombre.includes("duplicado")) {
    throw new ErrorApi(409, "ARCHIVO_DUPLICADO", "Este archivo ya fue cargado como versión de un documento. No se admiten archivos repetidos.", "archivo");
  }
  const ahora = Date.now();
  const existentes = d.versiones.map((v) => ({ ...v, estado: estadoActual(v, ahora), original: v }));
  const plan = planificarVigencia(existentes, vigencia_desde, vigencia_hasta);
  if (plan.solapada) {
    const { version: v, hasta } = plan.solapada;
    const baja = v.estado === "ARCHIVADA" ? " (dada de baja)" : "";
    throw new ErrorApi(
      409,
      "VIGENCIA_SOLAPADA",
      `La vigencia indicada se superpone con la versión ${v.numero}${baja} del documento (desde ${v.vigencia_desde} hasta ${hasta ?? "sin fecha de fin"}).`,
      "vigencia_desde",
    );
  }
  if (plan.aCerrar) plan.aCerrar.original.vigencia_hasta = plan.nuevoHasta;
  const ext = extension(archivo.name);
  const final: VersionMock["final"] = esImagen(archivo.name)
    ? { estado: "PARA_REVISION", motivo: MOTIVO_REQUIERE_OCR }
    : nombre.includes("escaneado")
      ? { estado: "PARA_REVISION", motivo: MOTIVO_TEXTO_INSUFICIENTE }
      : nombre.includes("largo")
        ? { estado: "PARA_REVISION", motivo: MOTIVO_PAGINA_ANONIMIZACION }
        : { estado: "INDEXADA", motivo: null };
  const v: VersionMock = {
    id: uuid(),
    numero: Math.max(0, ...d.versiones.map((x) => x.numero)) + 1,
    vigencia_desde,
    vigencia_hasta,
    formato: ext === "jpeg" ? "jpg" : ext,
    hash_sha256: hash,
    creado_en: new Date(ahora).toISOString(),
    estado: null,
    cargadaMs: ahora,
    final,
  };
  d.versiones.push(v);
  return {
    id: v.id,
    documento_id: d.id,
    numero: v.numero,
    vigencia_desde,
    vigencia_hasta,
    formato: v.formato,
    hash_sha256: hash,
    estado: "CARGADA",
    version_cerrada_id: plan.aCerrar?.id ?? null,
  };
}

export async function darDeBajaVersionMock(versionId: string): Promise<VersionResumen> {
  await esperar();
  const ahora = Date.now();
  for (const d of documentos) {
    const v = d.versiones.find((x) => x.id === versionId);
    if (!v) continue;
    const estado = estadoActual(v, ahora);
    if (estado === "ARCHIVADA") throw new ErrorApi(409, "VERSION_YA_DADA_DE_BAJA", "La versión ya estaba dada de baja.");
    if (estado === "PROCESANDO") {
      throw new ErrorApi(409, "VERSION_EN_PROCESO", "La versión se está procesando. Esperá a que termine para darla de baja.");
    }
    v.estado = "ARCHIVADA"; // las fechas no cambian (ADR-009)
    return resumenVersion(d, v, ahora);
  }
  throw noEncontrado();
}

export async function reintentarVersionMock(versionId: string): Promise<VersionResumen> {
  await esperar();
  const ahora = Date.now();
  for (const d of documentos) {
    const v = d.versiones.find((x) => x.id === versionId);
    if (!v) continue;
    if (estadoActual(v, ahora) !== "PARA_REVISION") {
      throw new ErrorApi(409, "VERSION_NO_REINTENTABLE", "Solo se puede reintentar la indexación de una versión que está Para revisión.");
    }
    v.estado = null; // vuelve a procesarse con el mismo resultado final
    v.cargadaMs = ahora;
    return resumenVersion(d, v, ahora);
  }
  throw noEncontrado();
}
