import type { CasoConocimiento } from "../api/tipos";
import { datosEstadoCaso, pendienteDeIndexar } from "./estados";
import { MSJ_CONOC } from "./mensajes";

/** Estado del caso con ícono decorativo + texto. */
export function EstadoCasoInsignia({ estado }: { estado: CasoConocimiento["estado"] }) {
  const { etiqueta, icono, clase } = datosEstadoCaso(estado);
  return (
    <span className={`insignia insignia--${clase}`}>
      <span aria-hidden="true">{icono} </span>
      {etiqueta}
    </span>
  );
}

/** "Pendiente de indexar" mientras el worker no guardó el embedding; "—" si el caso no está aprobado. */
export function IndexacionCaso({ caso }: { caso: CasoConocimiento }) {
  if (pendienteDeIndexar(caso)) {
    return (
      <span className="insignia insignia--procesando">
        <span aria-hidden="true">◔ </span>
        {MSJ_CONOC.pendienteIndexar}
      </span>
    );
  }
  if (caso.estado === "APROBADA") {
    return (
      <span className="insignia insignia--indexada">
        <span aria-hidden="true">✓ </span>
        {MSJ_CONOC.indexado}
      </span>
    );
  }
  return <span className="atenuado">—</span>;
}
