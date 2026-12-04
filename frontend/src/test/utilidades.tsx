import { render } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { vi } from "vitest";
import type { SesionYo } from "../api/tipos";
import { rutas } from "../rutas";
import { ProveedorSesion } from "../sesion/ProveedorSesion";

export interface RespuestaSimulada {
  status: number;
  body?: unknown;
}

export interface PedidoRegistrado {
  metodo: string;
  url: string;
  init: RequestInit;
}

type Manejador = (
  metodo: string,
  ruta: string,
  init: RequestInit,
  url: string,
) => RespuestaSimulada | Promise<RespuestaSimulada>;

/** Reemplaza `fetch` global; `ruta` llega sin el prefijo `/api/v1`. */
export function simularFetch(manejador: Manejador) {
  const pedidos: PedidoRegistrado[] = [];
  const fn = vi.fn(async (entrada: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(entrada);
    const metodo = (init.method ?? "GET").toUpperCase();
    pedidos.push({ metodo, url, init });
    const ruta = url.replace(/^\/api\/v1/, "").split("?")[0] ?? "";
    const { status, body } = await manejador(metodo, ruta, init, url);
    return new Response(status === 204 || body === undefined ? null : JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fn);
  return { fn, pedidos };
}

export function error(status: number, codigo: string, mensaje: string): RespuestaSimulada {
  return { status, body: { error: { codigo, mensaje, campo: null } } };
}

export function sesion(parcial: Partial<SesionYo> = {}): SesionYo {
  return {
    usuario: { id: "00000000-0000-4000-8000-000000000001", nombre: "Operador Uno", login: "operador1" },
    perfil: { codigo: "OPERADOR", nombre: "Operador" },
    menu: ["consultas", "nueva_consulta"],
    pendientes: {},
    ...parcial,
  };
}

export function renderApp(rutaInicial: string) {
  const router = createMemoryRouter(rutas, { initialEntries: [rutaInicial] });
  const utils = render(
    <ProveedorSesion>
      <RouterProvider router={router} />
    </ProveedorSesion>,
  );
  return { ...utils, router };
}

export function ubicacion(router: ReturnType<typeof createMemoryRouter>): string {
  const { pathname, search } = router.state.location;
  return `${pathname}${search}`;
}
