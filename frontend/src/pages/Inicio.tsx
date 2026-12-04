import { Navigate } from "react-router";
import { Pagina } from "../components/Pagina";
import { useSesion } from "../sesion/contexto";
import { ENTRADAS_MENU } from "../sesion/menu";

/** Redirige a la primera pantalla permitida por `sesion.menu` (lo decide el backend). */
export function Inicio() {
  const sesion = useSesion();
  const primera = ENTRADAS_MENU.find((e) => sesion.menu.includes(e.clave));
  if (!primera) {
    // Perfil sin pantallas en esta versión (p. ej. ADMIN): la página igual necesita un <h1> (axe).
    return (
      <Pagina titulo="Inicio">
        <p>Tu perfil no tiene pantallas asignadas en esta versión.</p>
      </Pagina>
    );
  }
  return <Navigate to={primera.ruta} replace />;
}
