/**
 * Endpoints de consultas y sugerencias (docs/05 "Consultas (T-16)" y "Contrato central").
 * Los errores llegan como `ErrorApi` (código de negocio + mensaje en español + campo).
 */
import { ErrorApi, pedir } from "./client";
import { usarMocks } from "./config";
import { listarConsultasMock, obtenerConsultaMock, pedirSugerenciaMock, registrarConsultaMock } from "./mocks/consultas";
import type { ConsultaCrear, ConsultaDetalle, ConsultaResumen, FiltrosBandeja, Pagina, SugerenciaRespuesta } from "./tipos";

/** Códigos de error de consultas y sugerencias que la UI trata en forma específica. */
export const CODIGO_CONSULTA = {
  FECHA_PROBLEMA_FUTURA: "FECHA_PROBLEMA_FUTURA",
  CANAL_INVALIDO: "CANAL_INVALIDO",
  AREA_INVALIDA: "AREA_INVALIDA",
  MODULO_INVALIDO: "MODULO_INVALIDO",
  DATOS_INVALIDOS: "DATOS_INVALIDOS",
  CONFLICTO_CONCURRENTE: "CONFLICTO_CONCURRENTE",
  ESTADO_NO_ADMITE_SUGERENCIA: "ESTADO_NO_ADMITE_SUGERENCIA",
  TRANSICION_INVALIDA: "TRANSICION_INVALIDA",
  CANCELADO: "CANCELADO",
} as const;

const MENSAJE_RESPUESTA_INVALIDA = "Ocurrió un problema inesperado. Intentá de nuevo en unos minutos.";

/** Control mínimo de forma: una respuesta inesperada no debe romper la pantalla. */
function exigir(condicion: boolean): void {
  if (!condicion) throw new ErrorApi(200, "RESPUESTA_INVALIDA", MENSAJE_RESPUESTA_INVALIDA);
}

export async function listarConsultas(filtros: FiltrosBandeja, signal?: AbortSignal): Promise<Pagina<ConsultaResumen>> {
  if (usarMocks()) return listarConsultasMock(filtros);
  const pagina = await pedir<Pagina<ConsultaResumen>>("/consultas", {
    query: {
      estado: filtros.estado,
      canal: filtros.canal,
      desde: filtros.desde,
      hasta: filtros.hasta,
      pagina: filtros.pagina,
      tamano: filtros.tamano,
    },
    signal,
  });
  exigir(Array.isArray(pagina?.items) && typeof pagina.total === "number");
  return pagina;
}

export async function obtenerConsulta(id: string, signal?: AbortSignal): Promise<ConsultaDetalle> {
  if (usarMocks()) return obtenerConsultaMock(id);
  const consulta = await pedir<ConsultaDetalle>(`/consultas/${encodeURIComponent(id)}`, { signal });
  exigir(typeof consulta?.id === "string" && typeof consulta.anonimizacion === "object" && consulta.anonimizacion !== null);
  return { ...consulta, sugerencias: Array.isArray(consulta.sugerencias) ? consulta.sugerencias : [] };
}

export function registrarConsulta(datos: ConsultaCrear): Promise<ConsultaDetalle> {
  if (usarMocks()) return registrarConsultaMock(datos);
  return pedir<ConsultaDetalle>("/consultas", { method: "POST", body: datos });
}

/**
 * Pide la sugerencia RAG. Siempre 200 para EX-01/03/08/10 (ver `SugerenciaRespuesta`);
 * 409 `ESTADO_NO_ADMITE_SUGERENCIA` / `CONFLICTO_CONCURRENTE` llegan como `ErrorApi`.
 * `signal` permite cancelar la espera (heurística 3); el backend puede terminar igual.
 */
export async function pedirSugerencia(id: string, reintento: boolean, signal?: AbortSignal): Promise<SugerenciaRespuesta> {
  if (usarMocks()) return pedirSugerenciaMock(id, reintento, signal);
  const r = await pedir<SugerenciaRespuesta>(`/consultas/${encodeURIComponent(id)}/sugerencias`, {
    method: "POST",
    body: reintento ? { reintento: true } : {},
    signal,
  });
  exigir(Array.isArray(r?.avisos) && Array.isArray(r.fuentes) && typeof r.anonimizacion === "object" && r.anonimizacion !== null);
  return r;
}
