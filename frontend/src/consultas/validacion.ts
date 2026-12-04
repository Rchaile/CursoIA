/** Validación previa de la pantalla 2 (heurística 5). El backend vuelve a validar todo. */
import { esFechaValida } from "./formato";

/** Topes de `ConsultaCrear` (backend/app/modules/consultas/schemas.py). */
export const MAX_SOLICITANTE = 200;
export const MAX_TEXTO = 10_000;
export const MIN_ASUNTO = 3;
export const MAX_ASUNTO = 120;

export interface Valores {
  asunto: string;
  canal_id: string;
  solicitante: string;
  area_id: string;
  modulo_id: string;
  fecha_problema: string;
  texto: string;
}
export type Campo = keyof Valores;
export type Errores = Partial<Record<Campo, string>>;

export const ORDEN_CAMPOS: Campo[] = ["asunto", "canal_id", "solicitante", "area_id", "modulo_id", "fecha_problema", "texto"];
export const miles = (n: number) => n.toLocaleString("es-AR");

/** Largo en code points, como lo cuenta el backend (Pydantic), no en unidades UTF-16. */
export const largo = (texto: string) => [...texto].length;

/** Validación previa (heurística 5). El backend vuelve a validar todo. */
export function validarConsulta(v: Valores, hoy: string): Errores {
  const e: Errores = {};
  const asunto = v.asunto.trim();
  if (!asunto) e.asunto = "Ingresá el asunto de la consulta.";
  else if (largo(asunto) < MIN_ASUNTO) e.asunto = `El asunto debe tener al menos ${MIN_ASUNTO} caracteres.`;
  else if (largo(asunto) > MAX_ASUNTO) e.asunto = `El asunto puede tener hasta ${MAX_ASUNTO} caracteres (tiene ${largo(asunto)}).`;
  if (!v.canal_id) e.canal_id = "Elegí el canal por el que llegó la consulta.";
  const solicitante = v.solicitante.trim();
  if (!solicitante) e.solicitante = "Ingresá quién hace la consulta.";
  else if (largo(solicitante) > MAX_SOLICITANTE)
    e.solicitante = `El solicitante puede tener hasta ${MAX_SOLICITANTE} caracteres (tiene ${largo(solicitante)}).`;
  if (!v.area_id) e.area_id = "Elegí el área del solicitante.";
  if (!v.modulo_id) e.modulo_id = "Elegí el módulo del sistema.";
  if (!v.fecha_problema) e.fecha_problema = "Ingresá la fecha en que ocurrió el problema.";
  else if (!esFechaValida(v.fecha_problema)) e.fecha_problema = "Ingresá una fecha válida.";
  else if (v.fecha_problema > hoy) e.fecha_problema = "La fecha del problema no puede ser posterior a hoy.";
  const texto = v.texto.trim();
  if (!texto) e.texto = "Escribí el texto de la consulta.";
  else if (largo(texto) > MAX_TEXTO) e.texto = `El texto puede tener hasta ${miles(MAX_TEXTO)} caracteres (tiene ${miles(largo(texto))}).`;
  return e;
}

