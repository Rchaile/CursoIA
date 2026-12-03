import { Link } from "react-router";
import { EstadoVacio } from "../components/Estado";
import { Pagina, Pendiente } from "../components/Pagina";
import { useSesion } from "../sesion/contexto";

/**
 * Pantalla 1 · Bandeja de consultas (Operador, Supervisor).
 * Sin datos todavía: muestra el estado 1b · Bandeja vacía.
 */
export function Bandeja() {
  const sesion = useSesion();
  const esOperador = sesion.perfil.codigo === "OPERADOR";
  return (
    <Pagina titulo="Bandeja de consultas">
      <Pendiente pantalla="1" />
      {/* Pantalla 1b · Bandeja vacía */}
      <EstadoVacio
        mensaje="No tenés consultas abiertas"
        accion={
          esOperador ? (
            <Link to="/consultas/nueva" className="boton boton--primario">
              Registrar consulta
            </Link>
          ) : undefined
        }
      />
    </Pagina>
  );
}
