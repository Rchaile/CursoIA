/** Lógica pura del diálogo "Editar consulta" (ajuste 2026-12-05, `PATCH /consultas/{id}`). */
import type { ConsultaDetalle, ConsultaModificar, ItemCatalogo } from "../api/tipos";
import type { Valores } from "./validacion";

/** Valores iniciales del formulario: los de la consulta (el texto editable es el original). */
export function valoresDe(c: ConsultaDetalle): Valores {
  return {
    asunto: c.asunto ?? "",
    canal_id: String(c.canal_id),
    solicitante: c.solicitante,
    area_id: String(c.area_id),
    modulo_id: String(c.modulo_id),
    fecha_problema: c.fecha_problema,
    texto: c.texto_original,
  };
}

/** Campos que cambiaron respecto de la consulta (comparación sobre el valor que se enviaría). */
export function cambiosDe(c: ConsultaDetalle, v: Valores): Omit<ConsultaModificar, "version_esperada"> {
  const cuerpo: Omit<ConsultaModificar, "version_esperada"> = {};
  const asunto = v.asunto.trim();
  if (asunto !== (c.asunto ?? "") && !(c.asunto === null && asunto === "")) cuerpo.asunto = asunto;
  if (Number(v.canal_id) !== c.canal_id) cuerpo.canal_id = Number(v.canal_id);
  if (v.solicitante.trim() !== c.solicitante) cuerpo.solicitante = v.solicitante.trim();
  if (Number(v.area_id) !== c.area_id) cuerpo.area_id = Number(v.area_id);
  if (Number(v.modulo_id) !== c.modulo_id) cuerpo.modulo_id = Number(v.modulo_id);
  if (v.fecha_problema !== c.fecha_problema) cuerpo.fecha_problema = v.fecha_problema;
  if (v.texto.trim() !== c.texto_original.trim()) cuerpo.texto = v.texto.trim();
  return cuerpo;
}

/** Ítems del catálogo; si el valor actual ya no está activo, se agrega para que el select no quede vacío. */
export function conActual(items: ItemCatalogo[], id: number, codigo: string | null): ItemCatalogo[] {
  if (items.some((i) => i.id === id)) return items;
  return [...items, { id, codigo: codigo ?? String(id), nombre: `${codigo ?? id} (inactivo)` }];
}
