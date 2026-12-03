import { Navigate } from "react-router";
import { useSesion } from "../sesion/contexto";
import { ENTRADAS_MENU } from "../sesion/menu";

/** Redirige a la primera pantalla permitida para el perfil. */
export function Inicio() {
  const sesion = useSesion();
  const primera = ENTRADAS_MENU.find((e) => sesion.menu.includes(e.clave));
  if (!primera) {
    return <p>Tu perfil no tiene pantallas asignadas en esta versión.</p>;
  }
  return <Navigate to={primera.ruta} replace />;
}
