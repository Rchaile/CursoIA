/** Tablero (docs/05 "Indicadores", perfil SUPERVISOR). */
import { pedir } from "./client";
import { usarMocks } from "./config";
import { faltantesMock, indicadoresMock } from "./mocks/t27";
import type { Faltantes, Indicadores } from "./tipos";

export interface Periodo {
  /** AAAA-MM-DD, hora de Argentina; ambos inclusive. */
  desde?: string;
  hasta?: string;
}

export async function obtenerIndicadores({ desde, hasta }: Periodo, signal?: AbortSignal): Promise<Indicadores> {
  if (usarMocks()) return indicadoresMock();
  return pedir<Indicadores>("/indicadores", { query: { desde, hasta }, signal });
}

export async function obtenerFaltantes({ desde, hasta }: Periodo, signal?: AbortSignal): Promise<Faltantes> {
  if (usarMocks()) return faltantesMock();
  return pedir<Faltantes>("/indicadores/faltantes", { query: { desde, hasta }, signal });
}
