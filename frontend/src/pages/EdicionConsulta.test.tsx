/**
 * Ajustes 2026-12-05 en la pantalla 3: editar la consulta (`PATCH /consultas/{id}`) y volver a pedir la
 * sugerencia en EN_ANALISIS cuando la anterior no sirvió (EX-01, EX-10, descartada o sin sugerencia).
 */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { respuestaSugerenciaMock } from "../api/mocks/consultas";
import type { ConsultaDetalle, SesionYo, SugerenciaDetalle } from "../api/tipos";
import { MSJ } from "../consultas/mensajes";
import { backend, consultaDetalle, ID_CONSULTA, ok, respuestaOk, SESION_SUPERVISOR, sinViolacionesAxe } from "../test/consultas";
import { error, renderApp, type RespuestaSimulada } from "../test/utilidades";

const RUTA = `/consultas/${ID_CONSULTA}`;
const SID = "5d7e7d5e-0000-4000-8000-000000000001";

function sugerencia(parcial: Partial<SugerenciaDetalle> = {}): SugerenciaDetalle {
  return {
    id: SID,
    creado_en: "2026-12-03T13:10:00+00:00",
    texto: "Adjuntá el Formulario F-60 a la autorización [F1].",
    sin_informacion: false,
    confianza: 0.81,
    requiere_confirmacion: false,
    anonimizacion_ok: true,
    avisos: [],
    estado: "GENERADA",
    version_modelo: "qwen2.5:3b-instruct",
    fuentes: [],
    ...parcial,
  };
}

function error422(codigo: string, mensaje: string, campo: string): RespuestaSimulada {
  return { status: 422, body: { error: { codigo, mensaje, campo } } };
}

interface Opciones {
  sesion?: SesionYo;
  editar?: (cuerpo: Record<string, unknown>) => RespuestaSimulada;
  sugerencia?: (cuerpo: Record<string, unknown>) => RespuestaSimulada;
}

function montar(inicial: Partial<ConsultaDetalle>, o: Opciones = {}) {
  let actual = consultaDetalle(inicial);
  const ediciones: Record<string, unknown>[] = [];
  const pedidosSug: Record<string, unknown>[] = [];
  const lecturas = { n: 0 };
  const sim = backend({
    sesion: o.sesion,
    consulta: () => {
      lecturas.n += 1;
      return ok(actual);
    },
    editar: (cuerpo) => {
      const c = (cuerpo ?? {}) as Record<string, unknown>;
      ediciones.push(c);
      const r = o.editar ? o.editar(c) : ok({ ...actual, ...c, version: actual.version + 1 });
      if (r.status === 200) actual = r.body as ConsultaDetalle;
      return r;
    },
    sugerencia: o.sugerencia
      ? (cuerpo) => {
          const c = (cuerpo ?? {}) as Record<string, unknown>;
          pedidosSug.push(c);
          return o.sugerencia!(c);
        }
      : undefined,
  });
  const utils = renderApp(RUTA);
  return { ...sim, ...utils, user: userEvent.setup(), ediciones, pedidosSug, lecturas, setActual: (c: ConsultaDetalle) => (actual = c) };
}

const dialogo = () => screen.getByRole("dialog");
const botonEditar = () => screen.findByRole("button", { name: "Editar la consulta" });

describe("Editar la consulta · visibilidad", () => {
  it("el Operador ve «Editar» en ABIERTA, PENDIENTE_SUGERENCIA y EN_ANALISIS", async () => {
    for (const estado of ["ABIERTA", "PENDIENTE_SUGERENCIA", "EN_ANALISIS"] as const) {
      const { unmount } = montar({ estado });
      expect(await botonEditar()).toBeInTheDocument();
      unmount();
    }
  });

  it("no aparece en CERRADA, RESPONDIDA, DERIVADA ni REVISION_ANONIMIZACION", async () => {
    for (const estado of ["CERRADA", "RESPONDIDA", "DERIVADA", "REVISION_ANONIMIZACION"] as const) {
      const { unmount } = montar({ estado });
      expect(await screen.findByRole("heading", { level: 1, name: "Consulta #1024" })).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /Editar/ })).toBeNull();
      unmount();
    }
  });

  it("el Supervisor no lo ve (ni en EN_ANALISIS)", async () => {
    montar({ estado: "EN_ANALISIS" }, { sesion: SESION_SUPERVISOR });
    expect(await screen.findByRole("heading", { level: 1, name: "Consulta #1024" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Editar/ })).toBeNull();
  });
});

describe("Editar la consulta · guardar", () => {
  it("abre el diálogo con los datos actuales, manda solo lo cambiado con version_esperada y avisa el éxito", async () => {
    const { user, ediciones, container } = montar({ estado: "EN_ANALISIS", version: 4, asunto: "Rechazo B-412" });
    await user.click(await botonEditar());
    const d = dialogo();
    expect(within(d).getByRole("heading", { name: "Editar consulta #1024" })).toBeInTheDocument();
    const asunto = within(d).getByRole("textbox", { name: "Asunto" });
    expect(asunto).toHaveValue("Rechazo B-412");
    expect(asunto).toHaveFocus();
    expect(within(d).getByRole("textbox", { name: "Texto de la consulta" })).toHaveValue("Rechazo B-412 para el afiliado 30123456.");
    await sinViolacionesAxe(container);

    const solicitante = within(d).getByRole("textbox", { name: "Solicitante" });
    await user.clear(solicitante);
    await user.type(solicitante, "Filial Sintética Sur");
    expect(within(d).queryByText(MSJ.edicion.avisoDescarte)).toBeNull();
    await user.click(within(d).getByRole("button", { name: "Guardar cambios" }));

    expect(await screen.findByText(MSJ.edicion.exito)).toBeInTheDocument();
    expect(ediciones).toEqual([{ solicitante: "Filial Sintética Sur", version_esperada: 4 }]);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByText("Filial Sintética Sur")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("heading", { level: 2, name: "Datos de la consulta" })).toHaveFocus());
  });

  it("sin cambios no llama al backend y lo dice", async () => {
    const { user, ediciones } = montar({ estado: "ABIERTA", asunto: "Rechazo B-412" });
    await user.click(await botonEditar());
    await user.click(within(dialogo()).getByRole("button", { name: "Guardar cambios" }));
    expect(within(dialogo()).getByRole("alert")).toHaveTextContent(MSJ.edicion.sinCambios);
    expect(ediciones).toHaveLength(0);
  });

  it("validación previa: fecha futura y campos vacíos no llegan al backend", async () => {
    const { user, ediciones } = montar({ estado: "ABIERTA", asunto: "Rechazo B-412" });
    await user.click(await botonEditar());
    const d = dialogo();
    const fecha = within(d).getByLabelText("Fecha del problema");
    await user.clear(fecha);
    await user.type(fecha, "2999-01-01");
    await user.clear(within(d).getByRole("textbox", { name: "Texto de la consulta" }));
    await user.click(within(d).getByRole("button", { name: /Guardar/ }));
    expect(fecha).toHaveAttribute("aria-invalid", "true");
    expect(within(d).getByText("La fecha del problema no puede ser posterior a hoy.")).toBeInTheDocument();
    expect(within(d).getByText("Escribí el texto de la consulta.")).toBeInTheDocument();
    expect(fecha).toHaveFocus();
    expect(ediciones).toHaveLength(0);
  });

  it("Cancelar cierra sin guardar y devuelve el foco a «Editar»", async () => {
    const { user, ediciones } = montar({ estado: "ABIERTA", asunto: "Rechazo B-412" });
    const boton = await botonEditar();
    await user.click(boton);
    await user.click(within(dialogo()).getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(boton).toHaveFocus();
    expect(ediciones).toHaveLength(0);
  });
});

describe("Editar la consulta · aviso de descarte de la sugerencia", () => {
  it("cambiar el texto con una sugerencia vigente avisa antes de guardar y el botón lo dice", async () => {
    const { user, ediciones, container } = montar(
      { estado: "EN_ANALISIS", version: 3, asunto: "Rechazo B-412", sugerencias: [sugerencia()] },
      {
        editar: (c) =>
          ok(
            consultaDetalle({
              estado: "EN_ANALISIS",
              version: 4,
              asunto: "Rechazo B-412",
              texto_original: String(c.texto),
              texto_anonimizado: String(c.texto),
              sugerencias: [sugerencia({ estado: "DESCARTADA" })],
            }),
          ),
      },
    );
    await user.click(await botonEditar());
    const d = dialogo();
    expect(within(d).getByText(MSJ.edicion.notaDescarte)).toBeInTheDocument();
    const texto = within(d).getByRole("textbox", { name: "Texto de la consulta" });
    await user.clear(texto);
    await user.type(texto, "El rechazo B-412 aparece también en otra filial.");
    expect(within(d).getByText(MSJ.edicion.avisoDescarte)).toBeInTheDocument();
    expect(within(d).queryByRole("button", { name: "Guardar cambios" })).toBeNull();
    await sinViolacionesAxe(container);
    await user.click(within(d).getByRole("button", { name: "Guardar y descartar la sugerencia" }));

    expect(await screen.findByText(MSJ.edicion.exitoDescarte)).toBeInTheDocument();
    expect(ediciones).toEqual([{ texto: "El rechazo B-412 aparece también en otra filial.", version_esperada: 3 }]);
    // La sugerencia quedó descartada: se puede volver a pedir.
    expect(screen.getByText("Sugerencia descartada")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Pedir sugerencia de nuevo" })).toBeInTheDocument();
  });

  it("cambiar solo el canal no avisa descarte", async () => {
    const { user } = montar({ estado: "EN_ANALISIS", asunto: "Rechazo B-412", sugerencias: [sugerencia()] });
    await user.click(await botonEditar());
    const d = dialogo();
    await user.selectOptions(within(d).getByRole("combobox", { name: "Canal" }), "2");
    expect(within(d).queryByText(MSJ.edicion.avisoDescarte)).toBeNull();
    expect(within(d).getByRole("button", { name: "Guardar cambios" })).toBeInTheDocument();
  });

  it("si el texto nuevo queda en revisión de anonimización, se muestra la revisión de entrada", async () => {
    const { user } = montar(
      { estado: "ABIERTA", asunto: "Rechazo B-412" },
      {
        editar: () =>
          ok(
            consultaDetalle({
              estado: "REVISION_ANONIMIZACION",
              version: 2,
              asunto: "Rechazo B-412",
              anonimizacion: { completa: false, entidades: [], cantidades: {}, motivos: ["NOMBRE_DUDOSO"] },
            }),
          ),
      },
    );
    await user.click(await botonEditar());
    const texto = within(dialogo()).getByRole("textbox", { name: "Texto de la consulta" });
    await user.type(texto, " Lo pidió la tía.");
    await user.click(within(dialogo()).getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByText(MSJ.edicion.exitoRevision)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Revisar texto anonimizado" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Editar/ })).toBeNull();
    await waitFor(() => expect(screen.getByRole("heading", { level: 2, name: "Sugerencia del asistente" })).toHaveFocus());
  });
});

describe("Editar la consulta · errores", () => {
  it("409 CONFLICTO_CONCURRENTE: el diálogo queda abierto y ofrece «Actualizar y recargar»", async () => {
    const { user, lecturas, ediciones } = montar(
      { estado: "EN_ANALISIS", asunto: "Rechazo B-412" },
      { editar: () => error(409, "CONFLICTO_CONCURRENTE", "Otro usuario modificó la consulta.") },
    );
    await user.click(await botonEditar());
    const d = dialogo();
    await user.type(within(d).getByRole("textbox", { name: "Solicitante" }), " (2)");
    await user.click(within(d).getByRole("button", { name: "Guardar cambios" }));
    const alerta = await within(d).findByRole("alert");
    expect(alerta).toHaveTextContent(MSJ.edicion.conflicto);
    await waitFor(() => expect(alerta).toHaveFocus());
    expect(within(d).queryByRole("button", { name: /Guardar/ })).toBeNull();
    expect(ediciones).toHaveLength(1);
    const antes = lecturas.n;
    await user.click(within(d).getByRole("button", { name: "Actualizar y recargar" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(lecturas.n).toBe(antes + 1));
    expect(await screen.findByText(MSJ.recargado)).toBeInTheDocument();
  });

  it("409 TRANSICION_INVALIDA: avisa que ya no se puede editar", async () => {
    const { user } = montar(
      { estado: "EN_ANALISIS", asunto: "Rechazo B-412" },
      { editar: () => error(409, "TRANSICION_INVALIDA", "No se puede.") },
    );
    await user.click(await botonEditar());
    const d = dialogo();
    await user.type(within(d).getByRole("textbox", { name: "Solicitante" }), " (2)");
    await user.click(within(d).getByRole("button", { name: "Guardar cambios" }));
    expect(await within(d).findByRole("alert")).toHaveTextContent(MSJ.edicion.noEditable);
    expect(within(d).getByRole("button", { name: "Actualizar y recargar" })).toBeInTheDocument();
  });

  it.each([
    ["FECHA_PROBLEMA_FUTURA", "fecha_problema", "Fecha del problema", "La fecha del problema no puede ser posterior a hoy."],
    ["ASUNTO_CON_DATOS_PERSONALES", "asunto", "Asunto", "El asunto no debe incluir datos personales del afiliado."],
    ["MODULO_INVALIDO", "modulo_id", "Módulo", "El módulo indicado no existe o no está activo."],
  ])("422 %s se muestra junto al campo %s", async (codigo, campo, etiqueta, mensaje) => {
    const { user } = montar({ estado: "ABIERTA", asunto: "Rechazo B-412" }, { editar: () => error422(codigo, mensaje, campo) });
    await user.click(await botonEditar());
    const d = dialogo();
    await user.type(within(d).getByRole("textbox", { name: "Solicitante" }), " (2)");
    await user.click(within(d).getByRole("button", { name: "Guardar cambios" }));
    const control = within(d).getByLabelText(etiqueta);
    await waitFor(() => expect(control).toHaveAttribute("aria-invalid", "true"));
    expect(within(d).getByText(mensaje)).toBeInTheDocument();
    expect(control).toHaveAccessibleDescription(expect.stringContaining(mensaje));
    await waitFor(() => expect(control).toHaveFocus());
  });

  it("422 sin campo va al aviso general del diálogo", async () => {
    const { user } = montar({ estado: "ABIERTA", asunto: "Rechazo B-412" }, { editar: () => error(422, "DATOS_INVALIDOS", "Datos inválidos.") });
    await user.click(await botonEditar());
    const d = dialogo();
    await user.type(within(d).getByRole("textbox", { name: "Solicitante" }), " (2)");
    await user.click(within(d).getByRole("button", { name: "Guardar cambios" }));
    expect(await within(d).findByRole("alert")).toHaveTextContent("Datos inválidos.");
  });
});

describe("Volver a pedir la sugerencia en EN_ANALISIS", () => {
  it("tras EX-01 aparece «Pedir sugerencia de nuevo» y pide con reintento", async () => {
    const { user, pedidosSug, container } = montar(
      { estado: "EN_ANALISIS", sugerencias: [sugerencia({ sin_informacion: true, texto: "No encontré documentación.", confianza: 0 })] },
      { sugerencia: () => respuestaOk(respuestaSugerenciaMock("OK", "EN_ANALISIS")) },
    );
    expect(await screen.findByText("Sin documentación que respalde una respuesta")).toBeInTheDocument();
    await sinViolacionesAxe(container);
    await user.click(screen.getByRole("button", { name: "Pedir sugerencia de nuevo" }));
    expect(await screen.findByRole("heading", { name: "Respuesta sugerida" })).toBeInTheDocument();
    expect(pedidosSug).toEqual([{ reintento: true }]);
  });

  it("tras un descarte y sin sugerencia (EX-10 no guarda fila) también se ofrece", async () => {
    const { unmount } = montar({ estado: "EN_ANALISIS", sugerencias: [sugerencia({ estado: "DESCARTADA" })] });
    expect(await screen.findByText("Sugerencia descartada")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Pedir sugerencia de nuevo" })).toBeInTheDocument();
    unmount();
    montar({ estado: "EN_ANALISIS", sugerencias: [] });
    expect(await screen.findByText(MSJ.sinSugerencia)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Pedir sugerencia de nuevo" })).toBeInTheDocument();
  });

  it("con una sugerencia ACEPTADA (o GENERADA utilizable) no hay botón para pedir otra", async () => {
    const { unmount } = montar({ estado: "EN_ANALISIS", sugerencias: [sugerencia({ estado: "ACEPTADA" })] });
    expect(await screen.findByRole("heading", { name: "Respuesta sugerida" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Pedir (otra )?sugerencia/ })).toBeNull();
    unmount();
    montar({ estado: "EN_ANALISIS", sugerencias: [sugerencia()] });
    expect(await screen.findByRole("button", { name: "Usar" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Pedir (otra )?sugerencia/ })).toBeNull();
  });

  it("el Supervisor no ve el botón aunque la anterior no haya servido", async () => {
    montar(
      { estado: "EN_ANALISIS", sugerencias: [sugerencia({ sin_informacion: true, texto: "No encontré documentación." })] },
      { sesion: SESION_SUPERVISOR },
    );
    expect(await screen.findByText("Sin documentación que respalde una respuesta")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Pedir sugerencia/ })).toBeNull();
  });

  it("con la entrada revisada a mano (`revisada_manualmente`) no se ofrece desde el inicio", async () => {
    montar({
      estado: "EN_ANALISIS",
      sugerencias: [],
      anonimizacion: { completa: true, entidades: [], cantidades: {}, motivos: [], revisada_manualmente: true },
    });
    expect(await screen.findByText(MSJ.sinSugerencia)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Pedir sugerencia/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Resolver a mano" })).toBeInTheDocument();
  });

  it("409 ESTADO_NO_ADMITE_SUGERENCIA (respaldo): avisa, recarga y el detalle recargado decide", async () => {
    const { user, lecturas, setActual } = montar(
      { estado: "EN_ANALISIS", version: 5, sugerencias: [] },
      { sugerencia: () => error(409, "ESTADO_NO_ADMITE_SUGERENCIA", "No admite.") },
    );
    const antes = await screen.findByRole("button", { name: "Pedir sugerencia de nuevo" });
    const lecturasAntes = lecturas.n;
    // Otro operador revisó la entrada a mano mientras tanto: el GET recargado trae la marca.
    setActual(
      consultaDetalle({
        estado: "EN_ANALISIS",
        version: 6,
        anonimizacion: { completa: true, entidades: [], cantidades: {}, motivos: [], revisada_manualmente: true },
      }),
    );
    await user.click(antes);
    expect(await screen.findByText(`${MSJ.noAdmiteRepedir} ${MSJ.recargado}`)).toBeInTheDocument();
    await waitFor(() => expect(lecturas.n).toBe(lecturasAntes + 1));
    await waitFor(() => expect(screen.queryByRole("button", { name: /Pedir sugerencia/ })).toBeNull());
  });
});
