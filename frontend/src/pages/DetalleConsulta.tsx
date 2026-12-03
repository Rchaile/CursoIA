import { useCallback, useState } from "react";
import { Link, useParams } from "react-router";
import { Dialogo } from "../components/Dialogo";
import { Pagina, Pendiente } from "../components/Pagina";
import { NoEncontrada } from "./NoEncontrada";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

/**
 * Pantallas 3 · Consulta con sugerencia y 3b · Consulta sin sugerencia (misma ruta, distinto estado).
 * Los diálogos 4 (resolver/derivar) y 5 (confirmaciones / revisión EX-08) se abren desde acá.
 */
export function DetalleConsulta() {
  const { id = "" } = useParams();
  const [dialogo, setDialogo] = useState<null | "resolver" | "derivar">(null);
  const cerrar = useCallback(() => setDialogo(null), []);

  if (!UUID.test(id)) return <NoEncontrada />;

  return (
    <Pagina
      titulo="Consulta"
      migas={
        <>
          <Link to="/consultas">Consultas</Link> › Consulta
        </>
      }
    >
      <Pendiente pantalla="3 / 3b" />
      <div className="acciones">
        <button type="button" className="boton" onClick={() => setDialogo("resolver")}>
          Resolver a mano
        </button>
        <button type="button" className="boton" onClick={() => setDialogo("derivar")}>
          Derivar a Nivel 2
        </button>
      </div>
      <Dialogo
        abierto={dialogo !== null}
        titulo={dialogo === "derivar" ? "Derivar a Nivel 2" : "Resolver a mano"}
        onCerrar={cerrar}
      >
        <Pendiente pantalla="4" />
      </Dialogo>
    </Pagina>
  );
}
