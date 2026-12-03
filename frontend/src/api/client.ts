/**
 * Cliente HTTP base hacia /api/v1 (docs/05-api.md).
 * - Cookie de sesión HttpOnly: `credentials: "include"`.
 * - Header `X-Requested-With` para la defensa CSRF del backend.
 * - Traduce cualquier falla a `ErrorApi` con un mensaje en español apto para mostrar.
 */
import type { CuerpoErrorApi } from "./tipos";

export const API_BASE = "/api/v1";

const MENSAJES_POR_STATUS: Record<number, string> = {
  400: "Revisá los datos ingresados.",
  401: "Tu sesión terminó. Volvé a ingresar.",
  403: "No tenés permiso para realizar esta acción.",
  404: "No encontramos lo que buscabas.",
  409: "La operación no es posible en el estado actual. Actualizá la pantalla e intentá de nuevo.",
  413: "El archivo es demasiado grande.",
  422: "Revisá los datos ingresados.",
  429: "Hiciste muchas solicitudes seguidas. Esperá un minuto.",
  503: "El servicio no está disponible en este momento. Intentá de nuevo en unos minutos.",
};

const MENSAJE_SIN_CONEXION = "No pudimos conectarnos con el servidor. Revisá tu conexión e intentá de nuevo.";
const MENSAJE_GENERICO = "Ocurrió un problema inesperado. Intentá de nuevo en unos minutos.";

export class ErrorApi extends Error {
  /** HTTP status; 0 si no hubo respuesta (red caída, abortado). */
  readonly status: number;
  /** Código de negocio del backend (p. ej. FECHA_PROBLEMA_FUTURA) o código local. */
  readonly codigo: string;
  /** Campo del formulario al que refiere el error, si aplica. */
  readonly campo: string | null;

  constructor(status: number, codigo: string, mensaje: string, campo: string | null = null) {
    super(mensaje);
    this.name = "ErrorApi";
    this.status = status;
    this.codigo = codigo;
    this.campo = campo;
  }
}

function esCuerpoError(valor: unknown): valor is CuerpoErrorApi {
  if (typeof valor !== "object" || valor === null || !("error" in valor)) return false;
  const error = (valor as { error: unknown }).error;
  return (
    typeof error === "object" &&
    error !== null &&
    typeof (error as { codigo?: unknown }).codigo === "string" &&
    typeof (error as { mensaje?: unknown }).mensaje === "string"
  );
}

function mensajePorStatus(status: number): string {
  if (status in MENSAJES_POR_STATUS) return MENSAJES_POR_STATUS[status] ?? MENSAJE_GENERICO;
  return MENSAJE_GENERICO;
}

async function aErrorApi(respuesta: Response): Promise<ErrorApi> {
  let cuerpo: unknown = null;
  try {
    cuerpo = await respuesta.json();
  } catch {
    // Sin JSON (p. ej. 502 del proxy): usamos el mensaje por status.
  }
  // 429 siempre con el texto fijo de docs/08.
  if (respuesta.status === 429) {
    return new ErrorApi(429, "RATE_LIMIT", MENSAJES_POR_STATUS[429] ?? MENSAJE_GENERICO);
  }
  if (esCuerpoError(cuerpo)) {
    const { codigo, mensaje, campo } = cuerpo.error;
    // El backend ya devuelve mensajes en español sin trazas (docs/05).
    return new ErrorApi(respuesta.status, codigo, mensaje || mensajePorStatus(respuesta.status), campo ?? null);
  }
  return new ErrorApi(respuesta.status, `HTTP_${respuesta.status}`, mensajePorStatus(respuesta.status));
}

export interface OpcionesPedido {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  /** Objeto a serializar como JSON, o FormData para multipart. */
  body?: unknown;
  /** Parámetros de query; los `undefined`/`null`/"" se omiten. */
  query?: Record<string, string | number | boolean | null | undefined>;
  signal?: AbortSignal;
}

function construirUrl(ruta: string, query?: OpcionesPedido["query"]): string {
  const rutaNormal = ruta.startsWith("/") ? ruta : `/${ruta}`;
  const params = new URLSearchParams();
  if (query) {
    for (const [clave, valor] of Object.entries(query)) {
      if (valor === undefined || valor === null || valor === "") continue;
      params.append(clave, String(valor));
    }
  }
  const qs = params.toString();
  return `${API_BASE}${rutaNormal}${qs ? `?${qs}` : ""}`;
}

/** Hace un pedido a la API y devuelve el JSON tipado; lanza `ErrorApi` ante cualquier falla. */
export async function pedir<T>(ruta: string, opciones: OpcionesPedido = {}): Promise<T> {
  const { method = "GET", body, query, signal } = opciones;
  const headers: Record<string, string> = {
    Accept: "application/json",
    "X-Requested-With": "XMLHttpRequest",
  };
  let cuerpo: BodyInit | undefined;
  if (body instanceof FormData) {
    cuerpo = body; // el navegador arma el boundary del multipart
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    cuerpo = JSON.stringify(body);
  }

  let respuesta: Response;
  try {
    respuesta = await fetch(construirUrl(ruta, query), {
      method,
      headers,
      body: cuerpo,
      credentials: "include",
      signal,
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") {
      throw new ErrorApi(0, "CANCELADO", "La operación se canceló.");
    }
    throw new ErrorApi(0, "SIN_CONEXION", MENSAJE_SIN_CONEXION);
  }

  if (!respuesta.ok) throw await aErrorApi(respuesta);
  if (respuesta.status === 204) return undefined as T;
  try {
    return (await respuesta.json()) as T;
  } catch {
    throw new ErrorApi(respuesta.status, "RESPUESTA_INVALIDA", MENSAJE_GENERICO);
  }
}

/** Convierte cualquier error capturado en un mensaje en español para mostrar. */
export function mensajeDeError(e: unknown): string {
  if (e instanceof ErrorApi) return e.message;
  return MENSAJE_GENERICO;
}
