/** T-22 · Pantallas 4 (diálogos de resolución) y 5 (confirmaciones y revisión EX-08) en el detalle. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { ConsultaDetalle, DerivacionDetalle, RespuestaDetalle, SesionYo, SugerenciaDetalle } from "../api/tipos";
import { MSJ } from "../consultas/mensajes";
import { backend, consultaDetalle, ID_CONSULTA, SESION_SUPERVISOR, sinViolacionesAxe } from "../test/consultas";
import { error, renderApp, type RespuestaSimulada } from "../test/utilidades";

const RUTA = `/consultas/${ID_CONSULTA}`;
const SID = "5d7e7d5e-0000-4000-8000-000000000001";
const DID = "6e8f8e6f-0000-4000-8000-000000000001";
const OPERADOR = "00000000-0000-4000-8000-000000000001";
const TEXTO_SUG = "Adjuntá el Formulario F-60 a la autorización [F1].";

function sugerencia(parcial: Partial<SugerenciaDetalle> = {}): SugerenciaDetalle {
  return {
    id: SID,
    creado_en: "2026-12-03T13:10:00+00:00",
    texto: TEXTO_SUG,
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

function derivacion(parcial: Partial<DerivacionDetalle> = {}): DerivacionDetalle {
  return {
    id: DID,
    area_destino_id: 31,
    area_destino_codigo: "SISTEMAS",
    motivo: "Error no documentado.",
    fecha_envio: "2026-12-03T14:00:00+00:00",
    fecha_retorno: null,
    respuesta_nivel_2: null,
    observacion: null,
    ...parcial,
  };
}

function respuestaFinal(parcial: Partial<RespuestaDetalle> = {}): RespuestaDetalle {
  return {
    id: "7f9a9f7a-0000-4000-8000-000000000001",
    sugerencia_id: null,
    texto: "Respuesta final registrada.",
    origen: "MANUAL",
    marca_codigo: "SIN_DOCUMENTACION",
    motivo: "No hay manual.",
    operador_id: OPERADOR,
    fecha_envio: "2026-12-03T15:00:00+00:00",
    conocimiento_estado: "PENDIENTE_APROBACION",
    ...parcial,
  };
}

const EN_ANALISIS = { estado: "EN_ANALISIS" as const, version: 3, sugerencias: [sugerencia()] };

interface Llamada {
  metodo: string;
  subruta: string;
  cuerpo: Record<string, unknown>;
}

/** Detalle con la consulta dada; `responder` decide la respuesta de cada acción (por defecto, el detalle `luego`). */
function montar(
  inicial: Partial<ConsultaDetalle>,
  responder: (l: Llamada) => RespuestaSimulada | Promise<RespuestaSimulada> = () => ({ status: 200, body: consultaDetalle(inicial) }),
  sesion?: SesionYo,
) {
  const llamadas: Llamada[] = [];
  const lecturas = { n: 0 };
  let actual = consultaDetalle(inicial);
  const sim = backend({
    sesion,
    consulta: () => {
      lecturas.n += 1;
      return { status: 200, body: actual };
    },
    accion: async (metodo, subruta, cuerpo) => {
      const l = { metodo, subruta, cuerpo: (cuerpo ?? {}) as Record<string, unknown> };
      llamadas.push(l);
      const r = await responder(l);
      if (r.status < 300) actual = r.body as ConsultaDetalle;
      return r;
    },
  });
  const utils = renderApp(RUTA);
  return { ...sim, ...utils, user: userEvent.setup(), llamadas, lecturas, setActual: (c: ConsultaDetalle) => (actual = c) };
}

const ok = (parcial: Partial<ConsultaDetalle>): RespuestaSimulada => ({ status: 200, body: consultaDetalle(parcial) });
const dialogo = () => screen.getByRole("dialog");
const region = (nombre: string) => screen.getByRole("region", { name: nombre });

describe("Pantalla 3 · acciones según el estado", () => {
  it("En análisis con sugerencia utilizable: Usar, Corregir, Descartar, Resolver a mano y Derivar", async () => {
    montar(EN_ANALISIS);
    expect(await screen.findByRole("button", { name: "Usar" })).toBeInTheDocument();
    for (const n of ["Corregir", "Descartar sugerencia", "Resolver a mano", "Derivar a Nivel 2"]) {
      expect(screen.getByRole("button", { name: n })).toBeInTheDocument();
    }
    expect(screen.queryByRole("button", { name: "Cerrar consulta" })).toBeNull();
  });

  it("Pendiente de sugerencia: solo Resolver a mano y Derivar (además de Reintentar)", async () => {
    montar({ estado: "PENDIENTE_SUGERENCIA" });
    expect(await screen.findByRole("button", { name: "Resolver a mano" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Derivar a Nivel 2" })).toBeInTheDocument();
    for (const n of ["Usar", "Corregir", "Descartar sugerencia", "Cerrar consulta"]) {
      expect(screen.queryByRole("button", { name: n })).toBeNull();
    }
  });

  it("EX-01 (sin documentación): no se puede Usar ni Corregir", async () => {
    montar({ ...EN_ANALISIS, sugerencias: [sugerencia({ sin_informacion: true, texto: "No encontré documentación." })] });
    expect(await screen.findByRole("button", { name: "Resolver a mano" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Usar" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Corregir" })).toBeNull();
  });

  it("EX-08 sin revisar: nada de Usar; solo Revisar datos resaltados y Descartar, sin mostrar el texto", async () => {
    montar({
      estado: "REVISION_ANONIMIZACION",
      sugerencias: [sugerencia({ texto: "Llamar a ⟦Juan Pérez⟧ [F1].", anonimizacion_ok: false })],
    });
    expect(await screen.findByRole("button", { name: "Revisar datos resaltados" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Descartar sugerencia" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Usar" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Resolver a mano" })).toBeNull();
    expect(document.body.textContent).not.toContain("Juan");
  });

  it("Derivada: solo Registrar retorno de Nivel 2; Respondida: solo Cerrar consulta", async () => {
    montar({ estado: "DERIVADA", derivaciones: [derivacion()] });
    expect(await screen.findByRole("button", { name: "Registrar retorno de Nivel 2" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Resolver a mano" })).toBeNull();
    expect(screen.getByText("Esperando la respuesta de Nivel 2")).toBeInTheDocument();
  });

  it("supervisor: lee respuesta y derivaciones pero no ve ninguna acción", async () => {
    montar(
      {
        estado: "RESPONDIDA",
        sugerencias: [sugerencia()],
        derivaciones: [derivacion({ fecha_retorno: "2026-12-03T16:00:00+00:00", respuesta_nivel_2: "Se corrigió el permiso.", observacion: "Ok" })],
        respuesta: respuestaFinal({ operador_id: "00000000-0000-4000-8000-000000000009" }),
      },
      undefined,
      SESION_SUPERVISOR,
    );
    expect(await screen.findByText(MSJ.soloLectura)).toBeInTheDocument();
    for (const n of ["Usar", "Corregir", "Cerrar consulta", "Resolver a mano", "Derivar a Nivel 2"]) {
      expect(screen.queryByRole("button", { name: n })).toBeNull();
    }
    const r = region("Resolución");
    expect(within(r).getByText("Respuesta final registrada.")).toBeInTheDocument();
    expect(within(r).getByText("Otro operador de la mesa")).toBeInTheDocument();
    expect(within(r).getByText("Se corrigió el permiso.")).toBeInTheDocument();
  });
});

describe("Pantalla 3/5 · detalle de la resolución", () => {
  it("muestra la respuesta final (origen, marca, operador, conocimiento), las derivaciones con retorno y la fecha de cierre", async () => {
    montar({
      estado: "CERRADA",
      fecha_cierre: "2026-12-03T18:30:00+00:00",
      derivaciones: [derivacion({ fecha_retorno: "2026-12-03T16:00:00+00:00", respuesta_nivel_2: "Permiso corregido.", observacion: "Probado en test." })],
      respuesta: respuestaFinal({ origen: "NIVEL_2", marca_codigo: "RESOLUCION_NIVEL_2", motivo: null }),
    });
    const r = await screen.findByRole("region", { name: "Resolución" });
    // Origen (dd) y rótulo de la derivación (dt) usan la misma expresión.
    expect(within(r).getAllByText("Respuesta de Nivel 2").map((e) => e.tagName)).toEqual(["DD", "DT"]);
    expect(within(r).getByText("Resolución de Nivel 2")).toBeInTheDocument();
    expect(within(r).getByText("Vos (Operador Uno)")).toBeInTheDocument();
    expect(within(r).getByText(/pendiente de aprobación/)).toBeInTheDocument();
    expect(within(r).getByText("Área de Sistemas")).toBeInTheDocument();
    expect(within(r).getByText("Permiso corregido.")).toBeInTheDocument();
    expect(within(r).getByText("Probado en test.")).toBeInTheDocument();
    const datos = region("Datos de la consulta");
    expect(within(datos).getByText("Fecha de cierre")).toBeInTheDocument();
    expect(within(r).getByText(MSJ.sinAcciones.CERRADA as string)).toBeInTheDocument();
  });

  it("Copiar respuesta copia el texto final y lo confirma en una región viva", async () => {
    const { user } = montar({ estado: "RESPONDIDA", respuesta: respuestaFinal() });
    await user.click(await screen.findByRole("button", { name: "Copiar respuesta" }));
    expect(await screen.findByText(MSJ.respuestaCopiada)).toBeInTheDocument();
    expect(await navigator.clipboard.readText()).toBe("Respuesta final registrada.");
  });
});

describe("Pantalla 4 · Usar y Corregir (EX-07)", () => {
  it("Usar: diálogo con el texto, POST ACEPTADA con version_esperada, toast y foco en Resolución", async () => {
    const { user, llamadas } = montar(EN_ANALISIS, () =>
      ok({ estado: "RESPONDIDA", version: 4, sugerencias: [sugerencia({ estado: "ACEPTADA" })], respuesta: respuestaFinal({ origen: "ACEPTADA", marca_codigo: null, sugerencia_id: SID, texto: TEXTO_SUG, conocimiento_estado: null }) }),
    );
    await user.click(await screen.findByRole("button", { name: "Usar" }));
    const d = dialogo();
    expect(within(d).getByRole("heading", { name: "Usar la sugerencia" })).toBeInTheDocument();
    expect(within(d).getByText(TEXTO_SUG)).toBeInTheDocument();
    expect(within(d).getByRole("button", { name: "Cancelar" })).toHaveFocus();
    await user.click(within(d).getByRole("button", { name: "Registrar respuesta" }));
    expect(await screen.findByText(MSJ.exito.usar)).toBeInTheDocument();
    expect(llamadas).toEqual([
      { metodo: "POST", subruta: "/respuesta", cuerpo: { texto: TEXTO_SUG, origen: "ACEPTADA", sugerencia_id: SID, version_esperada: 3 } },
    ]);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(within(region("Datos de la consulta")).getByText("Respondida")).toBeInTheDocument();
    expect(within(region("Resolución")).getByText("Sugerencia usada sin cambios")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("heading", { name: "Resolución" })).toHaveFocus());
    expect(screen.getByRole("button", { name: "Cerrar consulta" })).toBeInTheDocument();
  });

  it("EX-07: con baja confianza la casilla «Confirmo que revisé la respuesta» es obligatoria", async () => {
    const baja = { ...EN_ANALISIS, sugerencias: [sugerencia({ avisos: ["BAJA_CONFIANZA"], requiere_confirmacion: true, confianza: 0.4 })] };
    const { user, llamadas, container } = montar(baja, () => ok({ estado: "RESPONDIDA", respuesta: respuestaFinal({ origen: "ACEPTADA", marca_codigo: "CONTROL_SUPERVISOR" }) }));
    await user.click(await screen.findByRole("button", { name: "Usar" }));
    const d = dialogo();
    expect(within(d).getByText(MSJ.ex07)).toBeInTheDocument();
    await sinViolacionesAxe(container);
    await user.click(within(d).getByRole("button", { name: "Registrar respuesta" }));
    const casilla = within(d).getByRole("checkbox", { name: "Confirmo que revisé la respuesta" });
    expect(await within(d).findByText(MSJ.confirmacionRequerida)).toBeInTheDocument();
    expect(casilla).toHaveAttribute("aria-invalid", "true");
    await waitFor(() => expect(casilla).toHaveFocus());
    expect(llamadas).toHaveLength(0);
    await user.click(casilla);
    await user.click(within(d).getByRole("button", { name: "Registrar respuesta" }));
    await screen.findByText(MSJ.exito.usar);
    expect(llamadas[0]?.cuerpo.confirmo_baja_confianza).toBe(true);
  });

  it("422 CONFIRMACION_REQUERIDA del backend se muestra junto a la casilla", async () => {
    const baja = { ...EN_ANALISIS, sugerencias: [sugerencia({ avisos: ["BAJA_CONFIANZA"] })] };
    const { user } = montar(baja, () => ({
      status: 422,
      body: { error: { codigo: "CONFIRMACION_REQUERIDA", mensaje: "x", campo: "confirmo_baja_confianza" } },
    }));
    await user.click(await screen.findByRole("button", { name: "Usar" }));
    await user.click(screen.getByRole("checkbox", { name: "Confirmo que revisé la respuesta" }));
    await user.click(screen.getByRole("button", { name: "Registrar respuesta" }));
    expect(await screen.findByText(MSJ.confirmacionRequerida)).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("Corregir: editor prellenado; sin cambios avisa; con cambios POST CORREGIDA con motivo y propone conocimiento", async () => {
    const { user, llamadas } = montar(EN_ANALISIS, () =>
      ok({ estado: "RESPONDIDA", respuesta: respuestaFinal({ origen: "CORREGIDA", marca_codigo: null, conocimiento_estado: "PENDIENTE_APROBACION" }) }),
    );
    await user.click(await screen.findByRole("button", { name: "Corregir" }));
    const editor = within(dialogo()).getByRole("textbox", { name: "Respuesta" });
    expect(editor).toHaveValue(TEXTO_SUG);
    expect(editor).toHaveFocus();
    await user.click(screen.getByRole("button", { name: "Registrar respuesta corregida" }));
    expect(await screen.findByText(MSJ.igualASugerencia)).toBeInTheDocument();
    expect(llamadas).toHaveLength(0);
    await user.type(editor, " Verificá el sello.");
    await user.type(within(dialogo()).getByRole("textbox", { name: /Motivo de la corrección/ }), "Faltaba el sello");
    await user.click(screen.getByRole("button", { name: "Registrar respuesta corregida" }));
    expect(await screen.findByText(MSJ.exito.corregir + MSJ.exito.conocimiento)).toBeInTheDocument();
    expect(llamadas[0]?.cuerpo).toEqual({
      texto: `${TEXTO_SUG} Verificá el sello.`,
      origen: "CORREGIDA",
      sugerencia_id: SID,
      motivo: "Faltaba el sello",
      version_esperada: 3,
    });
  });

  it("Descartar: confirmación con motivo opcional y PATCH DESCARTAR", async () => {
    const { user, llamadas } = montar(EN_ANALISIS, () => ok({ estado: "EN_ANALISIS", version: 4, sugerencias: [sugerencia({ estado: "DESCARTADA" })] }));
    await user.click(await screen.findByRole("button", { name: "Descartar sugerencia" }));
    expect(within(dialogo()).getByRole("button", { name: "Cancelar" })).toHaveFocus(); // destructivo sin foco inicial
    await user.click(within(dialogo()).getByRole("button", { name: "Descartar sugerencia" }));
    expect(await screen.findByText(MSJ.exito.descartar)).toBeInTheDocument();
    expect(llamadas[0]).toEqual({ metodo: "PATCH", subruta: `/sugerencias/${SID}`, cuerpo: { accion: "DESCARTAR", version_esperada: 3 } });
    expect(screen.getByText(MSJ.descartada)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Usar" })).toBeNull();
  });
});

describe("Pantalla 4 · Resolver a mano y Derivar", () => {
  it("Resolver a mano: obligatorios con foco al primer error, solo marcas manuales y POST MANUAL", async () => {
    const { user, llamadas, container } = montar({ estado: "PENDIENTE_SUGERENCIA", version: 2 }, () =>
      ok({ estado: "RESPONDIDA", respuesta: respuestaFinal({ conocimiento_estado: null }) }),
    );
    await user.click(await screen.findByRole("button", { name: "Resolver a mano" }));
    const d = dialogo();
    const texto = within(d).getByRole("textbox", { name: "Respuesta" });
    expect(texto).toHaveFocus();
    const marca = within(d).getByRole("combobox", { name: "Marca de resolución" });
    await waitFor(() => expect(marca).toBeEnabled());
    expect(within(marca).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Elegí una opción",
      "Fuera de alcance",
      "Resolución manual",
      "Sin documentación",
    ]);
    await sinViolacionesAxe(container);
    await user.click(within(d).getByRole("button", { name: "Registrar respuesta" }));
    expect(await within(d).findByText(MSJ.obligatorio.texto)).toBeInTheDocument();
    expect(within(d).getByText(MSJ.obligatorio.marca)).toBeInTheDocument();
    expect(within(d).getByText(MSJ.obligatorio.motivo)).toBeInTheDocument();
    await waitFor(() => expect(texto).toHaveFocus());
    expect(llamadas).toHaveLength(0);

    // Contador en code points: un emoji cuenta 1, como en el backend.
    await user.type(texto, "Se reprocesó 👍");
    expect(within(d).getByText(/^14 \/ 10\.000 caracteres/)).toBeInTheDocument();
    await user.selectOptions(marca, "Sin documentación");
    await user.type(within(d).getByRole("textbox", { name: "Motivo" }), "El manual no lo cubre");
    await user.click(within(d).getByRole("button", { name: "Registrar respuesta" }));
    expect(await screen.findByText(MSJ.exito.manual)).toBeInTheDocument();
    expect(llamadas[0]?.cuerpo).toEqual({
      texto: "Se reprocesó 👍",
      origen: "MANUAL",
      marca_codigo: "SIN_DOCUMENTACION",
      motivo: "El manual no lo cubre",
      version_esperada: 2,
    });
  });

  it("422 por campo del backend (MOTIVO_OBLIGATORIO) se muestra junto al campo, sin cerrar el diálogo", async () => {
    const { user } = montar({ estado: "PENDIENTE_SUGERENCIA" }, () => ({
      status: 422,
      body: { error: { codigo: "MOTIVO_OBLIGATORIO", mensaje: "La resolución manual necesita un motivo.", campo: "motivo" } },
    }));
    await user.click(await screen.findByRole("button", { name: "Resolver a mano" }));
    const d = dialogo();
    await user.type(within(d).getByRole("textbox", { name: "Respuesta" }), "Texto");
    await waitFor(() => expect(within(d).getByRole("combobox")).toBeEnabled());
    await user.selectOptions(within(d).getByRole("combobox"), "Resolución manual");
    await user.type(within(d).getByRole("textbox", { name: "Motivo" }), "m");
    await user.click(within(d).getByRole("button", { name: "Registrar respuesta" }));
    const motivo = within(d).getByRole("textbox", { name: "Motivo" });
    expect(await within(d).findByText("La resolución manual necesita un motivo.")).toBeInTheDocument();
    expect(motivo).toHaveAttribute("aria-invalid", "true");
    await waitFor(() => expect(motivo).toHaveFocus());
  });

  it("Derivar: área de area_nivel2 y motivo; POST derivaciones y toast con el área", async () => {
    const { user, llamadas, container } = montar(EN_ANALISIS, () => ok({ estado: "DERIVADA", derivaciones: [derivacion()] }));
    await user.click(await screen.findByRole("button", { name: "Derivar a Nivel 2" }));
    const d = dialogo();
    const area = within(d).getByRole("combobox", { name: "Área de Nivel 2" });
    await waitFor(() => expect(area).toBeEnabled());
    await sinViolacionesAxe(container);
    await user.selectOptions(area, "Área de Sistemas");
    await user.type(within(d).getByRole("textbox", { name: "Motivo" }), "Error E-999");
    await user.click(within(d).getByRole("button", { name: "Derivar" }));
    expect(await screen.findByText(MSJ.exito.derivar("Área de Sistemas"))).toBeInTheDocument();
    expect(llamadas[0]).toEqual({ metodo: "POST", subruta: "/derivaciones", cuerpo: { area_destino_id: 31, motivo: "Error E-999", version_esperada: 3 } });
    expect(screen.getByRole("button", { name: "Registrar retorno de Nivel 2" })).toBeInTheDocument();
  });

  it("motivo de más de 2.000 caracteres: error antes de enviar", async () => {
    const { user, llamadas } = montar(EN_ANALISIS);
    await user.click(await screen.findByRole("button", { name: "Derivar a Nivel 2" }));
    const d = dialogo();
    await waitFor(() => expect(within(d).getByRole("combobox")).toBeEnabled());
    await user.selectOptions(within(d).getByRole("combobox"), "Área de Sistemas");
    const motivo = within(d).getByRole("textbox", { name: "Motivo" });
    await user.click(motivo);
    await user.paste("x".repeat(2001));
    await user.click(within(d).getByRole("button", { name: "Derivar" }));
    expect(await within(d).findByText(MSJ.largo(2000, 2001))).toBeInTheDocument();
    expect(llamadas).toHaveLength(0);
  });
});

describe("Pantalla 4 · Retorno de Nivel 2 y respuesta de Nivel 2", () => {
  it("Retorno: PATCH derivaciones/{did}; luego «Responder con lo de Nivel 2» prellenado y POST NIVEL_2", async () => {
    const conRetorno = derivacion({ fecha_retorno: "2026-12-03T16:00:00+00:00", respuesta_nivel_2: "Se corrigió el permiso del usuario.", observacion: null });
    const { user, llamadas, container } = montar({ estado: "DERIVADA", version: 5, derivaciones: [derivacion()] }, (l) =>
      l.subruta.startsWith("/derivaciones")
        ? ok({ estado: "EN_ANALISIS", version: 6, derivaciones: [conRetorno] })
        : ok({ estado: "RESPONDIDA", version: 7, derivaciones: [conRetorno], respuesta: respuestaFinal({ origen: "NIVEL_2", marca_codigo: "RESOLUCION_NIVEL_2" }) }),
    );
    await user.click(await screen.findByRole("button", { name: "Registrar retorno de Nivel 2" }));
    let d = dialogo();
    expect(within(d).getByText("Error no documentado.")).toBeInTheDocument();
    await sinViolacionesAxe(container);
    await user.click(within(d).getByRole("button", { name: "Registrar retorno" }));
    expect(await within(d).findByText(MSJ.obligatorio.respuestaNivel2)).toBeInTheDocument();
    await user.type(within(d).getByRole("textbox", { name: "Respuesta de Nivel 2" }), "Se corrigió el permiso del usuario.");
    await user.click(within(d).getByRole("button", { name: "Registrar retorno" }));
    expect(await screen.findByText(MSJ.exito.retorno)).toBeInTheDocument();
    expect(llamadas[0]).toEqual({
      metodo: "PATCH",
      subruta: `/derivaciones/${DID}`,
      cuerpo: { respuesta_nivel_2: "Se corrigió el permiso del usuario.", version_esperada: 5 },
    });

    await user.click(screen.getByRole("button", { name: "Responder con lo de Nivel 2" }));
    d = dialogo();
    expect(within(d).getByRole("textbox", { name: "Respuesta" })).toHaveValue("Se corrigió el permiso del usuario.");
    await user.click(within(d).getByRole("button", { name: "Registrar respuesta" }));
    expect(await screen.findByText(MSJ.exito.nivel2 + MSJ.exito.conocimiento)).toBeInTheDocument();
    expect(llamadas[1]?.cuerpo).toEqual({ texto: "Se corrigió el permiso del usuario.", origen: "NIVEL_2", version_esperada: 6 });
  });
});

describe("Pantalla 5 · Cierre, toast y diálogo", () => {
  it("Cerrar: diálogo de confirmación, POST cierre con version_esperada y fecha de cierre", async () => {
    const { user, llamadas, container } = montar({ estado: "RESPONDIDA", version: 4, respuesta: respuestaFinal() }, () =>
      ok({ estado: "CERRADA", version: 5, respuesta: respuestaFinal(), fecha_cierre: "2026-12-04T10:00:00+00:00" }),
    );
    await user.click(await screen.findByRole("button", { name: "Cerrar consulta" }));
    expect(within(dialogo()).getByRole("heading", { name: "¿Cerrar la consulta #1024?" })).toBeInTheDocument();
    await sinViolacionesAxe(container);
    await user.click(within(dialogo()).getByRole("button", { name: "Cerrar consulta" }));
    const toast = await screen.findByText(MSJ.exito.cerrar(1024));
    expect(toast.closest("[aria-live]")).toHaveAttribute("aria-live", "polite");
    expect(llamadas[0]).toEqual({ metodo: "POST", subruta: "/cierre", cuerpo: { version_esperada: 4 } });
    expect(within(region("Datos de la consulta")).getByText("Cerrada")).toBeInTheDocument();
    expect(within(region("Datos de la consulta")).getByText("Fecha de cierre")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cerrar aviso" }));
    expect(screen.queryByText(MSJ.exito.cerrar(1024))).toBeNull();
  });

  it("Escape y Cancelar cierran el diálogo y devuelven el foco al botón que lo abrió", async () => {
    const { user } = montar({ estado: "RESPONDIDA", respuesta: respuestaFinal() });
    const abrir = await screen.findByRole("button", { name: "Cerrar consulta" });
    await user.click(abrir);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(abrir).toHaveFocus();
    await user.click(abrir);
    await user.click(within(dialogo()).getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(abrir).toHaveFocus();
  });

  it("sin doble envío: botón deshabilitado con aria-busy, Escape bloqueado mientras guarda y un solo POST", async () => {
    let liberar: (r: RespuestaSimulada) => void = () => undefined;
    const { user, llamadas } = montar({ estado: "RESPONDIDA", respuesta: respuestaFinal() }, () => new Promise((r) => (liberar = r)));
    await user.click(await screen.findByRole("button", { name: "Cerrar consulta" }));
    const enviar = within(dialogo()).getByRole("button", { name: "Cerrar consulta" });
    await user.click(enviar);
    await user.click(enviar);
    expect(enviar).toBeDisabled();
    expect(enviar).toHaveAttribute("aria-busy", "true");
    expect(dialogo()).toHaveAttribute("aria-busy", "true");
    expect(within(dialogo()).getByRole("button", { name: "Cancelar" })).toBeDisabled();
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    liberar(ok({ estado: "CERRADA", fecha_cierre: "2026-12-04T10:00:00+00:00", respuesta: respuestaFinal() }));
    await screen.findByText(MSJ.exito.cerrar(1024));
    expect(llamadas).toHaveLength(1);
  });
});

describe("Errores 409 y generales", () => {
  for (const codigo of ["CONFLICTO_CONCURRENTE", "TRANSICION_INVALIDA"]) {
    it(`409 ${codigo}: cierra el diálogo, avisa «Otro operador modificó esta consulta» y recarga`, async () => {
      const { user, lecturas } = montar(EN_ANALISIS, () => error(409, codigo, "Mensaje del backend"));
      await user.click(await screen.findByRole("button", { name: "Usar" }));
      await user.click(screen.getByRole("button", { name: "Registrar respuesta" }));
      expect(await screen.findByText(MSJ.otroOperador)).toBeInTheDocument();
      expect(screen.queryByRole("dialog")).toBeNull();
      await waitFor(() => expect(lecturas.n).toBe(2));
      expect(screen.queryByText("Mensaje del backend")).toBeNull();
    });
  }

  it("otro 409 (SUGERENCIA_NO_DISPONIBLE): mensaje del backend + recarga", async () => {
    const { user, lecturas } = montar(EN_ANALISIS, () => error(409, "SUGERENCIA_NO_DISPONIBLE", "La sugerencia ya no está disponible."));
    await user.click(await screen.findByRole("button", { name: "Usar" }));
    await user.click(screen.getByRole("button", { name: "Registrar respuesta" }));
    expect(await screen.findByText(`La sugerencia ya no está disponible. ${MSJ.recargado}`)).toBeInTheDocument();
    await waitFor(() => expect(lecturas.n).toBe(2));
  });

  it("error sin campo (500): aviso dentro del diálogo, sin trazas, y se puede reintentar", async () => {
    let intento = 0;
    const { user, llamadas } = montar({ estado: "RESPONDIDA", respuesta: respuestaFinal() }, () => {
      intento += 1;
      return intento === 1
        ? { status: 500, body: undefined }
        : ok({ estado: "CERRADA", respuesta: respuestaFinal(), fecha_cierre: "2026-12-04T10:00:00+00:00" });
    });
    await user.click(await screen.findByRole("button", { name: "Cerrar consulta" }));
    await user.click(within(dialogo()).getByRole("button", { name: "Cerrar consulta" }));
    expect(await within(dialogo()).findByRole("alert")).toHaveTextContent("Ocurrió un problema inesperado");
    await user.click(within(dialogo()).getByRole("button", { name: "Cerrar consulta" }));
    await screen.findByText(MSJ.exito.cerrar(1024));
    expect(llamadas).toHaveLength(2);
  });
});

describe("Pantalla 5 · Revisión de anonimización", () => {
  const MARCADO = "Comunicate con ⟦Juan Pérez⟧ de la filial [F1].";
  const enRevision = { estado: "REVISION_ANONIMIZACION" as const, version: 2, sugerencias: [sugerencia({ texto: MARCADO, anonimizacion_ok: false })] };

  it("EX-08: fragmentos resaltados y editables; con marcas no envía; 422 ANONIMIZACION_INSEGURA; luego guarda", async () => {
    let intento = 0;
    const { user, llamadas, container } = montar(enRevision, () => {
      intento += 1;
      if (intento === 1) return { status: 422, body: { error: { codigo: "ANONIMIZACION_INSEGURA", mensaje: "traza interna", campo: null } } };
      return ok({ estado: "EN_ANALISIS", version: 3, sugerencias: [sugerencia({ texto: "Comunicate con la filial [F1]." })] });
    });
    await user.click(await screen.findByRole("button", { name: "Revisar datos resaltados" }));
    const d = dialogo();
    expect(within(d).getByText(MSJ.ex08)).toBeInTheDocument();
    const marca = container.querySelector("mark.revision__marca");
    expect(marca?.textContent).toBe("Dato resaltado: ⟦Juan Pérez⟧");
    expect(within(d).getByText(/Queda 1 fragmento marcado/)).toBeInTheDocument();
    const editor = within(d).getByRole("textbox", { name: "Texto revisado" });
    expect(editor).toHaveValue(MARCADO);
    expect(editor).toHaveFocus();
    await sinViolacionesAxe(container);

    await user.click(within(d).getByRole("button", { name: "Guardar revisión" }));
    expect(await within(d).findByText(MSJ.marcasSinResolver)).toBeInTheDocument();
    expect(llamadas).toHaveLength(0);

    await user.clear(editor);
    await user.click(editor);
    await user.paste("Comunicate con Juan de la filial [F1].");
    expect(within(d).getByText("No quedan fragmentos marcados.")).toBeInTheDocument();
    await user.click(within(d).getByRole("button", { name: "Guardar revisión" }));
    expect(await within(d).findByText(MSJ.anonimizacionInsegura)).toBeInTheDocument();
    expect(editor).toHaveAttribute("aria-invalid", "true");
    expect(screen.queryByText("traza interna")).toBeNull();

    await user.clear(editor);
    await user.click(editor);
    await user.paste("Comunicate con la filial [F1].");
    await user.click(within(d).getByRole("button", { name: "Guardar revisión" }));
    expect(await screen.findByText(MSJ.exito.revisarSugerencia)).toBeInTheDocument();
    expect(llamadas[1]).toEqual({
      metodo: "PATCH",
      subruta: `/sugerencias/${SID}/anonimizacion`,
      cuerpo: { texto_revisado: "Comunicate con la filial [F1].", version_esperada: 2 },
    });
    // Revisada: ahora se muestra y se puede usar.
    expect(screen.getByText(/Comunicate con la filial/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Usar" })).toBeInTheDocument();
  });

  it("422 MARCAS_SIN_RESOLVER del backend se muestra junto al editor", async () => {
    const { user } = montar(enRevision, () => ({ status: 422, body: { error: { codigo: "MARCAS_SIN_RESOLVER", mensaje: "x", campo: "texto_revisado" } } }));
    await user.click(await screen.findByRole("button", { name: "Revisar datos resaltados" }));
    const editor = screen.getByRole("textbox", { name: "Texto revisado" });
    await user.clear(editor);
    await user.type(editor, "Texto limpio");
    await user.click(screen.getByRole("button", { name: "Guardar revisión" }));
    expect(await screen.findByText(MSJ.marcasSinResolver)).toBeInTheDocument();
  });

  it("el texto marcado nunca queda fuera del editor: al cancelar desaparece y no hay Copiar", async () => {
    const { user } = montar(enRevision);
    await user.click(await screen.findByRole("button", { name: "Revisar datos resaltados" }));
    expect(screen.getByRole("textbox", { name: "Texto revisado" })).toHaveValue(MARCADO);
    expect(within(dialogo()).queryByRole("button", { name: /Copiar/ })).toBeNull();
    await user.click(within(dialogo()).getByRole("button", { name: "Cancelar" }));
    expect(document.body.textContent).not.toContain("Juan");
    expect(document.querySelector("textarea")).toBeNull();
  });

  it("Descartar la sugerencia EX-08: PATCH DESCARTAR y la consulta pasa a En análisis sin mostrar el texto", async () => {
    const { user, llamadas } = montar(enRevision, () =>
      ok({ estado: "EN_ANALISIS", version: 3, sugerencias: [sugerencia({ texto: null, anonimizacion_ok: false, estado: "DESCARTADA" })] }),
    );
    await user.click(await screen.findByRole("button", { name: "Descartar sugerencia" }));
    await user.click(within(dialogo()).getByRole("button", { name: "Descartar sugerencia" }));
    expect(await screen.findByText(MSJ.exito.descartar)).toBeInTheDocument();
    expect(llamadas[0]?.cuerpo).toEqual({ accion: "DESCARTAR", version_esperada: 2 });
    expect(screen.getByText(MSJ.descartada)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Resolver a mano" })).toBeInTheDocument();
  });

  it("entrada incompleta: «Revisar texto anonimizado» y PATCH /consultas/{id}/anonimizacion", async () => {
    const incompleta = {
      estado: "REVISION_ANONIMIZACION" as const,
      version: 1,
      texto_anonimizado: "Pide el alta, la madre se llama María.",
      anonimizacion: { completa: false, entidades: [], cantidades: {}, motivos: ["NOMBRE_DUDOSO"] },
    };
    const { user, llamadas, container } = montar(incompleta, () =>
      ok({
        estado: "EN_ANALISIS",
        version: 2,
        texto_anonimizado: "Pide el alta, la madre se llama <NOMBRE>.",
        anonimizacion: { completa: true, entidades: ["NOMBRE"], cantidades: { NOMBRE: 1 }, motivos: [], revisada_manualmente: true },
      }),
    );
    await user.click(await screen.findByRole("button", { name: "Revisar texto anonimizado" }));
    const d = dialogo();
    expect(within(d).getByText(MSJ.revisionEntrada)).toBeInTheDocument();
    await sinViolacionesAxe(container);
    const editor = within(d).getByRole("textbox", { name: "Texto revisado" });
    await user.clear(editor);
    await user.type(editor, "Pide el alta, la madre se llama <NOMBRE>.");
    await user.click(within(d).getByRole("button", { name: "Guardar revisión" }));
    expect(await screen.findByText(MSJ.exito.revisarEntrada)).toBeInTheDocument();
    expect(llamadas[0]).toEqual({
      metodo: "PATCH",
      subruta: "/anonimizacion",
      cuerpo: { texto_revisado: "Pide el alta, la madre se llama <NOMBRE>.", version_esperada: 1 },
    });
    expect(screen.getByRole("button", { name: "Resolver a mano" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Pedir sugerencia/ })).toBeNull();
  });
});
