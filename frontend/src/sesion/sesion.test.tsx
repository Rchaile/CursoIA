import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { pedir } from "../api/client";
import { MENSAJE_EX04, MENSAJE_SESION_TERMINADA } from "../api/mensajes";
import { error, renderApp, sesion, simularFetch, ubicacion, type RespuestaSimulada } from "../test/utilidades";

/** Backend con sesión válida; `otro` responde el resto de los pedidos. */
function conSesion(datos = sesion(), otro: (metodo: string, ruta: string) => RespuestaSimulada = () => ({ status: 200, body: {} })) {
  return simularFetch((metodo, ruta) => {
    if (metodo === "GET" && ruta === "/sesion/yo") return { status: 200, body: datos };
    if (metodo === "DELETE" && ruta === "/sesion") return { status: 204 };
    return otro(metodo, ruta);
  });
}

describe("Sesión en el front", () => {
  it("con 200 en /sesion/yo muestra la pantalla protegida con usuario y perfil", async () => {
    conSesion();
    renderApp("/consultas");
    expect(await screen.findByRole("heading", { level: 1, name: "Bandeja de consultas" })).toBeInTheDocument();
    expect(screen.getByText("Operador Uno")).toBeInTheDocument();
  });

  it("el menú se dibuja con sesion.menu del backend, no con el perfil", async () => {
    conSesion(sesion({ perfil: { codigo: "OPERADOR", nombre: "Operador" }, menu: ["auditoria", "documentos"], pendientes: { documentos: 3 } }));
    renderApp("/documentos");
    const menu = await screen.findByRole("navigation", { name: "Menú principal" });
    const enlaces = within(menu).getAllByRole("link");
    expect(enlaces.map((e) => e.getAttribute("href"))).toEqual(["/documentos", "/auditoria"]);
    expect(within(menu).queryByText("Bandeja de consultas")).not.toBeInTheDocument();
    expect(within(menu).getByText("pendientes", { exact: false })).toBeInTheDocument();
  });

  it("perfil ADMIN sin pantallas: Inicio tiene h1 y el menú lo explica", async () => {
    conSesion(sesion({ perfil: { codigo: "ADMIN", nombre: "Administrador" }, menu: [] }));
    renderApp("/");
    expect(await screen.findByRole("heading", { level: 1, name: "Inicio" })).toBeInTheDocument();
    expect(screen.getAllByText("Tu perfil no tiene pantallas asignadas en esta versión.")).toHaveLength(2);
  });

  it("un 401 en cualquier llamada limpia la sesión y redirige con el aviso", async () => {
    conSesion(sesion(), () => error(401, "NO_AUTENTICADO", "Tu sesión venció por inactividad. Ingresá de nuevo."));
    const { router } = renderApp("/consultas");
    await screen.findByRole("heading", { level: 1, name: "Bandeja de consultas" });
    await act(async () => {
      await pedir("/consultas").catch(() => undefined);
    });
    expect(await screen.findByText(MENSAJE_SESION_TERMINADA)).toBeInTheDocument();
    expect(screen.queryByText("Operador Uno")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Usuario institucional")).toBeInTheDocument();
    expect(ubicacion(router)).toBe("/ingreso?volver=%2Fconsultas");
  });

  it("un 503 LOGIN_NO_DISPONIBLE durante el uso muestra el banner EX-04 sin cerrar la sesión", async () => {
    // Solo el pedido disparado a mano devuelve EX-04 (la bandeja carga vacía y no repite el mensaje).
    conSesion(sesion(), (_m, ruta) =>
      ruta === "/otro-pedido" ? error(503, "LOGIN_NO_DISPONIBLE", MENSAJE_EX04) : { status: 200, body: { items: [], total: 0, pagina: 1, tamano: 20 } },
    );
    renderApp("/consultas");
    await screen.findByRole("heading", { level: 1, name: "Bandeja de consultas" });
    await act(async () => {
      await pedir("/otro-pedido").catch(() => undefined);
    });
    expect(await screen.findByText(MENSAJE_EX04)).toBeInTheDocument();
    expect(screen.getByText("Operador Uno")).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "Cerrar aviso" }));
    expect(screen.queryByText(MENSAJE_EX04)).not.toBeInTheDocument();
  });

  it("EX-04 al cargar la sesión: error con Reintentar y banner en el ingreso", async () => {
    simularFetch(() => error(503, "LOGIN_NO_DISPONIBLE", MENSAJE_EX04));
    renderApp("/consultas");
    expect(await screen.findByText(MENSAJE_EX04)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });

  it("logout: DELETE /sesion con X-Requested-With, limpia el contexto y vuelve a /ingreso", async () => {
    const { pedidos } = conSesion();
    const { router } = renderApp("/consultas");
    await screen.findByRole("heading", { level: 1, name: "Bandeja de consultas" });
    await userEvent.setup().click(screen.getByRole("button", { name: "Salir" }));
    expect(await screen.findByLabelText("Usuario institucional")).toBeInTheDocument();
    expect(ubicacion(router)).toBe("/ingreso");
    expect(screen.queryByText(MENSAJE_SESION_TERMINADA)).not.toBeInTheDocument();
    const del = pedidos.find((p) => p.metodo === "DELETE");
    expect(del?.url).toBe("/api/v1/sesion");
    expect((del?.init.headers as Record<string, string>)["X-Requested-With"]).toBe("XMLHttpRequest");
    expect(del?.init.credentials).toBe("include");
  });

  it("tras el logout, volver a una ruta protegida pide ingresar", async () => {
    conSesion();
    const { router } = renderApp("/consultas");
    await screen.findByRole("heading", { level: 1, name: "Bandeja de consultas" });
    await userEvent.setup().click(screen.getByRole("button", { name: "Salir" }));
    await screen.findByLabelText("Usuario institucional");
    await act(async () => {
      await router.navigate("/consultas");
    });
    await waitFor(() => expect(ubicacion(router)).toBe("/ingreso"));
  });
});
