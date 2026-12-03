import { Pagina, Pendiente } from "../components/Pagina";

/** Pantalla 6 · Bandeja de aprobación (Supervisor, Referente). */
export function Aprobaciones() {
  return (
    <Pagina titulo="Bandeja de aprobación">
      <Pendiente pantalla="6" />
    </Pagina>
  );
}
