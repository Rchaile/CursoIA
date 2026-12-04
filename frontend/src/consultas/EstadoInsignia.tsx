import type { EstadoConsulta } from "../api/tipos";
import { datosEstado } from "./estados";

/** Estado de la consulta con ícono decorativo + texto (WCAG 1.4.1: no solo color). */
export function EstadoInsignia({ estado }: { estado: EstadoConsulta }) {
  const { etiqueta, icono } = datosEstado(estado);
  return (
    <span className={`insignia insignia--${estado.toLowerCase()}`}>
      <span aria-hidden="true">{icono} </span>
      {etiqueta}
    </span>
  );
}
