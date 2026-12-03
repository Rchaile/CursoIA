/**
 * MOCK de `GET /sesion/yo` hasta que exista el endpoint (T-10).
 * Usuarios sintéticos de docs/04. Cambiar el perfil con `?perfil=SUPERVISOR` en la URL (solo en modo dev).
 */
import type { ClaveMenu, CodigoPerfil, SesionYo } from "../tipos";

const MENU_POR_PERFIL: Record<CodigoPerfil, ClaveMenu[]> = {
  OPERADOR: ["consultas", "nueva_consulta"],
  SUPERVISOR: ["consultas", "aprobaciones", "tablero"],
  REFERENTE: ["aprobaciones", "documentos"],
  ADMINISTRADOR: [],
  AUDITOR: ["auditoria"],
};

const USUARIOS: Record<CodigoPerfil, { login: string; nombre: string; perfil: string }> = {
  OPERADOR: { login: "operador1", nombre: "Operador Uno", perfil: "Operador" },
  SUPERVISOR: { login: "supervisor1", nombre: "Supervisor Uno", perfil: "Supervisor" },
  REFERENTE: { login: "referente1", nombre: "Referente Uno", perfil: "Referente" },
  ADMINISTRADOR: { login: "admin1", nombre: "Admin Uno", perfil: "Administrador" },
  AUDITOR: { login: "auditor1", nombre: "Auditor Uno", perfil: "Auditor" },
};

function esPerfil(valor: string | null): valor is CodigoPerfil {
  return valor !== null && valor in MENU_POR_PERFIL;
}

export function sesionMock(perfilPedido: string | null): SesionYo {
  const codigo: CodigoPerfil = esPerfil(perfilPedido) ? perfilPedido : "OPERADOR";
  const u = USUARIOS[codigo];
  return {
    usuario: { id: "00000000-0000-4000-8000-000000000001", nombre: u.nombre, login: u.login },
    perfil: { codigo, nombre: u.perfil },
    menu: MENU_POR_PERFIL[codigo],
    pendientes: codigo === "SUPERVISOR" ? { aprobaciones: 2 } : codigo === "OPERADOR" ? { consultas: 0 } : {},
  };
}
