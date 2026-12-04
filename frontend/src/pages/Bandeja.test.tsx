import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { MSJ } from "../consultas/mensajes";
import { backend, ID_CONSULTA, pagina, queryDe, resumen, SESION_SUPERVISOR, sinViolacionesAxe } from "../test/consultas";
import { error, renderApp, ubicacion } from "../test/utilidades";

const pedidosBandeja = (pedidos: { metodo: string; url: string }[]) =>
  pedidos.filter((p) => p.metodo === "GET" && p.url.startsWith("/api/v1/consultas") && !p.url.startsWith("/api/v1/consultas/"));

describe("Pantalla 1 · Bandeja de consultas", () => {
  it("columna Asunto después del número: texto plano completo, y '(sin asunto)' si es null", async () => {
    const largo = "Error al cargar orden de práctica con rechazo B-412 del <DNI> en el SIA";
    backend({
      bandeja: () => ({
        status: 200,
        body: pagina([
          resumen({ asunto: largo }),
          resumen({ id: "0c5e2f10-0000-4000-8000-000000001021", numero: 1021, asunto: null }),
          resumen({ id: "0c5e2f10-0000-4000-8000-000000001022", numero: 1022, asunto: "<b>x</b>" }),
        ]),
      }),
    });
    renderApp("/consultas");
    const tabla = await screen.findByRole("table");
    const cabeceras = within(tabla).getAllByRole("columnheader").map((h) => h.textContent);
    expect(cabeceras.slice(0, 2)).toEqual(["Nº", "Asunto"]);
    const filas = within(tabla).getAllByRole("row");
    const primera = within(filas[1] as HTMLElement);
    expect(primera.getByText(largo)).toHaveAttribute("title", largo);
    expect(within(filas[2] as HTMLElement).getByText("(sin asunto)")).toHaveClass("atenuado");
    expect(within(filas[3] as HTMLElement).getByText("<b>x</b>")).toBeInTheDocument(); // texto, no HTML
  });

  it("muestra la tabla con nº, fechas, canal, solicitante, estado (texto) y marca", async () => {
    backend({
      bandeja: () => ({
        status: 200,
        body: pagina([
          resumen(),
          resumen({ id: "0c5e2f10-0000-4000-8000-000000001021", numero: 1021, estado: "CERRADA", canal_id: 2, canal_codigo: "CORREO", marca_codigo: "RESOLUCION_MANUAL" }),
        ]),
      }),
    });
    renderApp("/consultas");
    const tabla = await screen.findByRole("table");
    const filas = within(tabla).getAllByRole("row");
    expect(filas).toHaveLength(3);
    const primera = within(filas[1] as HTMLElement);
    expect(primera.getByRole("link", { name: "Consulta #1024" })).toHaveAttribute("href", `/consultas/${ID_CONSULTA}`);
    expect(primera.getByText("10/08/2025")).toBeInTheDocument();
    expect(primera.getByText("03/12/2026 10:05")).toBeInTheDocument(); // hora de Argentina
    expect(primera.getByText("Teléfono")).toBeInTheDocument();
    expect(primera.getByText("Filial Sintética Norte")).toBeInTheDocument();
    expect(primera.getByText("Abierta")).toBeInTheDocument();
    const segunda = within(filas[2] as HTMLElement);
    expect(segunda.getByText("Cerrada")).toBeInTheDocument();
    expect(segunda.getByText("Correo")).toBeInTheDocument();
    expect(segunda.getByText("Resolución manual")).toBeInTheDocument();
    expect(screen.getByText("Mostrando 1–2 de 2 consultas")).toBeInTheDocument();
  });

  it("el operador ve Registrar; el supervisor solo lee (sin Registrar)", async () => {
    backend({ bandeja: () => ({ status: 200, body: pagina([resumen()]) }) });
    renderApp("/consultas");
    expect(await screen.findByRole("link", { name: "Registrar consulta" })).toHaveAttribute("href", "/consultas/nueva");
  });

  it("supervisor: ve la tabla de la mesa compartida pero no Registrar", async () => {
    backend({ sesion: SESION_SUPERVISOR, bandeja: () => ({ status: 200, body: pagina([resumen()]) }) });
    renderApp("/consultas");
    await screen.findByRole("table");
    expect(screen.queryByRole("link", { name: "Registrar consulta" })).not.toBeInTheDocument();
  });

  it("1b · bandeja vacía: 'No hay consultas abiertas' con Registrar (una sola vez)", async () => {
    backend();
    renderApp("/consultas");
    expect(await screen.findByText(MSJ.bandejaVacia)).toBeInTheDocument();
    expect(screen.queryByText(/No tenés/)).not.toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Registrar consulta" })).toHaveLength(1);
  });

  it("1b · supervisor: bandeja vacía sin Registrar", async () => {
    backend({ sesion: SESION_SUPERVISOR });
    renderApp("/consultas");
    expect(await screen.findByText(MSJ.bandejaVacia)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Registrar consulta" })).not.toBeInTheDocument();
  });

  it("filtra por estado, canal y fechas (en la URL y en la query) y ofrece limpiar si no hay resultados", async () => {
    const { pedidos } = backend();
    const { router } = renderApp("/consultas");
    await screen.findByText(MSJ.bandejaVacia);
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText("Estado"), "PENDIENTE_SUGERENCIA");
    await waitFor(() => expect(screen.getByRole("option", { name: "Teléfono" })).toBeInTheDocument());
    await user.selectOptions(screen.getByLabelText("Canal"), "1");
    fireEvent.change(screen.getByLabelText("Registrada desde"), { target: { value: "2026-12-01" } });
    fireEvent.change(screen.getByLabelText("Registrada hasta"), { target: { value: "2026-12-04" } });
    await user.click(screen.getByRole("button", { name: "Filtrar" }));

    expect(await screen.findByText(MSJ.bandejaSinResultados)).toBeInTheDocument();
    const q = queryDe(pedidosBandeja(pedidos).slice(-1)[0]?.url ?? "");
    expect(q.get("estado")).toBe("PENDIENTE_SUGERENCIA");
    expect(q.get("canal")).toBe("1");
    expect(q.get("desde")).toBe("2026-12-01");
    expect(q.get("hasta")).toBe("2026-12-04");
    expect(q.get("tamano")).toBe("20");
    expect(ubicacion(router)).toContain("estado=PENDIENTE_SUGERENCIA");

    await user.click(screen.getAllByRole("button", { name: "Limpiar filtros" })[1] as HTMLElement);
    expect(await screen.findByText(MSJ.bandejaVacia)).toBeInTheDocument();
    expect(ubicacion(router)).toBe("/consultas");
  });

  it("valida 'desde' ≤ 'hasta' antes de pedir (heurística 5)", async () => {
    const { pedidos } = backend();
    renderApp("/consultas");
    await screen.findByText(MSJ.bandejaVacia);
    const antes = pedidosBandeja(pedidos).length;
    fireEvent.change(screen.getByLabelText("Registrada desde"), { target: { value: "2026-12-04" } });
    fireEvent.change(screen.getByLabelText("Registrada hasta"), { target: { value: "2026-12-01" } });
    await userEvent.setup().click(screen.getByRole("button", { name: "Filtrar" }));
    const hasta = screen.getByLabelText("Registrada hasta");
    expect(hasta).toHaveAttribute("aria-invalid", "true");
    expect(hasta).toHaveAccessibleDescription("La fecha «hasta» no puede ser anterior a «desde».");
    expect(hasta).toHaveFocus();
    expect(pedidosBandeja(pedidos)).toHaveLength(antes);
  });

  it("pagina con Anterior / Siguiente", async () => {
    const { pedidos } = backend({
      bandeja: (q) => {
        const n = Number(q.get("pagina") ?? "1");
        return { status: 200, body: pagina([resumen({ numero: 1000 + n })], 45, n, 20) };
      },
    });
    renderApp("/consultas");
    expect(await screen.findByText("Página 1 de 3")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Anterior" })).toBeDisabled();
    await userEvent.setup().click(screen.getByRole("button", { name: "Siguiente" }));
    expect(await screen.findByText("Página 2 de 3")).toBeInTheDocument();
    expect(queryDe(pedidosBandeja(pedidos).slice(-1)[0]?.url ?? "").get("pagina")).toBe("2");
    expect(screen.getByText("Mostrando 21–21 de 45 consultas")).toBeInTheDocument();
  });

  it("página fuera de rango (items vacíos con total > 0): ofrece volver a la página 1", async () => {
    const { pedidos } = backend({
      bandeja: (q) => (q.get("pagina") === "9" ? { status: 200, body: pagina([], 45, 9, 20) } : { status: 200, body: pagina([resumen()], 45, 1, 20) }),
    });
    const { router } = renderApp("/consultas?pagina=9");
    expect(await screen.findByText(MSJ.paginaFueraDeRango)).toBeInTheDocument();
    expect(screen.queryByText(MSJ.bandejaVacia)).not.toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "Ir a la página 1" }));
    expect(await screen.findByRole("table")).toBeInTheDocument();
    expect(ubicacion(router)).toBe("/consultas");
    expect(queryDe(pedidosBandeja(pedidos).slice(-1)[0]?.url ?? "").get("pagina")).toBe("1");
  });

  it("tamano 0 en la respuesta no rompe la paginación", async () => {
    backend({ bandeja: () => ({ status: 200, body: pagina([resumen()], 1, 1, 0) }) });
    renderApp("/consultas");
    expect(await screen.findByText("Mostrando 1–1 de 1 consulta")).toBeInTheDocument();
    expect(screen.queryByText(/Infinity|NaN/)).not.toBeInTheDocument();
  });

  it("error del servidor: mensaje en español y Reintentar", async () => {
    let fallar = true;
    backend({
      bandeja: () => (fallar ? error(500, "ERROR_INTERNO", "Ocurrió un error inesperado. Intentá de nuevo en unos minutos.") : { status: 200, body: pagina([resumen()]) }),
    });
    renderApp("/consultas");
    expect(await screen.findByText("No pudimos cargar la bandeja")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Ocurrió un error inesperado");
    fallar = false;
    await userEvent.setup().click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("table")).toBeInTheDocument();
  });

  it("sin violaciones de axe con datos", async () => {
    backend({ bandeja: () => ({ status: 200, body: pagina([resumen()]) }) });
    const { container } = renderApp("/consultas");
    await screen.findByRole("table");
    await sinViolacionesAxe(container);
  });
});
