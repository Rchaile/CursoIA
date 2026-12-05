import type { EstadoVersion } from "../api/tipos";
import { datosEstadoVersion } from "./estados";

/** Estado de la versión con ícono decorativo + texto (WCAG 1.4.1: no solo color). */
export function EstadoVersionInsignia({ estado }: { estado: EstadoVersion }) {
  const { etiqueta, icono, clase } = datosEstadoVersion(estado);
  return (
    <span className={`insignia insignia--${clase}`}>
      <span aria-hidden="true">{icono} </span>
      {etiqueta}
    </span>
  );
}
