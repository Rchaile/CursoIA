/** El diálogo de la acción pedida, solo si sigue disponible para ese detalle. Lo usan el detalle y la bandeja. */
import type { AccionesDisponibles } from "./acciones";
import {
  DialogoCerrar,
  DialogoCorregir,
  DialogoDerivar,
  DialogoDescartar,
  DialogoManual,
  DialogoNivel2,
  DialogoReabrir,
  DialogoRetorno,
  DialogoRevision,
  DialogoUsar,
  type PropsDialogo,
  type TipoDialogo,
} from "./DialogosResolucion";

interface Props extends PropsDialogo {
  tipo: TipoDialogo | null;
  acciones: AccionesDisponibles;
}

export function DialogoAccion({ tipo, acciones: a, ...props }: Props) {
  const s = a.sugerencia;
  switch (tipo) {
    case "usar":
      return a.usar && s ? <DialogoUsar {...props} sugerencia={s} /> : null;
    case "corregir":
      return a.corregir && s ? <DialogoCorregir {...props} sugerencia={s} /> : null;
    case "descartar":
      return a.descartar && s ? <DialogoDescartar {...props} sugerencia={s} /> : null;
    case "manual":
      return a.manual ? <DialogoManual {...props} /> : null;
    case "derivar":
      return a.derivar ? <DialogoDerivar {...props} /> : null;
    case "retorno":
      return a.retorno ? <DialogoRetorno {...props} derivacion={a.retorno} /> : null;
    case "nivel2":
      return a.nivel2 ? <DialogoNivel2 {...props} derivacion={a.nivel2} /> : null;
    case "cerrar":
      return a.cerrar ? <DialogoCerrar {...props} /> : null;
    case "reabrir":
      return a.reabrir ? <DialogoReabrir {...props} /> : null;
    case "revisarSugerencia":
      return a.revisarSugerencia && s ? <DialogoRevision {...props} sugerencia={s} /> : null;
    case "revisarEntrada":
      return a.revisarEntrada ? <DialogoRevision {...props} sugerencia={null} /> : null;
    default:
      return null;
  }
}
