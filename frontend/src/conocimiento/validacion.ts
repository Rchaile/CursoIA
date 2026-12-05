/** Validación previa del motivo de rechazo (heurística 5). El backend vuelve a validar y anonimiza. */
import { MAX_MOTIVO_RECHAZO } from "../api/conocimiento";
import { largo } from "../consultas/validacion";
import { MSJ_CONOC } from "./mensajes";

const TIENE_VISIBLES = /[^\s\p{Cf}]/u;

export function validarMotivo(motivo: string): string | undefined {
  const t = motivo.trim();
  if (!t) return MSJ_CONOC.motivoObligatorio;
  if (!TIENE_VISIBLES.test(t)) return MSJ_CONOC.motivoSinTexto;
  if (largo(t) > MAX_MOTIVO_RECHAZO) return `El motivo supera el máximo de ${MAX_MOTIVO_RECHAZO.toLocaleString("es-AR")} caracteres.`;
  return undefined;
}
