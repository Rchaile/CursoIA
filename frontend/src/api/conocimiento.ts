/**
 * Endpoints de conocimiento (docs/05 "Conocimiento", perfil SUPERVISOR o REFERENTE, T-23). Los errores llegan como
 * `ErrorApi` (código de negocio + mensaje en español + campo). En `npm run dev` sin backend usa `mocks/conocimiento.ts`.
 */
import { ErrorApi, pedir } from "./client";
import { usarMocks } from "./config";
import { aprobarCasoMock, listarCasosMock, obtenerCasoMock, rechazarCasoMock } from "./mocks/conocimiento";
import type { CasoConocimiento, EstadoConocimiento, Pagina } from "./tipos";

export const CODIGO_CONOCIMIENTO = {
  SEGREGACION_FUNCIONES: "SEGREGACION_FUNCIONES",
  TRANSICION_INVALIDA: "TRANSICION_INVALIDA",
  CONFLICTO_CONCURRENTE: "CONFLICTO_CONCURRENTE",
  MOTIVO_CON_DATOS_PERSONALES: "MOTIVO_CON_DATOS_PERSONALES",
  DATOS_INVALIDOS: "DATOS_INVALIDOS",
} as const;

/** Largo máximo del motivo de rechazo, en caracteres (code points). */
export const MAX_MOTIVO_RECHAZO = 2000;

function exigir(condicion: boolean): void {
  if (!condicion) throw new ErrorApi(200, "RESPUESTA_INVALIDA", "Ocurrió un problema inesperado. Intentá de nuevo en unos minutos.");
}

const esCaso = (r: CasoConocimiento | undefined): r is CasoConocimiento => typeof r?.id === "string" && typeof r.estado === "string";

/** Sin `estado` el backend filtra `PENDIENTE_APROBACION`. */
export async function listarCasos(
  estado: EstadoConocimiento | undefined,
  pagina: number,
  tamano: number,
  signal?: AbortSignal,
): Promise<Pagina<CasoConocimiento>> {
  if (usarMocks()) return listarCasosMock(estado, pagina, tamano);
  const r = await pedir<Pagina<CasoConocimiento>>("/bandejas/aprobacion", { query: { estado, pagina, tamano }, signal });
  exigir(typeof r === "object" && r !== null && Array.isArray(r.items) && typeof r.total === "number");
  return r;
}

export async function obtenerCaso(id: string, signal?: AbortSignal): Promise<CasoConocimiento> {
  if (usarMocks()) return obtenerCasoMock(id);
  const r = await pedir<CasoConocimiento>(`/conocimiento/${encodeURIComponent(id)}`, { signal });
  exigir(esCaso(r));
  return r;
}

export async function aprobarCaso(id: string): Promise<CasoConocimiento> {
  if (usarMocks()) return aprobarCasoMock(id);
  const r = await pedir<CasoConocimiento>(`/conocimiento/${encodeURIComponent(id)}/aprobar`, { method: "POST" });
  exigir(esCaso(r));
  return r;
}

export async function rechazarCaso(id: string, motivo: string): Promise<CasoConocimiento> {
  if (usarMocks()) return rechazarCasoMock(id, motivo);
  const r = await pedir<CasoConocimiento>(`/conocimiento/${encodeURIComponent(id)}/rechazar`, { method: "POST", body: { motivo } });
  exigir(esCaso(r));
  return r;
}
