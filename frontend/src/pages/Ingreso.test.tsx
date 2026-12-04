import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { describe, expect, it } from "vitest";
import { MENSAJE_EX04 } from "../api/mensajes";
import { error, renderApp, sesion, simularFetch, ubicacion, type RespuestaSimulada } from "../test/utilidades";

const PASSWORD = "Clave-Sintetica-123";

function sinSesionYLogin(respuestaLogin: () => RespuestaSimulada | Promise<RespuestaSimulada>) {
  return simularFetch((metodo, ruta) => {
    if (metodo === "GET" && ruta === "/sesion/yo") return error(401, "NO_AUTENTICADO", "Tenés que iniciar sesión para continuar.");
    if (metodo === "POST" && ruta === "/sesion") return respuestaLogin();
    return { status: 404, body: { error: { codigo: "NO_ENCONTRADO", mensaje: "No existe." } } };
  });
}

async function completarYEnviar(usuario = "operador1", password = PASSWORD) {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Usuario institucional"), usuario);
  await user.type(screen.getByLabelText("Contraseña"), password);
  await user.click(screen.getByRole("button", { name: "Ingresar" }));
  return user;
}

function contrasenaNoQuedaExpuesta(container: HTMLElement, router: Parameters<typeof ubicacion>[0]) {
  expect(container.innerHTML).not.toContain(PASSWORD);
  expect(screen.getByLabelText("Contraseña")).toHaveValue("");
  expect(ubicacion(router)).not.toContain(PASSWORD);
  expect(localStorage.length).toBe(0);
  expect(sessionStorage.length).toBe(0);
}

async function sinViolacionesAxe(container: HTMLElement) {
  // color-contrast no se puede medir en jsdom (sin layout); se verificó a mano en estilos.css.
  const resultado = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
  expect(resultado.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
}

describe("Pantalla 0 · Ingreso", () => {
  it("sin sesión, una ruta protegida redirige a /ingreso con la ruta pedida", async () => {
    sinSesionYLogin(() => ({ status: 200, body: sesion() }));
    const { router } = renderApp("/consultas/nueva");
    await screen.findByLabelText("Usuario institucional");
    expect(ubicacion(router)).toBe("/ingreso?volver=%2Fconsultas%2Fnueva");
  });

  it("login OK manda POST /sesion seguro y vuelve a la ruta pedida", async () => {
    const { pedidos } = sinSesionYLogin(() => ({ status: 200, body: sesion() }));
    const { router } = renderApp("/consultas/nueva");
    await completarYEnviar();
    expect(await screen.findByRole("heading", { level: 1, name: /Nueva consulta/ })).toBeInTheDocument();
    expect(ubicacion(router)).toBe("/consultas/nueva");

    const login = pedidos.find((p) => p.metodo === "POST");
    expect(login).toBeDefined();
    expect(login?.url).toBe("/api/v1/sesion");
    expect(login?.url).not.toContain(PASSWORD);
    expect(login?.init.credentials).toBe("include");
    expect((login?.init.headers as Record<string, string>)["X-Requested-With"]).toBe("XMLHttpRequest");
    expect(JSON.parse(String(login?.init.body))).toEqual({ usuario: "operador1", password: PASSWORD });
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it("foco inicial en el usuario", async () => {
    sinSesionYLogin(() => ({ status: 200, body: sesion() }));
    renderApp("/ingreso");
    const usuario = await screen.findByLabelText("Usuario institucional");
    await waitFor(() => expect(usuario).toHaveFocus());
    expect(usuario).toHaveAttribute("autocomplete", "username");
    expect(screen.getByLabelText("Contraseña")).toHaveAttribute("autocomplete", "current-password");
  });

  it.each([
    [401, "CREDENCIALES_INVALIDAS", "Usuario o contraseña incorrectos."],
    [403, "NO_HABILITADO", "Tu usuario no está habilitado en AIMA. Pedile acceso al administrador."],
    [403, "USUARIO_INACTIVO", "Tu usuario está inactivo en AIMA. Pedile al administrador que lo reactive."],
  ])("error %i %s muestra su mensaje y no expone la contraseña", async (status, codigo, mensaje) => {
    sinSesionYLogin(() => error(status, codigo, mensaje));
    const { container, router } = renderApp("/consultas");
    await completarYEnviar();
    expect(await screen.findByText(mensaje)).toBeInTheDocument();
    expect(ubicacion(router)).toBe("/ingreso?volver=%2Fconsultas");
    contrasenaNoQuedaExpuesta(container, router);
    await sinViolacionesAxe(container);
  });

  it("credenciales inválidas: el error se asocia a los campos y el foco va a la contraseña", async () => {
    sinSesionYLogin(() => error(401, "CREDENCIALES_INVALIDAS", "Usuario o contraseña incorrectos."));
    renderApp("/ingreso");
    await completarYEnviar();
    const mensaje = await screen.findByText("Usuario o contraseña incorrectos.");
    const password = screen.getByLabelText("Contraseña");
    expect(password).toHaveAttribute("aria-invalid", "true");
    expect(password.getAttribute("aria-describedby")).toContain(mensaje.id);
    await waitFor(() => expect(password).toHaveFocus());
  });

  it("503 LOGIN_NO_DISPONIBLE muestra el banner EX-04 con el texto exacto", async () => {
    // Aunque el backend mande otro texto, se muestra el de docs/07.
    sinSesionYLogin(() => error(503, "LOGIN_NO_DISPONIBLE", "otro texto"));
    const { container, router } = renderApp("/ingreso");
    await completarYEnviar();
    expect(await screen.findByText(MENSAJE_EX04)).toBeInTheDocument();
    expect(screen.queryByText("otro texto")).not.toBeInTheDocument();
    contrasenaNoQuedaExpuesta(container, router);
  });

  it("mientras envía, el botón queda deshabilitado con estado de carga", async () => {
    let liberar: (r: RespuestaSimulada) => void = () => undefined;
    sinSesionYLogin(() => new Promise<RespuestaSimulada>((r) => (liberar = r)));
    renderApp("/ingreso");
    await completarYEnviar();
    const boton = await screen.findByRole("button", { name: /Ingresando/ });
    expect(boton).toBeDisabled();
    liberar({ status: 200, body: sesion() });
    expect(await screen.findByRole("heading", { level: 1, name: "Bandeja de consultas" })).toBeInTheDocument();
  });

  it("valida campos obligatorios antes de llamar al backend", async () => {
    const { pedidos } = sinSesionYLogin(() => ({ status: 200, body: sesion() }));
    renderApp("/ingreso");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Ingresar" }));
    expect(screen.getByText("Ingresá tu usuario institucional.")).toBeInTheDocument();
    expect(screen.getByText("Ingresá tu contraseña.")).toBeInTheDocument();
    expect(screen.getByLabelText("Usuario institucional")).toHaveAttribute("aria-invalid", "true");
    expect(pedidos.some((p) => p.metodo === "POST")).toBe(false);
  });

  it("mostrar contraseña es una casilla con label que alterna el tipo del campo", async () => {
    sinSesionYLogin(() => ({ status: 200, body: sesion() }));
    renderApp("/ingreso");
    const user = userEvent.setup();
    const password = await screen.findByLabelText("Contraseña");
    expect(password).toHaveAttribute("type", "password");
    await user.click(screen.getByRole("checkbox", { name: "Mostrar contraseña" }));
    expect(password).toHaveAttribute("type", "text");
  });

  it("rechaza un ?volver= externo y lleva a la primera pantalla del menú", async () => {
    sinSesionYLogin(() => ({ status: 200, body: sesion() }));
    const { router } = renderApp("/ingreso?volver=https%3A%2F%2Fmalicioso.example%2Frobar");
    await completarYEnviar();
    expect(await screen.findByRole("heading", { level: 1, name: "Bandeja de consultas" })).toBeInTheDocument();
    expect(ubicacion(router)).toBe("/consultas");
  });

  it("rechaza un ?volver= protocol-relative", async () => {
    sinSesionYLogin(() => ({ status: 200, body: sesion() }));
    const { router } = renderApp("/ingreso?volver=%2F%2Fmalicioso.example");
    await completarYEnviar();
    await screen.findByRole("heading", { level: 1, name: "Bandeja de consultas" });
    expect(ubicacion(router)).toBe("/consultas");
  });

  it("sin violaciones de axe en el estado inicial", async () => {
    sinSesionYLogin(() => ({ status: 200, body: sesion() }));
    const { container } = renderApp("/ingreso");
    await screen.findByLabelText("Usuario institucional");
    await sinViolacionesAxe(container);
  });
});
