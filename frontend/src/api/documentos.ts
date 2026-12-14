/**
 * Endpoints de documentación (docs/05 "Documentación", perfil REFERENTE). Los errores llegan como `ErrorApi`
 * (código de negocio + mensaje en español + campo). En `npm run dev` sin backend usa `mocks/documentos.ts`.
 */
import { API_BASE, ErrorApi, pedir } from "./client";
import { usarMocks } from "./config";
import {
  cargarVersionMock,
  crearDocumentoMock,
  darDeBajaVersionMock,
  reintentarVersionMock,
  listarDocumentosMock,
  listarVersionesMock,
} from "./mocks/documentos";
import type { DocumentoCrear, DocumentoCreado, DocumentoResumen, Pagina, VersionCargada, VersionNueva, VersionResumen } from "./tipos";

/** Códigos de error de documentación que la pantalla 7 trata en forma específica. */
export const CODIGO_DOCUMENTO = {
  ARCHIVO_DUPLICADO: "ARCHIVO_DUPLICADO",
  VIGENCIA_SOLAPADA: "VIGENCIA_SOLAPADA",
  VIGENCIA_INVERTIDA: "VIGENCIA_INVERTIDA",
  ARCHIVO_DEMASIADO_GRANDE: "ARCHIVO_DEMASIADO_GRANDE",
  FORMATO_NO_PERMITIDO: "FORMATO_NO_PERMITIDO",
  CONTENIDO_NO_COINCIDE: "CONTENIDO_NO_COINCIDE",
  ARCHIVO_VACIO: "ARCHIVO_VACIO",
  SECCION_INVALIDA: "SECCION_INVALIDA",
  TIPO_DOCUMENTO_INVALIDO: "TIPO_DOCUMENTO_INVALIDO",
  DOCUMENTO_INACTIVO: "DOCUMENTO_INACTIVO",
  CONFLICTO_CONCURRENTE: "CONFLICTO_CONCURRENTE",
  VERSION_EN_PROCESO: "VERSION_EN_PROCESO",
  VERSION_YA_DADA_DE_BAJA: "VERSION_YA_DADA_DE_BAJA",
  ERROR_ALMACENAMIENTO: "ERROR_ALMACENAMIENTO",
} as const;

const MENSAJE_RESPUESTA_INVALIDA = "Ocurrió un problema inesperado. Intentá de nuevo en unos minutos.";

function exigir(condicion: boolean): void {
  if (!condicion) throw new ErrorApi(200, "RESPUESTA_INVALIDA", MENSAJE_RESPUESTA_INVALIDA);
}

export async function listarDocumentos(pagina: number, tamano: number, signal?: AbortSignal): Promise<Pagina<DocumentoResumen>> {
  if (usarMocks()) return listarDocumentosMock(pagina, tamano);
  const r = await pedir<Pagina<DocumentoResumen>>("/documentos", { query: { pagina, tamano }, signal });
  exigir(typeof r === "object" && r !== null && Array.isArray(r.items) && typeof r.total === "number");
  return r;
}

export async function crearDocumento(datos: DocumentoCrear): Promise<DocumentoCreado> {
  if (usarMocks()) return crearDocumentoMock(datos);
  const r = await pedir<DocumentoCreado>("/documentos", { method: "POST", body: datos });
  exigir(typeof r?.id === "string");
  return r;
}

export async function listarVersiones(documentoId: string, signal?: AbortSignal): Promise<VersionResumen[]> {
  if (usarMocks()) return listarVersionesMock(documentoId);
  const r = await pedir<VersionResumen[]>(`/documentos/${encodeURIComponent(documentoId)}/versiones`, { signal });
  exigir(Array.isArray(r));
  return r;
}

/** Multipart: `archivo`, `vigencia_desde` y `vigencia_hasta` solo si se indicó. */
export async function cargarVersion(documentoId: string, nueva: VersionNueva): Promise<VersionCargada> {
  if (usarMocks()) return cargarVersionMock(documentoId, nueva);
  const datos = new FormData();
  datos.append("archivo", nueva.archivo, nueva.archivo.name);
  datos.append("vigencia_desde", nueva.vigencia_desde);
  if (nueva.vigencia_hasta) datos.append("vigencia_hasta", nueva.vigencia_hasta);
  const r = await pedir<VersionCargada>(`/documentos/${encodeURIComponent(documentoId)}/versiones`, { method: "POST", body: datos });
  exigir(typeof r?.id === "string" && typeof r.numero === "number");
  return r;
}

/** Vuelve a encolar la indexación de una versión Para revisión. */
export async function reintentarVersion(versionId: string): Promise<VersionResumen> {
  if (usarMocks()) return reintentarVersionMock(versionId);
  const r = await pedir<VersionResumen>(`/versiones/${encodeURIComponent(versionId)}/reintento`, { method: "POST" });
  exigir(typeof r?.id === "string");
  return r;
}

/** Dirección del archivo original de una versión (la cookie de sesión la autoriza el backend). */
export function urlOriginal(versionId: string): string {
  return `${API_BASE}/versiones/${encodeURIComponent(versionId)}/original`;
}

export async function darDeBajaVersion(versionId: string): Promise<VersionResumen> {
  if (usarMocks()) return darDeBajaVersionMock(versionId);
  const r = await pedir<VersionResumen>(`/versiones/${encodeURIComponent(versionId)}/baja`, { method: "POST" });
  exigir(typeof r?.id === "string");
  return r;
}
