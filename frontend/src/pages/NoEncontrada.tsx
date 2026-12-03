import { Link } from "react-router";
import { Pagina } from "../components/Pagina";

/** 404 en español. */
export function NoEncontrada() {
  return (
    <Pagina titulo="Página no encontrada">
      <p>La dirección que ingresaste no existe o ya no está disponible.</p>
      <p>
        <Link to="/" className="boton boton--primario">
          Volver al inicio
        </Link>
      </p>
    </Pagina>
  );
}
