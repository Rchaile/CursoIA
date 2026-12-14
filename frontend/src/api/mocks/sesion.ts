/**
 * MOCK de `/sesion` para `npm run dev` sin backend (`VITE_USAR_MOCKS` distinto de "false").
 * Simula los mismos códigos y mensajes que `app/modules/seguridad/` (docs/05 "Sesión").
 * La sesión vive solo en memoria: al recargar la página hay que volver a ingresar.
 *
 * Usuarios sintéticos (docs/04), contraseña `MOCK_PASSWORD`:
 * - operador1, supervisor1, referente1, admin1, auditor1 → login OK con el perfil y menú de docs/05.
 * - nohabilitado1 → 403 NO_HABILITADO.
 * - inactivo1     → 403 USUARIO_INACTIVO.
 * - caido         → 503 LOGIN_NO_DISPONIBLE (EX-04), con cualquier contraseña.
 * - cualquier otro usuario o contraseña → 401 CREDENCIALES_INVALIDAS.
 */
import { ErrorApi } from "../client";
import {
  CODIGO,
  MENSAJE_CREDENCIALES_INVALIDAS,
  MENSAJE_EX04,
  MENSAJE_INACTIVO,
  MENSAJE_NO_HABILITADO,
} from "../mensajes";
import type { ClaveMenu, CodigoPerfil, Credenciales, SesionYo } from "../tipos";

/** Contraseña de los usuarios del mock (dato sintético, solo modo dev). */
export const MOCK_PASSWORD = "demo";

const RETARDO_MS = 400;

const MENU_POR_PERFIL: Record<CodigoPerfil, ClaveMenu[]> = {
  OPERADOR: ["consultas", "nueva_consulta"],
  SUPERVISOR: ["consultas", "nueva_consulta", "aprobaciones", "tablero"],
  REFERENTE: ["aprobaciones", "documentos"],
  ADMIN: [],
  AUDITOR: ["auditoria"],
};

const USUARIOS: Record<string, { id: string; nombre: string; perfil: CodigoPerfil; nombrePerfil: string }> = {
  operador1: { id: "00000000-0000-4000-8000-000000000001", nombre: "Operador Uno", perfil: "OPERADOR", nombrePerfil: "Operador" },
  supervisor1: { id: "00000000-0000-4000-8000-000000000002", nombre: "Supervisor Uno", perfil: "SUPERVISOR", nombrePerfil: "Supervisor" },
  referente1: { id: "00000000-0000-4000-8000-000000000003", nombre: "Referente Uno", perfil: "REFERENTE", nombrePerfil: "Referente" },
  admin1: { id: "00000000-0000-4000-8000-000000000004", nombre: "Admin Uno", perfil: "ADMIN", nombrePerfil: "Administrador" },
  auditor1: { id: "00000000-0000-4000-8000-000000000005", nombre: "Auditor Uno", perfil: "AUDITOR", nombrePerfil: "Auditor" },
};

let sesionActual: SesionYo | null = null;

function esperar(): Promise<void> {
  return new Promise((resolver) => setTimeout(resolver, RETARDO_MS));
}

export async function iniciarSesionMock({ usuario, password }: Credenciales): Promise<SesionYo> {
  await esperar();
  if (usuario === "caido") throw new ErrorApi(503, CODIGO.LOGIN_NO_DISPONIBLE, MENSAJE_EX04);
  if (password !== MOCK_PASSWORD) {
    throw new ErrorApi(401, CODIGO.CREDENCIALES_INVALIDAS, MENSAJE_CREDENCIALES_INVALIDAS);
  }
  if (usuario === "nohabilitado1") throw new ErrorApi(403, CODIGO.NO_HABILITADO, MENSAJE_NO_HABILITADO);
  if (usuario === "inactivo1") throw new ErrorApi(403, CODIGO.USUARIO_INACTIVO, MENSAJE_INACTIVO);
  const u = USUARIOS[usuario];
  if (!u) throw new ErrorApi(401, CODIGO.CREDENCIALES_INVALIDAS, MENSAJE_CREDENCIALES_INVALIDAS);
  sesionActual = {
    usuario: { id: u.id, nombre: u.nombre, login: usuario },
    perfil: { codigo: u.perfil, nombre: u.nombrePerfil },
    menu: MENU_POR_PERFIL[u.perfil],
    pendientes: {},
  };
  return sesionActual;
}

export async function obtenerSesionMock(): Promise<SesionYo> {
  await esperar();
  if (!sesionActual) {
    throw new ErrorApi(401, CODIGO.NO_AUTENTICADO, "Tenés que iniciar sesión para continuar.");
  }
  return sesionActual;
}

export async function cerrarSesionMock(): Promise<void> {
  await esperar();
  sesionActual = null;
}
