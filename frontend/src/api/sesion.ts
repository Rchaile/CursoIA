/** Endpoints de sesión (docs/05 "Sesión"): `POST /sesion`, `GET /sesion/yo`, `DELETE /sesion`. */
import { pedir } from "./client";
import { usarMocks } from "./config";
import { cerrarSesionMock, iniciarSesionMock, obtenerSesionMock } from "./mocks/sesion";
import type { Credenciales, SesionYo } from "./tipos";

/**
 * Login delegado. Devuelve `SesionYo`; el backend pone la cookie HttpOnly.
 * Los errores (401 `CREDENCIALES_INVALIDAS`, 403 `NO_HABILITADO`/`USUARIO_INACTIVO`, 503 EX-04)
 * los muestra la pantalla de ingreso: no se avisan a los oyentes globales de sesión.
 * La contraseña solo viaja en el cuerpo del POST: nunca en la URL, logs ni storage.
 */
export async function iniciarSesion(credenciales: Credenciales, signal?: AbortSignal): Promise<SesionYo> {
  if (usarMocks()) return iniciarSesionMock(credenciales);
  return pedir<SesionYo>("/sesion", { method: "POST", body: credenciales, signal, notificarSesion: false });
}

/** Sesión actual. Un 401 acá (carga inicial) significa "sin sesión", no "sesión vencida". */
export async function obtenerSesion(signal?: AbortSignal): Promise<SesionYo> {
  if (usarMocks()) return obtenerSesionMock();
  return pedir<SesionYo>("/sesion/yo", { signal, notificarSesion: false });
}

/** Logout. El backend responde 204 siempre (idempotente). */
export async function cerrarSesion(): Promise<void> {
  if (usarMocks()) return cerrarSesionMock();
  await pedir<void>("/sesion", { method: "DELETE", notificarSesion: false });
}
