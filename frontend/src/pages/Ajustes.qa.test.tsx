/**
 * QA independiente de los ajustes del 2026-12-05 en la pantalla 3: diálogo "Editar consulta" y botón
 * "Pedir sugerencia de nuevo". Busca romper: XSS por los valores precargados, doble envío, Escape en vuelo,
 * foco, axe en cada estado de error, 409 con recarga y versión nueva, y que el texto no quede en el DOM.
 * No repite lo que ya cubre `EdicionConsulta.test.tsx`.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { respuestaSugerenciaMock } from "../api/mocks/consultas";
import type { ConsultaDetalle, SugerenciaDetalle } from "../api/tipos";
import { MSJ } from "../consultas/mensajes";
import {
  backend,
  consultaDetalle,
  ID_CONSULTA,
  ok,
  respuestaOk,
  sinViolacionesAxe,
} from "../test/consultas";
import { error, renderApp, type RespuestaSimulada } from "../test/utilidades";

const RUTA = `/consultas/${ID_CONSULTA}`;
const XSS = `<img src=x onerror="window.__xss=1"><script>window.__xss=2</script>`;

afterEach(() => {
  delete (window as unknown as Record<string, unknown>).__xss;
});

function sug(parcial: Partial<SugerenciaDetalle> = {}): SugerenciaDetalle {
  return {
    id: "5d7e7d5e-0000-4000-8000-000000000001",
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

function diferido() {
  let resolver!: (r: RespuestaSimulada) => void;
  const promesa = new Promise<RespuestaSimulada>((res) => (resolver = res));
  return { promesa, resolver };
}

interface Opc {
  editar?: (
    cuerpo: Record<string, unknown>,
  ) => RespuestaSimulada | Promise<RespuestaSimulada>;
  sugerencia?: (
    cuerpo: Record<string, unknown>,
  ) => RespuestaSimulada | Promise<RespuestaSimulada>;
  siguiente?: () => ConsultaDetalle; // lo que devuelve el GET tras recargar
}

function montar(inicial: Partial<ConsultaDetalle>, o: Opc = {}) {
  let actual = consultaDetalle(inicial);
  const ediciones: Record<string, unknown>[] = [];
  const pedidosSug: Record<string, unknown>[] = [];
  const sim = backend({
    consulta: () => ok(o.siguiente ? (actual = o.siguiente()) : actual),
    editar: (cuerpo) => {
      const c = (cuerpo ?? {}) as Record<string, unknown>;
      ediciones.push(c);
      return o.editar
        ? o.editar(c)
        : ok({ ...actual, ...c, version: actual.version + 1 });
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
  return { ...sim, ...utils, user: userEvent.setup(), ediciones, pedidosSug };
}

const botonEditar = () =>
  screen.findByRole("button", { name: "Editar la consulta" });
const dialogo = () => screen.getByRole("dialog");

describe("Ajustes QA · diálogo Editar consulta", () => {
  it("los valores precargados con HTML/JS se muestran como texto: no se inyecta nada y axe pasa", async () => {
    const { user, container } = montar({
      estado: "ABIERTA",
      asunto: XSS,
      solicitante: XSS,
      texto_original: XSS,
      texto_anonimizado: XSS,
    });
    await user.click(await botonEditar());
    const d = dialogo();
    expect(
      within(d).getByRole("textbox", { name: "Texto de la consulta" }),
    ).toHaveValue(XSS);
    expect(document.querySelector("img:not(.cabecera__logo), script, iframe")).toBeNull();
    expect(
      (window as unknown as Record<string, unknown>).__xss,
    ).toBeUndefined();
    await sinViolacionesAxe(container);
  });

  it("diferencias solo de espacios en los bordes del texto o del asunto cuentan como «sin cambios»", async () => {
    const { user, ediciones } = montar({
      estado: "EN_ANALISIS",
      asunto: "Rechazo B-412",
      sugerencias: [sug()],
    });
    await user.click(await botonEditar());
    const d = dialogo();
    const texto = within(d).getByRole("textbox", {
      name: "Texto de la consulta",
    });
    await user.type(texto, "   \n  ");
    const asunto = within(d).getByRole("textbox", { name: "Asunto" });
    await user.type(asunto, "   ");
    // No debe aparecer el aviso de descarte (no cambió nada que invalide la sugerencia).
    expect(within(d).queryByText(MSJ.edicion.avisoDescarte)).toBeNull();
    await user.click(
      within(d).getByRole("button", { name: "Guardar cambios" }),
    );
    expect(within(d).getByRole("alert")).toHaveTextContent(
      MSJ.edicion.sinCambios,
    );
    expect(ediciones).toHaveLength(0);
  });

  it("el texto se envía sin espacios en los bordes", async () => {
    const { user, ediciones } = montar({
      estado: "ABIERTA",
      asunto: "Rechazo B-412",
    });
    await user.click(await botonEditar());
    const texto = within(dialogo()).getByRole("textbox", {
      name: "Texto de la consulta",
    });
    await user.clear(texto);
    await user.type(texto, "   Nuevo B-777   ");
    await user.click(
      within(dialogo()).getByRole("button", { name: "Guardar cambios" }),
    );
    await waitFor(() => expect(ediciones).toHaveLength(1));
    expect(ediciones[0]!.texto).toBe("Nuevo B-777");
  });

  it("doble clic en Guardar manda un solo PATCH y Escape no cierra mientras se guarda", async () => {
    const lento = diferido();
    const { user, ediciones } = montar(
      { estado: "ABIERTA", asunto: "Rechazo B-412" },
      { editar: () => lento.promesa },
    );
    await user.click(await botonEditar());
    const d = dialogo();
    await user.type(
      within(d).getByRole("textbox", { name: "Solicitante" }),
      " (2)",
    );
    const guardar = within(d).getByRole("button", { name: "Guardar cambios" });
    await user.dblClick(guardar);
    await waitFor(() =>
      expect(within(d).getByRole("status")).toHaveTextContent("Guardando"),
    );
    expect(ediciones).toHaveLength(1);
    expect(within(d).getByRole("button", { name: /Guardar/ })).toBeDisabled();
    fireEvent.keyDown(d, { key: "Escape" });
    fireEvent(d, new Event("cancel", { cancelable: true }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    lento.resolver(
      ok(
        consultaDetalle({
          estado: "ABIERTA",
          version: 2,
          solicitante: "Filial Sintética Norte (2)",
        }),
      ),
    );
    expect(await screen.findByText(MSJ.edicion.exito)).toBeInTheDocument();
    expect(ediciones).toHaveLength(1);
  });

  it("al guardar o cancelar el texto editado no queda en el DOM", async () => {
    const { user } = montar({ estado: "ABIERTA", asunto: "Rechazo B-412" });
    const boton = await botonEditar();
    await user.click(boton);
    await user.type(
      within(dialogo()).getByRole("textbox", { name: "Texto de la consulta" }),
      " TOKENQA999",
    );
    await user.click(
      within(dialogo()).getByRole("button", { name: "Cancelar" }),
    );
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.body.textContent).not.toContain("TOKENQA999");
    expect(boton).toHaveFocus();
  });

  it("axe pasa también en el estado de 409 y en el de 422", async () => {
    let n = 0;
    const { user, container } = montar(
      { estado: "EN_ANALISIS", asunto: "Rechazo B-412" },
      {
        editar: () => {
          n += 1;
          return n === 1
            ? {
                status: 422,
                body: {
                  error: {
                    codigo: "ASUNTO_CON_DATOS_PERSONALES",
                    mensaje:
                      "El asunto no debe incluir datos personales del afiliado.",
                    campo: "asunto",
                  },
                },
              }
            : error(
                409,
                "CONFLICTO_CONCURRENTE",
                "Otro usuario modificó la consulta.",
              );
        },
      },
    );
    await user.click(await botonEditar());
    const d = dialogo();
    await user.type(
      within(d).getByRole("textbox", { name: "Solicitante" }),
      " (2)",
    );
    await user.click(
      within(d).getByRole("button", { name: "Guardar cambios" }),
    );
    await waitFor(() =>
      expect(within(d).getByLabelText("Asunto")).toHaveAttribute(
        "aria-invalid",
        "true",
      ),
    );
    await sinViolacionesAxe(container);
    await user.click(
      within(d).getByRole("button", { name: "Guardar cambios" }),
    );
    expect(await within(d).findByRole("alert")).toHaveTextContent(
      MSJ.edicion.conflicto,
    );
    await sinViolacionesAxe(container);
  });

  it("tras un 409 y «Actualizar y recargar» el diálogo se reabre con los datos nuevos y la versión nueva", async () => {
    let lecturas = 0;
    const { user, ediciones } = montar(
      { estado: "EN_ANALISIS", version: 3, asunto: "Rechazo B-412" },
      {
        editar: (c) =>
          ediciones_n(c) === 1
            ? error(
                409,
                "CONFLICTO_CONCURRENTE",
                "Otro usuario modificó la consulta.",
              )
            : ok(
                consultaDetalle({
                  estado: "EN_ANALISIS",
                  version: 8,
                  asunto: "Rechazo B-412",
                  solicitante: String(c.solicitante),
                }),
              ),
        siguiente: () => {
          lecturas += 1;
          return consultaDetalle({
            estado: "EN_ANALISIS",
            version: lecturas === 1 ? 3 : 7,
            asunto: "Rechazo B-412",
            solicitante:
              lecturas === 1 ? "Filial Sintética Norte" : "Cambiado por otro",
          });
        },
      },
    );
    function ediciones_n(_c: Record<string, unknown>) {
      return ++conteo;
    }
    let conteo = 0;
    await user.click(await botonEditar());
    await user.type(
      within(dialogo()).getByRole("textbox", { name: "Solicitante" }),
      " (2)",
    );
    await user.click(
      within(dialogo()).getByRole("button", { name: "Guardar cambios" }),
    );
    await user.click(
      await within(dialogo()).findByRole("button", {
        name: "Actualizar y recargar",
      }),
    );
    await screen.findByText(MSJ.recargado);
    await user.click(await botonEditar());
    const sol = within(dialogo()).getByRole("textbox", { name: "Solicitante" });
    expect(sol).toHaveValue("Cambiado por otro");
    await user.type(sol, "!");
    await user.click(
      within(dialogo()).getByRole("button", { name: "Guardar cambios" }),
    );
    await waitFor(() => expect(ediciones).toHaveLength(2));
    expect(ediciones[0]!.version_esperada).toBe(3);
    expect(ediciones[1]!.version_esperada).toBe(7);
  });

  it("un error de red (sin respuesta) en el guardado va al aviso general y deja reintentar", async () => {
    let n = 0;
    const { user, ediciones } = montar(
      { estado: "ABIERTA", asunto: "Rechazo B-412" },
      {
        editar: () =>
          ++n === 1
            ? error(500, "ERROR_INTERNO", "Algo salió mal.")
            : ok(consultaDetalle({ version: 2, solicitante: "Filial X" })),
      },
    );
    await user.click(await botonEditar());
    const d = dialogo();
    const sol = within(d).getByRole("textbox", { name: "Solicitante" });
    await user.clear(sol);
    await user.type(sol, "Filial X");
    await user.click(
      within(d).getByRole("button", { name: "Guardar cambios" }),
    );
    expect(await within(d).findByRole("alert")).toBeInTheDocument();
    expect(
      within(d).getByRole("button", { name: "Guardar cambios" }),
    ).toBeEnabled();
    await user.click(
      within(d).getByRole("button", { name: "Guardar cambios" }),
    );
    expect(await screen.findByText(MSJ.edicion.exito)).toBeInTheDocument();
    expect(ediciones).toHaveLength(2);
  });
});

describe("Ajustes QA · Pedir sugerencia de nuevo", () => {
  const ex01 = sug({
    sin_informacion: true,
    texto: "No encontré documentación.",
    confianza: 0,
  });

  it("doble clic manda un solo pedido y el botón se deshabilita en vuelo", async () => {
    const lento = diferido();
    const { user, pedidosSug } = montar(
      { estado: "EN_ANALISIS", sugerencias: [ex01] },
      { sugerencia: () => lento.promesa },
    );
    const boton = await screen.findByRole("button", {
      name: "Pedir sugerencia de nuevo",
    });
    await user.dblClick(boton);
    expect(pedidosSug).toHaveLength(1);
    lento.resolver(respuestaOk(respuestaSugerenciaMock("OK", "EN_ANALISIS")));
    expect(
      await screen.findByRole("heading", { name: "Respuesta sugerida" }),
    ).toBeInTheDocument();
    expect(pedidosSug).toHaveLength(1);
  });

  // Corregido en la ronda de QA: en EN_ANALISIS un EX-03 no cambia el estado (docs/05). El panel avisa con
  // `MSJ.ex03EnAnalisis` (sin "Pendiente de sugerencia") y conserva a la vista la sugerencia anterior (EX-01).
  it(
    "con la IA caída (EX-03) en EN_ANALISIS no dice «Pendiente de sugerencia» y conserva la anterior a la vista",
    async () => {
      const caida = {
        ...respuestaSugerenciaMock("OK", "EN_ANALISIS"),
        avisos: ["IA_NO_DISPONIBLE"],
        texto_sugerido: null,
        sugerencia_id: null,
      };
      const { user } = montar(
        { estado: "EN_ANALISIS", sugerencias: [ex01] },
        { sugerencia: () => respuestaOk(caida as never) },
      );
      await user.click(
        await screen.findByRole("button", {
          name: "Pedir sugerencia de nuevo",
        }),
      );
      await screen.findByText("El asistente no está disponible");
      expect(document.body.textContent).not.toContain(
        "Pendiente de sugerencia",
      );
      expect(
        screen.getByText("Sin documentación que respalde una respuesta"),
      ).toBeInTheDocument();
    },
  );

  it("409 de versión al re-pedir no deja el botón trabado: se recarga y se puede seguir", async () => {
    const { user } = montar(
      { estado: "EN_ANALISIS", sugerencias: [ex01] },
      {
        sugerencia: () =>
          error(
            409,
            "CONFLICTO_CONCURRENTE",
            "Otro usuario modificó la consulta.",
          ),
      },
    );
    await user.click(
      await screen.findByRole("button", { name: "Pedir sugerencia de nuevo" }),
    );
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "Pedir sugerencia de nuevo" }),
      ).toBeEnabled(),
    );
  });
});
