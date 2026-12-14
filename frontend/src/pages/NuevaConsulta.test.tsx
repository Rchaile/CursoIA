import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { respuestaSugerenciaMock } from "../api/mocks/consultas";
import { hoyArgentina } from "../consultas/formato";
import { MSJ } from "../consultas/mensajes";
import { validarConsulta } from "../consultas/validacion";
import { backend, consultaDetalle, ID_CONSULTA, respuestaOk, SESION_SUPERVISOR, sinViolacionesAxe } from "../test/consultas";
import { error, renderApp, ubicacion } from "../test/utilidades";

async function completar(opciones: { fecha?: string; texto?: string; asunto?: string } = {}) {
  const user = userEvent.setup();
  await screen.findByLabelText("Canal");
  fireEvent.change(screen.getByLabelText("Asunto"), { target: { value: opciones.asunto ?? "  Error al cargar orden de práctica " } });
  await user.selectOptions(screen.getByLabelText("Canal"), "1");
  await user.type(screen.getByLabelText("Solicitante"), "  Filial Sintética Norte ");
  await user.selectOptions(screen.getByLabelText("Área del solicitante"), "11");
  await user.selectOptions(screen.getByLabelText("Módulo"), "1");
  fireEvent.change(screen.getByLabelText("Fecha del problema"), { target: { value: opciones.fecha ?? "2025-08-10" } });
  fireEvent.change(screen.getByLabelText("Texto de la consulta"), {
    target: { value: opciones.texto ?? " Rechazo B-412 para el afiliado 30123456. " },
  });
  return user;
}

const posts = (pedidos: { metodo: string; url: string; init: RequestInit }[], sufijo: string) =>
  pedidos.filter((p) => p.metodo === "POST" && p.url.endsWith(sufijo));

describe("Pantalla 2 · Nueva consulta", () => {
  it("Asunto: ayuda visible, contador en code points y validación de 3 a 120", async () => {
    const { pedidos } = backend();
    renderApp("/consultas/nueva");
    await screen.findByLabelText("Asunto");
    expect(screen.getByLabelText("Asunto")).toBeRequired();
    expect(screen.getByLabelText("Asunto")).toHaveAccessibleDescription(/Describí el problema en pocas palabras, sin datos del afiliado/);
    expect(screen.getByText(/0 \/ 120 caracteres/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Asunto"), { target: { value: "😀😀😀" } });
    expect(screen.getByText(/3 \/ 120 caracteres/)).toBeInTheDocument();
    let user = await completar({ asunto: "ab" });
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    expect(screen.getByLabelText("Asunto")).toHaveFocus();
    expect(screen.getByText("El asunto debe tener al menos 3 caracteres.")).toBeInTheDocument();
    user = await completar({ asunto: "a".repeat(121) });
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    expect(screen.getByText("El asunto puede tener hasta 120 caracteres (tiene 121).")).toBeInTheDocument();
    expect(posts(pedidos, "/consultas")).toHaveLength(0);
  });

  it("422 ASUNTO_CON_DATOS_PERSONALES se muestra junto al campo, con foco", async () => {
    const msg = "El asunto no debe incluir datos personales del afiliado (nombre, DNI, teléfono…). Describí el problema.";
    backend({ registrar: () => ({ status: 422, body: { error: { codigo: "ASUNTO_CON_DATOS_PERSONALES", mensaje: msg, campo: "asunto" } } }) });
    renderApp("/consultas/nueva");
    const user = await completar({ asunto: "Problema de Juan" });
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    expect(await screen.findByText(msg)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText("Asunto")).toHaveFocus());
    expect(screen.getByLabelText("Asunto")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("Asunto")).toHaveAccessibleDescription(new RegExp(msg.slice(0, 40)));
  });

  it("axe: el formulario con el campo Asunto no tiene violaciones", async () => {
    backend();
    const { container } = renderApp("/consultas/nueva");
    await screen.findByLabelText("Asunto");
    await sinViolacionesAxe(container);
  });

  it("valida obligatorios antes de enviar y lleva el foco al primer error", async () => {
    const { pedidos } = backend();
    renderApp("/consultas/nueva");
    await screen.findByLabelText("Canal");
    await userEvent.setup().click(screen.getByRole("button", { name: "Registrar" }));
    expect(screen.getByLabelText("Asunto")).toHaveFocus();
    expect(screen.getByLabelText("Asunto")).toHaveAccessibleDescription(/Ingresá el asunto/);
    expect(screen.getByText("Elegí el canal por el que llegó la consulta.")).toBeInTheDocument();
    expect(screen.getByLabelText("Solicitante")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText("Ingresá la fecha en que ocurrió el problema.")).toBeInTheDocument();
    expect(screen.getByText("Escribí el texto de la consulta.")).toBeInTheDocument();
    expect(posts(pedidos, "/consultas")).toHaveLength(0);
  });

  it("fecha del problema: máximo hoy (atributo max y validación previa)", async () => {
    const { pedidos } = backend();
    renderApp("/consultas/nueva");
    await screen.findByLabelText("Canal");
    expect(screen.getByLabelText("Fecha del problema")).toHaveAttribute("max", hoyArgentina());
    const user = await completar({ fecha: "2999-01-01" });
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    expect(screen.getByLabelText("Fecha del problema")).toHaveFocus();
    expect(screen.getByLabelText("Fecha del problema")).toHaveAccessibleDescription(/no puede ser posterior a hoy/);
    expect(posts(pedidos, "/consultas")).toHaveLength(0);
  });

  it("contador de caracteres y tope de 10.000 en el texto", async () => {
    backend();
    renderApp("/consultas/nueva");
    await screen.findByLabelText("Canal");
    fireEvent.change(screen.getByLabelText("Texto de la consulta"), { target: { value: "Hola" } });
    expect(screen.getByText(/^4 \/ 10\.000 caracteres/)).toBeInTheDocument();
    expect(screen.getByText("0 / 200 caracteres")).toBeInTheDocument();
    const user = await completar({ texto: "a".repeat(10_001) });
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    expect(screen.getByText("El texto puede tener hasta 10.000 caracteres (tiene 10.001).")).toBeInTheDocument();
  });

  it("validarConsulta: tope del solicitante y fecha inválida", () => {
    const base = { asunto: "Cobertura de prótesis", canal_id: "1", solicitante: "x", area_id: "1", modulo_id: "1", fecha_problema: "2025-08-10", texto: "t" };
    expect(validarConsulta(base, "2026-12-04")).toEqual({});
    expect(validarConsulta({ ...base, solicitante: "s".repeat(201) }, "2026-12-04").solicitante).toMatch(/hasta 200/);
    expect(validarConsulta({ ...base, fecha_problema: "2025-02-30" }, "2026-12-04").fecha_problema).toBe("Ingresá una fecha válida.");
    expect(validarConsulta({ ...base, fecha_problema: "2026-12-04" }, "2026-12-04")).toEqual({});
  });

  it("Registrar: POST con ids numéricos y textos recortados, va al detalle y confirma", async () => {
    let cuerpo: unknown = null;
    const { pedidos } = backend({
      registrar: (c) => {
        cuerpo = c;
        return { status: 201, body: consultaDetalle() };
      },
    });
    const { router } = renderApp("/consultas/nueva");
    const user = await completar();
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    expect(await screen.findByText("Consulta #1024 registrada.")).toBeInTheDocument();
    expect(cuerpo).toEqual({
      asunto: "Error al cargar orden de práctica",
      fecha_problema: "2025-08-10",
      canal_id: 1,
      area_id: 11,
      modulo_id: 1,
      solicitante: "Filial Sintética Norte",
      texto: "Rechazo B-412 para el afiliado 30123456.",
    });
    const post = posts(pedidos, "/consultas")[0];
    expect(new Headers(post?.init.headers).get("X-Requested-With")).toBe("XMLHttpRequest");
    expect(ubicacion(router)).toBe(`/consultas/${ID_CONSULTA}`);
    expect(posts(pedidos, "/sugerencias")).toHaveLength(0);
    expect(screen.getByText(MSJ.sinPedir)).toBeInTheDocument();
  });

  it("Registrar y pedir sugerencia: registra y pide la sugerencia una sola vez", async () => {
    let estado: "ABIERTA" | "EN_ANALISIS" = "ABIERTA";
    const { pedidos } = backend({
      consulta: () => ({ status: 200, body: consultaDetalle({ estado }) }),
      sugerencia: () => {
        estado = "EN_ANALISIS";
        return respuestaOk(respuestaSugerenciaMock("OK"));
      },
    });
    renderApp("/consultas/nueva");
    const user = await completar();
    await user.click(screen.getByRole("button", { name: "Registrar y pedir sugerencia" }));
    expect(await screen.findByText(/para subsanar el rechazo B-412/)).toBeInTheDocument();
    expect(posts(pedidos, "/consultas")).toHaveLength(1);
    expect(posts(pedidos, "/sugerencias")).toHaveLength(1);
    expect(posts(pedidos, "/sugerencias")[0]?.init.body).toBe("{}");
  });

  it("deshabilita los botones mientras registra (sin doble envío)", async () => {
    let liberar: () => void = () => undefined;
    const { pedidos } = backend({
      registrar: () => new Promise((r) => (liberar = () => r({ status: 201, body: consultaDetalle() }))),
    });
    renderApp("/consultas/nueva");
    const user = await completar();
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    expect(screen.getByRole("button", { name: "Registrando…" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Registrar y pedir sugerencia" })).toBeDisabled();
    liberar();
    await screen.findByText("Consulta #1024 registrada.");
    expect(posts(pedidos, "/consultas")).toHaveLength(1);
  });

  it.each([
    ["FECHA_PROBLEMA_FUTURA", "fecha_problema", "La fecha del problema no puede ser posterior a hoy.", "Fecha del problema"],
    ["CANAL_INVALIDO", "canal_id", "El canal indicado no existe o no está activo.", "Canal"],
    ["AREA_INVALIDA", "area_id", "El área indicada no existe o no está activa.", "Área del solicitante"],
    ["MODULO_INVALIDO", "modulo_id", "El módulo indicado no existe o no está activo.", "Módulo"],
  ])("error %s del backend se muestra junto al campo", async (codigo, campo, mensaje, etiqueta) => {
    backend({ registrar: () => ({ status: 422, body: { error: { codigo, mensaje, campo } } }) });
    renderApp("/consultas/nueva");
    const user = await completar();
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    const control = await screen.findByLabelText(etiqueta);
    await waitFor(() => expect(control).toHaveAccessibleDescription(new RegExp(mensaje.replace(/[.]/g, "\\."))));
    expect(control).toHaveAttribute("aria-invalid", "true");
    expect(control).toHaveFocus();
    expect(screen.getByRole("button", { name: "Registrar" })).toBeEnabled();
  });

  it("error general (500) en un aviso, sin perder lo escrito", async () => {
    backend({ registrar: () => error(500, "ERROR_INTERNO", "Ocurrió un error inesperado. Intentá de nuevo en unos minutos.") });
    renderApp("/consultas/nueva");
    const user = await completar();
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    expect(await screen.findByText("Ocurrió un error inesperado. Intentá de nuevo en unos minutos.")).toBeInTheDocument();
    expect(screen.getByLabelText("Solicitante")).toHaveValue("  Filial Sintética Norte ");
  });

  it("si no cargan los catálogos: error con Reintentar", async () => {
    let fallar = true;
    backend({
      catalogo: (tipo) =>
        fallar ? error(503, "SERVICIO_NO_DISPONIBLE", "El servicio no está disponible en este momento.") : { status: 200, body: tipo === "canal" ? [{ id: 1, codigo: "TELEFONO", nombre: "Teléfono" }] : [{ id: 1, codigo: "X", nombre: "X" }] },
    });
    renderApp("/consultas/nueva");
    expect(await screen.findByText("No pudimos cargar las listas del formulario")).toBeInTheDocument();
    fallar = false;
    await userEvent.setup().click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByLabelText("Canal")).toBeInTheDocument();
    // Con un único módulo activo, viene preseleccionado.
    expect(screen.getByLabelText("Módulo")).toHaveValue("1");
  });

  it("el supervisor también registra: ve el formulario", async () => {
    backend({ sesion: SESION_SUPERVISOR });
    renderApp("/consultas/nueva");
    expect(await screen.findByLabelText("Canal")).toBeInTheDocument();
  });

  it("perfil sin 'nueva_consulta' (referente): no ve el formulario", async () => {
    backend({ sesion: { ...SESION_SUPERVISOR, perfil: { codigo: "REFERENTE", nombre: "Referente" }, menu: ["aprobaciones", "documentos"] } });
    renderApp("/consultas/nueva");
    expect(await screen.findByText("Solo los operadores y los supervisores pueden registrar consultas.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Canal")).not.toBeInTheDocument();
  });

  it("sin violaciones de axe con errores visibles", async () => {
    backend();
    const { container } = renderApp("/consultas/nueva");
    await screen.findByLabelText("Canal");
    await userEvent.setup().click(screen.getByRole("button", { name: "Registrar" }));
    await sinViolacionesAxe(container);
  });
});
