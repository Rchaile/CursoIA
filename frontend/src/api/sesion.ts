import { pedir } from "./client";
import { usarMocks } from "./config";
import { sesionMock } from "./mocks/sesion";
import type { SesionYo } from "./tipos";

/**
 * Obtiene la sesión actual. Mientras T-10 no implemente `GET /sesion/yo`, en modo dev
 * se usa el mock (`VITE_USAR_MOCKS` distinto de "false"). En build de producción siempre va a la API.
 */
export async function obtenerSesion(signal?: AbortSignal): Promise<SesionYo> {
  if (usarMocks()) {
    const perfil = new URLSearchParams(window.location.search).get("perfil");
    return sesionMock(perfil);
  }
  return pedir<SesionYo>("/sesion/yo", { signal });
}
