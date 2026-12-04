/** Fixtures sintéticos y backend simulado para los tests de las pantallas 1, 2 y 3 (T-19). */
import axe from "axe-core";
import { expect } from "vitest";
import { CATALOGOS_MOCK } from "../api/mocks/catalogos";
import type { ConsultaDetalle, ConsultaResumen, Pagina, SesionYo, SugerenciaRespuesta } from "../api/tipos";
import { sesion, simularFetch, type RespuestaSimulada } from "./utilidades";

export const ID_CONSULTA = "0c5e2f10-0000-4000-8000-000000001024";

export const SESION_SUPERVISOR: SesionYo = sesion({
  usuario: { id: "00000000-0000-4000-8000-000000000002", nombre: "Supervisor Uno", login: "supervisor1" },
  perfil: { codigo: "SUPERVISOR", nombre: "Supervisor" },
  menu: ["consultas", "aprobaciones", "tablero"],
});

export function consultaDetalle(parcial: Partial<ConsultaDetalle> = {}): ConsultaDetalle {
  return {
    id: ID_CONSULTA,
    numero: 1024,
    fecha_registro: "2026-12-03T13:05:00+00:00",
    fecha_problema: "2025-08-10",
    canal_id: 1,
    canal_codigo: "TELEFONO",
    area_id: 11,
    area_codigo: "FILIALES",
    modulo_id: 1,
    modulo_codigo: "SIA",
    solicitante: "Filial Sintética Norte",
    texto_original: "Rechazo B-412 para el afiliado 30123456.",
    texto_anonimizado: "Rechazo B-412 para el afiliado <DNI>.",
    anonimizacion: { completa: true, entidades: ["DNI"], cantidades: { DNI: 1 }, motivos: [] },
    estado: "ABIERTA",
    operador_id: "00000000-0000-4000-8000-000000000001",
    fecha_cierre: null,
    version: 1,
    derivaciones: [],
    respuesta: null,
    sugerencias: [],
    ...parcial,
  };
}

export function resumen(parcial: Partial<ConsultaResumen> = {}): ConsultaResumen {
  return {
    id: ID_CONSULTA,
    numero: 1024,
    fecha_registro: "2026-12-03T13:05:00+00:00",
    fecha_problema: "2025-08-10",
    canal_id: 1,
    canal_codigo: "TELEFONO",
    solicitante: "Filial Sintética Norte",
    estado: "ABIERTA",
    marca_codigo: null,
    operador_id: "00000000-0000-4000-8000-000000000001",
    ...parcial,
  };
}

export function pagina(items: ConsultaResumen[], total = items.length, numero = 1, tamano = 20): Pagina<ConsultaResumen> {
  return { items, total, pagina: numero, tamano };
}

type Respuesta = RespuestaSimulada | Promise<RespuestaSimulada>;

export interface OpcionesBackend {
  sesion?: SesionYo;
  bandeja?: (query: URLSearchParams) => Respuesta;
  consulta?: () => Respuesta;
  registrar?: (cuerpo: unknown) => Respuesta;
  sugerencia?: (cuerpo: unknown, init: RequestInit) => Respuesta;
  catalogo?: (tipo: string) => Respuesta;
}

/** Backend simulado con sesión válida y catálogos de `CATALOGOS_MOCK`. */
export function backend(o: OpcionesBackend = {}) {
  return simularFetch((metodo, ruta, init, url) => {
    if (metodo === "GET" && ruta === "/sesion/yo") return { status: 200, body: o.sesion ?? sesion() };
    if (metodo === "DELETE" && ruta === "/sesion") return { status: 204 };
    const cat = /^\/catalogos\/(\w+)$/.exec(ruta);
    if (metodo === "GET" && cat?.[1]) {
      const tipo = cat[1];
      if (o.catalogo) return o.catalogo(tipo);
      return { status: 200, body: CATALOGOS_MOCK[tipo as keyof typeof CATALOGOS_MOCK] ?? [] };
    }
    const cuerpo = typeof init.body === "string" ? (JSON.parse(init.body) as unknown) : undefined;
    if (metodo === "GET" && ruta === "/consultas") return o.bandeja ? o.bandeja(queryDe(url)) : { status: 200, body: pagina([]) };
    if (metodo === "POST" && ruta === "/consultas") return o.registrar ? o.registrar(cuerpo) : { status: 201, body: consultaDetalle() };
    if (metodo === "POST" && /^\/consultas\/[^/]+\/sugerencias$/.test(ruta)) {
      return o.sugerencia ? o.sugerencia(cuerpo, init) : { status: 500, body: undefined };
    }
    if (metodo === "GET" && /^\/consultas\/[^/]+$/.test(ruta)) return o.consulta ? o.consulta() : { status: 200, body: consultaDetalle() };
    return { status: 404, body: { error: { codigo: "NO_ENCONTRADO", mensaje: "No existe." } } };
  });
}

/** Query string de un pedido registrado. */
export function queryDe(url: string): URLSearchParams {
  return new URLSearchParams(url.split("?")[1] ?? "");
}

export function ok(body: unknown): RespuestaSimulada {
  return { status: 200, body };
}

export function respuestaOk(r: SugerenciaRespuesta): RespuestaSimulada {
  return { status: 200, body: r };
}

export async function sinViolacionesAxe(container: HTMLElement) {
  // color-contrast no se puede medir en jsdom (sin layout); se verificó a mano en estilos.css.
  const resultado = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
  expect(resultado.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
}
