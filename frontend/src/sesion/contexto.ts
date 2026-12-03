import { createContext, useContext } from "react";
import type { SesionYo } from "../api/tipos";

export const ContextoSesion = createContext<SesionYo | null>(null);

/** Sesión del usuario actual. Solo usar debajo de `<Layout>`. */
export function useSesion(): SesionYo {
  const sesion = useContext(ContextoSesion);
  if (!sesion) throw new Error("useSesion debe usarse dentro de ContextoSesion");
  return sesion;
}
