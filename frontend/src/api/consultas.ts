/**
 * Endpoints de consultas y sugerencias (docs/05 "Consultas (T-16)" y "Contrato central").
 * Los errores llegan como `ErrorApi` (código de negocio + mensaje en español + campo).
 */
import { ErrorApi, pedir } from "./client";
import { usarMocks } from "./config";
import {
  accionSugerenciaMock,
  cerrarConsultaMock,
  derivarConsultaMock,
  listarConsultasMock,
  modificarConsultaMock,
  obtenerConsultaMock,
  pedirSugerenciaMock,
  reabrirConsultaMock,
  registrarConsultaMock,
  registrarRespuestaMock,
  registrarRetornoMock,
  revisarEntradaMock,
  revisarSugerenciaMock,
} from "./mocks/consultas";
import type {
  AccionSugerenciaCuerpo,
  CierreConsulta,
  Reapertura,
  ConsultaCrear,
  ConsultaDetalle,
  ConsultaModificar,
  ConsultaResumen,
  DerivacionCrear,
  FiltrosBandeja,
  Pagina,
  RespuestaCrear,
  RetornoNivel2,
  RevisionAnonimizacionCuerpo,
  SugerenciaRespuesta,
} from "./tipos";

/** Códigos de error de consultas y sugerencias que la UI trata en forma específica. */
export const CODIGO_CONSULTA = {
  FECHA_PROBLEMA_FUTURA: "FECHA_PROBLEMA_FUTURA",
  ASUNTO_CON_DATOS_PERSONALES: "ASUNTO_CON_DATOS_PERSONALES",
  CANAL_INVALIDO: "CANAL_INVALIDO",
  AREA_INVALIDA: "AREA_INVALIDA",
  MODULO_INVALIDO: "MODULO_INVALIDO",
  DATOS_INVALIDOS: "DATOS_INVALIDOS",
  CONFLICTO_CONCURRENTE: "CONFLICTO_CONCURRENTE",
  ESTADO_NO_ADMITE_SUGERENCIA: "ESTADO_NO_ADMITE_SUGERENCIA",
  TRANSICION_INVALIDA: "TRANSICION_INVALIDA",
  CANCELADO: "CANCELADO",
  // T-21: resolución, derivación y cierre (docs/05).
  SUGERENCIA_EN_REVISION: "SUGERENCIA_EN_REVISION",
  SUGERENCIA_SIN_TEXTO: "SUGERENCIA_SIN_TEXTO",
  SUGERENCIA_NO_DISPONIBLE: "SUGERENCIA_NO_DISPONIBLE",
  DERIVACION_YA_RESPONDIDA: "DERIVACION_YA_RESPONDIDA",
  AREA_DESTINO_INVALIDA: "AREA_DESTINO_INVALIDA",
  ORIGEN_INCONSISTENTE: "ORIGEN_INCONSISTENTE",
  MARCA_INVALIDA: "MARCA_INVALIDA",
  MOTIVO_OBLIGATORIO: "MOTIVO_OBLIGATORIO",
  CONFIRMACION_REQUERIDA: "CONFIRMACION_REQUERIDA",
  MARCAS_SIN_RESOLVER: "MARCAS_SIN_RESOLVER",
  ANONIMIZACION_INSEGURA: "ANONIMIZACION_INSEGURA",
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

/** Control de forma de un `ConsultaDetalle` (lo devuelven el GET y todas las acciones de T-21). */
function normalizarDetalle(consulta: ConsultaDetalle): ConsultaDetalle {
  exigir(typeof consulta?.id === "string" && typeof consulta.anonimizacion === "object" && consulta.anonimizacion !== null);
  return {
    ...consulta,
    sugerencias: Array.isArray(consulta.sugerencias) ? consulta.sugerencias : [],
    derivaciones: Array.isArray(consulta.derivaciones) ? consulta.derivaciones : [],
  };
}

export async function obtenerConsulta(id: string, signal?: AbortSignal): Promise<ConsultaDetalle> {
  if (usarMocks()) return obtenerConsultaMock(id);
  return normalizarDetalle(await pedir<ConsultaDetalle>(`/consultas/${encodeURIComponent(id)}`, { signal }));
}

export function registrarConsulta(datos: ConsultaCrear): Promise<ConsultaDetalle> {
  if (usarMocks()) return registrarConsultaMock(datos);
  return pedir<ConsultaDetalle>("/consultas", { method: "POST", body: datos });
}

/**
 * Edita la consulta (solo OPERADOR; `ABIERTA`, `PENDIENTE_SUGERENCIA` o `EN_ANALISIS`). 200 `ConsultaDetalle`;
 * 409 `CONFLICTO_CONCURRENTE` / `TRANSICION_INVALIDA` y 422 con `campo` llegan como `ErrorApi`.
 */
export async function modificarConsulta(id: string, cuerpo: ConsultaModificar): Promise<ConsultaDetalle> {
  if (usarMocks()) return modificarConsultaMock(id, cuerpo);
  return normalizarDetalle(await pedir<ConsultaDetalle>(`/consultas/${encodeURIComponent(id)}`, { method: "PATCH", body: cuerpo }));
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

/* ---------------------------------------------------------------- Resolución (T-21, docs/05) */
/* Todas responden el `ConsultaDetalle` actualizado. 409 (`TRANSICION_INVALIDA`, `CONFLICTO_CONCURRENTE`, …)
   y 422 (con `campo`) llegan como `ErrorApi`. */

const base = (id: string) => `/consultas/${encodeURIComponent(id)}`;

export async function accionSugerencia(id: string, sid: string, cuerpo: AccionSugerenciaCuerpo): Promise<ConsultaDetalle> {
  if (usarMocks()) return accionSugerenciaMock(id, sid, cuerpo);
  return normalizarDetalle(
    await pedir<ConsultaDetalle>(`${base(id)}/sugerencias/${encodeURIComponent(sid)}`, { method: "PATCH", body: cuerpo }),
  );
}

/** Revisión manual EX-08 de una sugerencia con datos resaltados. */
export async function revisarAnonimizacionSugerencia(
  id: string,
  sid: string,
  cuerpo: RevisionAnonimizacionCuerpo,
): Promise<ConsultaDetalle> {
  if (usarMocks()) return revisarSugerenciaMock(id, sid, cuerpo);
  return normalizarDetalle(
    await pedir<ConsultaDetalle>(`${base(id)}/sugerencias/${encodeURIComponent(sid)}/anonimizacion`, { method: "PATCH", body: cuerpo }),
  );
}

/** Revisión manual del texto anonimizado de una entrada incompleta. */
export async function revisarAnonimizacionEntrada(id: string, cuerpo: RevisionAnonimizacionCuerpo): Promise<ConsultaDetalle> {
  if (usarMocks()) return revisarEntradaMock(id, cuerpo);
  return normalizarDetalle(await pedir<ConsultaDetalle>(`${base(id)}/anonimizacion`, { method: "PATCH", body: cuerpo }));
}

export async function derivarConsulta(id: string, cuerpo: DerivacionCrear): Promise<ConsultaDetalle> {
  if (usarMocks()) return derivarConsultaMock(id, cuerpo);
  return normalizarDetalle(await pedir<ConsultaDetalle>(`${base(id)}/derivaciones`, { method: "POST", body: cuerpo }));
}

export async function registrarRetorno(id: string, did: string, cuerpo: RetornoNivel2): Promise<ConsultaDetalle> {
  if (usarMocks()) return registrarRetornoMock(id, did, cuerpo);
  return normalizarDetalle(
    await pedir<ConsultaDetalle>(`${base(id)}/derivaciones/${encodeURIComponent(did)}`, { method: "PATCH", body: cuerpo }),
  );
}

export async function registrarRespuesta(id: string, cuerpo: RespuestaCrear): Promise<ConsultaDetalle> {
  if (usarMocks()) return registrarRespuestaMock(id, cuerpo);
  return normalizarDetalle(await pedir<ConsultaDetalle>(`${base(id)}/respuesta`, { method: "POST", body: cuerpo }));
}

export async function cerrarConsulta(id: string, cuerpo: CierreConsulta): Promise<ConsultaDetalle> {
  if (usarMocks()) return cerrarConsultaMock(id, cuerpo);
  return normalizarDetalle(await pedir<ConsultaDetalle>(`${base(id)}/cierre`, { method: "POST", body: cuerpo }));
}

/** "No se resolvió": la respuesta queda en el historial y la consulta vuelve a En análisis. */
export async function reabrirConsulta(id: string, cuerpo: Reapertura): Promise<ConsultaDetalle> {
  if (usarMocks()) return reabrirConsultaMock(id, cuerpo);
  return normalizarDetalle(await pedir<ConsultaDetalle>(`${base(id)}/reapertura`, { method: "POST", body: cuerpo }));
}
