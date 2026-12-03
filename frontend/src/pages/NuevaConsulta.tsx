import { Link } from "react-router";
import { Pagina, Pendiente } from "../components/Pagina";

/** Pantalla 2 · Nueva consulta (Operador). */
export function NuevaConsulta() {
  return (
    <Pagina
      titulo="Nueva consulta"
      migas={
        <>
          <Link to="/consultas">Consultas</Link> › Nueva consulta
        </>
      }
    >
      <Pendiente pantalla="2" />
    </Pagina>
  );
}
