/** Acciones directas en la bandeja y "No se resolvió" (pedido del 2026-12-14). */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { ConsultaDetalle, ConsultaResumen, EstadoConsulta, RespuestaDetalle } from "../api/tipos";
import { backend, consultaDetalle, ID_CONSULTA, ok, pagina, resumen, SESION_SUPERVISOR, sinViolacionesAxe } from "../test/consultas";
import { renderApp } from "../test/utilidades";

const RESPUESTA: RespuestaDetalle = {
  id: "3c000000-0000-4000-8000-000000000001",
  sugerencia_id: null,
  texto: "Cargar el formulario F-60.",
  origen: "MANUAL",
  marca_codigo: "RESOLUCION_MANUAL",
  motivo: "m",
  operador_id: "00000000-0000-4000-8000-000000000001",
  fecha_envio: "2026-12-03T14:00:00+00:00",
};
const RESPONDIDA = consultaDetalle({ estado: "RESPONDIDA", version: 5, respuesta: RESPUESTA });
const REABIERTA: ConsultaDetalle = consultaDetalle({
  estado: "EN_ANALISIS",
  version: 6,
  respuestas_descartadas: [
    { ...RESPUESTA, motivo_descarte: "Sigue el rechazo.", descartada_por: RESPUESTA.operador_id, descartada_en: "2026-12-04T14:00:00+00:00" },
  ],
});

const fila = (parcial: Partial<ConsultaResumen>) => () => ok(pagina([resumen(parcial)]));

async function nombres(): Promise<string[]> {
  const celda = within(await screen.findByRole("table")).getAllByRole("cell").slice(-1)[0] as HTMLElement;
  return [...within(celda).queryAllByRole("link"), ...within(celda).queryAllByRole("button")].map((x) => (x.textContent ?? "").split(" consulta #")[0] ?? "");
}

describe("Bandeja · acciones por fila", () => {
  it.each<[EstadoConsulta, boolean, string[]]>([
    ["ABIERTA", false, ["Pedir sugerencia"]],
    ["PENDIENTE_SUGERENCIA", false, ["Pedir sugerencia", "Resolver a mano", "Derivar"]],
    ["EN_ANALISIS", false, ["Ver sugerencia", "Resolver a mano", "Derivar"]],
    ["EN_ANALISIS", true, ["Ver sugerencia", "Responder con Nivel 2", "Resolver a mano", "Derivar"]],
    ["REVISION_ANONIMIZACION", false, ["Revisar datos"]],
    ["DERIVADA", false, ["Registrar retorno"]],
    ["RESPONDIDA", false, ["Cerrar", "No se resolvió"]],
    ["CERRADA", false, ["Ver"]],
  ])("%s (retorno de Nivel 2: %s)", async (estado, con_retorno_nivel2, esperadas) => {
    backend({ bandeja: fila({ estado, con_retorno_nivel2 }) });
    const { container } = renderApp("/consultas");
    expect(await nombres()).toEqual(esperadas);
    await sinViolacionesAxe(container);
  });

  it("supervisor: en una consulta ajena solo Ver; en la propia, todas", async () => {
    const propia = { id: "0c5e2f10-0000-4000-8000-000000001025", numero: 1025, operador_id: SESION_SUPERVISOR.usuario.id };
    backend({
      sesion: SESION_SUPERVISOR,
      bandeja: () => ok(pagina([resumen({ estado: "RESPONDIDA" }), resumen({ estado: "RESPONDIDA", ...propia })])),
    });
    renderApp("/consultas");
    expect(await screen.findByRole("button", { name: "Cerrar consulta #1025" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cerrar consulta #1024" })).toBeNull();
    expect(screen.getByRole("link", { name: "Ver consulta #1024" })).toBeInTheDocument();
  });

  it("cierra sin salir de la lista, la actualiza y devuelve el foco a la fila", async () => {
    let estado: EstadoConsulta = "RESPONDIDA";
    const pedidos: unknown[] = [];
    backend({
      bandeja: () => ok(pagina([resumen({ estado })])),
      consulta: () => ok(RESPONDIDA),
      accion: (_m, sub, cuerpo) => {
        pedidos.push([sub, cuerpo]);
        estado = "CERRADA";
        return ok({ ...RESPONDIDA, estado, version: 6 });
      },
    });
    const { router } = renderApp("/consultas");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Cerrar consulta #1024" }));
    const dlg = await screen.findByRole("dialog");
    // Desde la lista no se ve la consulta: el diálogo la muestra, con la respuesta que se está por cerrar.
    expect(within(dlg).getByText(RESPONDIDA.texto_anonimizado as string)).toBeInTheDocument();
    expect(within(dlg).getByText("Cargar el formulario F-60.")).toBeInTheDocument();
    await user.click(within(dlg).getByRole("button", { name: "Cerrar consulta" }));
    expect(await screen.findByText("Consulta #1024 cerrada.")).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Ver consulta #1024" })).toBeInTheDocument();
    expect(pedidos).toEqual([["/cierre", { version_esperada: 5 }]]);
    expect(router.state.location.pathname).toBe("/consultas");
    await waitFor(() => expect(screen.getByRole("link", { name: "Consulta #1024" })).toHaveFocus());
  });

  it("si la consulta cambió mientras tanto, avisa y actualiza en vez de abrir la acción", async () => {
    backend({ bandeja: fila({ estado: "RESPONDIDA" }), consulta: () => ok(consultaDetalle({ estado: "CERRADA" })) });
    renderApp("/consultas");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Cerrar consulta #1024" }));
    expect(await screen.findByText(/ya no admite esa acción/)).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("Pedir sugerencia entra a la consulta y la pide sola", async () => {
    const { pedidos } = backend({ bandeja: fila({ estado: "ABIERTA" }) });
    const { router } = renderApp("/consultas");
    await userEvent.setup().click(await screen.findByRole("link", { name: "Pedir sugerencia consulta #1024" }));
    await waitFor(() => expect(pedidos.some((p) => JSON.stringify(p).includes("/sugerencias"))).toBe(true));
    expect(router.state.location.pathname).toBe(`/consultas/${ID_CONSULTA}`);
  });
});

describe("No se resolvió", () => {
  it("pide el motivo, vuelve a En análisis y muestra la respuesta anterior", async () => {
    const cuerpos: unknown[] = [];
    backend({
      consulta: () => ok(RESPONDIDA),
      accion: (_m, sub, cuerpo) => {
        cuerpos.push([sub, cuerpo]);
        return ok(REABIERTA);
      },
    });
    const { container } = renderApp(`/consultas/${ID_CONSULTA}`);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "No se resolvió" }));
    const dlg = await screen.findByRole("dialog");
    await user.click(within(dlg).getByRole("button", { name: "Volver a En análisis" }));
    expect(within(dlg).getByText("Escribí el motivo.")).toBeInTheDocument();
    expect(cuerpos).toHaveLength(0);
    await user.type(within(dlg).getByLabelText(/Motivo/), "Sigue el rechazo.");
    await user.click(within(dlg).getByRole("button", { name: "Volver a En análisis" }));
    expect(await screen.findByRole("heading", { name: "Respuestas que no resolvieron" })).toBeInTheDocument();
    expect(cuerpos).toEqual([["/reapertura", { motivo: "Sigue el rechazo.", version_esperada: 5 }]]);
    expect(screen.getByText("Cargar el formulario F-60.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Resolver a mano" })).toBeInTheDocument();
    await sinViolacionesAxe(container);
  });
});
