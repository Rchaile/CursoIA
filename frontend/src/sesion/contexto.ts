import { createContext, useContext } from "react";
import type { Credenciales, SesionYo } from "../api/tipos";

/**
 * Estado de la sesión en el front. Vive solo en memoria (nada en localStorage/sessionStorage):
 * la fuente de verdad es la cookie HttpOnly y `GET /sesion/yo`.
 */
export type EstadoSesion =
  | { tipo: "cargando" }
  /** No se pudo verificar la sesión (sin conexión, EX-04…). */
  | { tipo: "error"; mensaje: string; codigo: string }
  /** Sin sesión. `vencida` = había sesión y un pedido devolvió 401; `salio` = logout. */
  | { tipo: "anonimo"; motivo: "sin_sesion" | "salio" | "vencida" }
  | { tipo: "ok"; sesion: SesionYo };

export interface ValorSesion {
  estado: EstadoSesion;
  /** Aviso global durante el uso (banner EX-04), o null. */
  aviso: string | null;
  descartarAviso: () => void;
  /** Login. Lanza `ErrorApi` si falla; la pantalla de ingreso muestra el mensaje. */
  iniciar: (credenciales: Credenciales) => Promise<void>;
  /** Logout: `DELETE /sesion`, limpia el contexto. */
  salir: () => Promise<void>;
  /** Vuelve a pedir `GET /sesion/yo`. */
  recargar: () => void;
}

export const ContextoSesion = createContext<ValorSesion | null>(null);

export function useContextoSesion(): ValorSesion {
  const valor = useContext(ContextoSesion);
  if (!valor) throw new Error("useContextoSesion debe usarse dentro de <ProveedorSesion>");
  return valor;
}

/** Sesión del usuario actual. Solo usar en pantallas protegidas (debajo de `<Layout>`). */
export function useSesion(): SesionYo {
  const { estado } = useContextoSesion();
  if (estado.tipo !== "ok") throw new Error("useSesion requiere una sesión iniciada");
  return estado.sesion;
}
