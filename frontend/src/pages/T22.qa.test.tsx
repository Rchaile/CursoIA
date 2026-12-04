/**
 * QA de T-22 (pantallas 4 y 5): intenta romper las acciones de resolución del detalle.
 * Contratos: docs/05 "Resolución, derivación y cierre" y "Revisión de la entrada", docs/04, docs/08.
 * Todo con datos sintéticos.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ErrorApi } from "../api/client";
import {
  accionSugerenciaMock,
  cerrarConsultaMock,
  derivarConsultaMock,
  obtenerConsultaMock,
  registrarRespuestaMock,
  registrarRetornoMock,
  reiniciarConsultasMock,
  revisarEntradaMock,
  revisarSugerenciaMock,
} from "../api/mocks/consultas";
import type {
  ConsultaDetalle,
  DerivacionDetalle,
  EstadoConsulta,
  RespuestaDetalle,
  SesionYo,
  SugerenciaDetalle,
} from "../api/tipos";
import { MSJ } from "../consultas/mensajes";
import { backend, consultaDetalle, ID_CONSULTA, SESION_SUPERVISOR, sinViolacionesAxe } from "../test/consultas";
import { error, renderApp, ubicacion, type RespuestaSimulada } from "../test/utilidades";

const RUTA = `/consultas/${ID_CONSULTA}`;
const SID = "5d7e7d5e-0000-4000-8000-000000000001";
const DID = "6e8f8e6f-0000-4000-8000-000000000001";
const OPERADOR = "00000000-0000-4000-8000-000000000001";
const TEXTO_SUG = "Adjuntá el Formulario F-60 a la autorización [F1].";
const VERSION = 7;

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

interface Llamada {
  metodo: string;
  subruta: string;
  cuerpo: Record<string, unknown>;
}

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

function diferido() {
  let resolver!: (r: RespuestaSimulada) => void;
  const promesa = new Promise<RespuestaSimulada>((r) => {
    resolver = r;
  });
  return { promesa, resolver };
}

const detalleOk = (parcial: Partial<ConsultaDetalle>): RespuestaSimulada => ({ status: 200, body: consultaDetalle(parcial) });
const dialogo = () => screen.getByRole("dialog");
const enDialogo = () => within(dialogo());
const region = (nombre: string) => screen.getByRole("region", { name: nombre });
const escribir = (el: HTMLElement, valor: string) => fireEvent.change(el, { target: { value: valor } });
const boton = (n: string) => screen.queryByRole("button", { name: n });

const TODAS_LAS_ACCIONES = [
  "Usar",
  "Corregir",
  "Descartar sugerencia",
  "Resolver a mano",
  "Derivar a Nivel 2",
  "Registrar retorno de Nivel 2",
  "Responder con lo de Nivel 2",
  "Cerrar consulta",
  "Revisar datos resaltados",
  "Revisar texto anonimizado",
];

function presentes(): string[] {
  return TODAS_LAS_ACCIONES.filter((n) => boton(n) !== null);
}

/* ------------------------------------------------------------------------------------------------ */
/* 1. Acciones ofrecidas según estado y perfil                                                       */
/* ------------------------------------------------------------------------------------------------ */

interface CasoEstado {
  nombre: string;
  detalle: Partial<ConsultaDetalle>;
  esperadas: string[];
}

const retornoN2 = derivacion({ fecha_retorno: "2026-12-03T16:00:00+00:00", respuesta_nivel_2: "Permiso corregido." });

const CASOS_ESTADO: CasoEstado[] = [
  { nombre: "ABIERTA aunque haya una sugerencia GENERADA colgada", detalle: { estado: "ABIERTA", sugerencias: [sugerencia()] }, esperadas: [] },
  {
    nombre: "PENDIENTE_SUGERENCIA con sugerencia GENERADA colgada",
    detalle: { estado: "PENDIENTE_SUGERENCIA", sugerencias: [sugerencia()] },
    esperadas: ["Resolver a mano", "Derivar a Nivel 2"],
  },
  {
    nombre: "EN_ANALISIS con sugerencia utilizable",
    detalle: { estado: "EN_ANALISIS", sugerencias: [sugerencia()] },
    esperadas: ["Usar", "Corregir", "Descartar sugerencia", "Resolver a mano", "Derivar a Nivel 2"],
  },
  {
    nombre: "EN_ANALISIS con la sugerencia ya DESCARTADA",
    detalle: { estado: "EN_ANALISIS", sugerencias: [sugerencia({ estado: "DESCARTADA" })] },
    esperadas: ["Resolver a mano", "Derivar a Nivel 2"],
  },
  {
    nombre: "EN_ANALISIS con sugerencia CORREGIDA",
    detalle: { estado: "EN_ANALISIS", sugerencias: [sugerencia({ estado: "CORREGIDA" })] },
    esperadas: ["Resolver a mano", "Derivar a Nivel 2"],
  },
  {
    nombre: "EN_ANALISIS con EX-01 (sin información)",
    detalle: { estado: "EN_ANALISIS", sugerencias: [sugerencia({ sin_informacion: true, texto: "No encontré." })] },
    esperadas: ["Resolver a mano", "Derivar a Nivel 2"],
  },
  {
    nombre: "EN_ANALISIS con sugerencia sin revisar (anonimizacion_ok = false)",
    detalle: { estado: "EN_ANALISIS", sugerencias: [sugerencia({ anonimizacion_ok: false })] },
    esperadas: ["Resolver a mano", "Derivar a Nivel 2"],
  },
  {
    nombre: "EN_ANALISIS sin sugerencias",
    detalle: { estado: "EN_ANALISIS" },
    esperadas: ["Resolver a mano", "Derivar a Nivel 2"],
  },
  {
    nombre: "EN_ANALISIS con retorno de Nivel 2",
    detalle: { estado: "EN_ANALISIS", derivaciones: [retornoN2] },
    esperadas: ["Resolver a mano", "Derivar a Nivel 2", "Responder con lo de Nivel 2"],
  },
  {
    nombre: "EN_ANALISIS que ya tiene respuesta",
    detalle: { estado: "EN_ANALISIS", respuesta: respuestaFinal(), sugerencias: [sugerencia()] },
    esperadas: [],
  },
  {
    nombre: "REVISION_ANONIMIZACION por entrada incompleta",
    detalle: {
      estado: "REVISION_ANONIMIZACION",
      anonimizacion: { completa: false, entidades: [], cantidades: {}, motivos: ["NOMBRE_DUDOSO"] },
    },
    esperadas: ["Revisar texto anonimizado"],
  },
  {
    nombre: "REVISION_ANONIMIZACION por EX-08",
    detalle: { estado: "REVISION_ANONIMIZACION", sugerencias: [sugerencia({ anonimizacion_ok: false, texto: "Llamar a ⟦Juan Pérez⟧." })] },
    esperadas: ["Revisar datos resaltados", "Descartar sugerencia"],
  },
  {
    nombre: "DERIVADA con sugerencia GENERADA colgada",
    detalle: { estado: "DERIVADA", derivaciones: [derivacion()], sugerencias: [sugerencia()] },
    esperadas: ["Registrar retorno de Nivel 2"],
  },
  {
    nombre: "DERIVADA cuya derivación ya tiene retorno",
    detalle: { estado: "DERIVADA", derivaciones: [retornoN2] },
    esperadas: [],
  },
  {
    nombre: "RESPONDIDA con sugerencia GENERADA colgada",
    detalle: { estado: "RESPONDIDA", respuesta: respuestaFinal(), sugerencias: [sugerencia()], derivaciones: [retornoN2] },
    esperadas: ["Cerrar consulta"],
  },
  {
    nombre: "CERRADA con todo colgado",
    detalle: {
      estado: "CERRADA",
      fecha_cierre: "2026-12-03T18:30:00+00:00",
      respuesta: respuestaFinal(),
      sugerencias: [sugerencia()],
      derivaciones: [retornoN2],
    },
    esperadas: [],
  },
];

describe("T-22 QA · acciones por estado × perfil", () => {
  it.each(CASOS_ESTADO)("operador · $nombre", async ({ detalle, esperadas }) => {
    montar(detalle);
    await screen.findByRole("region", { name: "Resolución" });
    expect(presentes().sort()).toEqual([...esperadas].sort());
  });

  it.each(CASOS_ESTADO)("supervisor · $nombre: no ve ninguna acción de escritura", async ({ detalle }) => {
    montar(detalle, undefined, SESION_SUPERVISOR);
    await screen.findByRole("region", { name: "Resolución" });
    expect(presentes()).toEqual([]);
    expect(screen.queryByRole("button", { name: /Pedir|Reintentar|Resolver|Derivar|Cerrar consulta|Revisar|Usar|Corregir|Descartar/ })).toBeNull();
    expect(screen.getByText(MSJ.soloLectura)).toBeInTheDocument();
  });

  it("la sugerencia más reciente manda: si la primera está descartada no se ofrece Usar aunque haya otra GENERADA detrás", async () => {
    montar({
      estado: "EN_ANALISIS",
      sugerencias: [sugerencia({ id: "5d7e7d5e-0000-4000-8000-000000000002", estado: "DESCARTADA" }), sugerencia()],
    });
    await screen.findByRole("region", { name: "Resolución" });
    expect(boton("Usar")).toBeNull();
  });
});

/* ------------------------------------------------------------------------------------------------ */
/* 2. Casos de diálogo reutilizables                                                                  */
/* ------------------------------------------------------------------------------------------------ */

interface CasoDialogo {
  nombre: string;
  inicial: Partial<ConsultaDetalle>;
  abrir: string;
  rellenar: (user: ReturnType<typeof userEvent.setup>) => Promise<void>;
  enviar: string;
  metodo: string;
  subruta: string;
  luego: Partial<ConsultaDetalle>;
}

const SIN_RELLENAR = async () => undefined;
const EN_ANALISIS = { estado: "EN_ANALISIS" as const, version: VERSION, sugerencias: [sugerencia()] };

const CASOS_DIALOGO: CasoDialogo[] = [
  {
    nombre: "Usar",
    inicial: EN_ANALISIS,
    abrir: "Usar",
    rellenar: SIN_RELLENAR,
    enviar: "Registrar respuesta",
    metodo: "POST",
    subruta: "/respuesta",
    luego: { estado: "RESPONDIDA", version: VERSION + 1, respuesta: respuestaFinal({ origen: "ACEPTADA", marca_codigo: null, conocimiento_estado: null }) },
  },
  {
    nombre: "Corregir",
    inicial: EN_ANALISIS,
    abrir: "Corregir",
    rellenar: async () => {
      escribir(enDialogo().getByLabelText("Respuesta"), "Adjuntá el F-60 y el DNI.");
    },
    enviar: "Registrar respuesta corregida",
    metodo: "POST",
    subruta: "/respuesta",
    luego: { estado: "RESPONDIDA", version: VERSION + 1, respuesta: respuestaFinal({ origen: "CORREGIDA" }) },
  },
  {
    nombre: "Descartar",
    inicial: EN_ANALISIS,
    abrir: "Descartar sugerencia",
    rellenar: SIN_RELLENAR,
    enviar: "Descartar sugerencia",
    metodo: "PATCH",
    subruta: `/sugerencias/${SID}`,
    luego: { estado: "EN_ANALISIS", version: VERSION + 1, sugerencias: [sugerencia({ estado: "DESCARTADA" })] },
  },
  {
    nombre: "Resolver a mano",
    inicial: { estado: "PENDIENTE_SUGERENCIA", version: VERSION },
    abrir: "Resolver a mano",
    rellenar: async (user) => {
      escribir(enDialogo().getByLabelText("Respuesta"), "Reprocesar desde liquidaciones.");
      await user.selectOptions(await enDialogo().findByLabelText("Marca de resolución"), "Sin documentación");
      escribir(enDialogo().getByLabelText(/^Motivo/), "El manual no lo cubre.");
    },
    enviar: "Registrar respuesta",
    metodo: "POST",
    subruta: "/respuesta",
    luego: { estado: "RESPONDIDA", version: VERSION + 1, respuesta: respuestaFinal() },
  },
  {
    nombre: "Derivar",
    inicial: { estado: "EN_ANALISIS", version: VERSION },
    abrir: "Derivar a Nivel 2",
    rellenar: async (user) => {
      await user.selectOptions(await enDialogo().findByLabelText("Área de Nivel 2"), "Área de Sistemas");
      escribir(enDialogo().getByLabelText(/^Motivo/), "Error E-999 no documentado.");
    },
    enviar: "Derivar",
    metodo: "POST",
    subruta: "/derivaciones",
    luego: { estado: "DERIVADA", version: VERSION + 1, derivaciones: [derivacion()] },
  },
  {
    nombre: "Registrar retorno",
    inicial: { estado: "DERIVADA", version: VERSION, derivaciones: [derivacion()] },
    abrir: "Registrar retorno de Nivel 2",
    rellenar: async () => {
      escribir(enDialogo().getByLabelText("Respuesta de Nivel 2"), "Se corrigió el permiso.");
    },
    enviar: "Registrar retorno",
    metodo: "PATCH",
    subruta: `/derivaciones/${DID}`,
    luego: { estado: "EN_ANALISIS", version: VERSION + 1, derivaciones: [retornoN2] },
  },
  {
    nombre: "Responder con Nivel 2",
    inicial: { estado: "EN_ANALISIS", version: VERSION, derivaciones: [retornoN2] },
    abrir: "Responder con lo de Nivel 2",
    rellenar: SIN_RELLENAR,
    enviar: "Registrar respuesta",
    metodo: "POST",
    subruta: "/respuesta",
    luego: { estado: "RESPONDIDA", version: VERSION + 1, respuesta: respuestaFinal({ origen: "NIVEL_2", marca_codigo: "RESOLUCION_NIVEL_2" }) },
  },
  {
    nombre: "Cerrar",
    inicial: { estado: "RESPONDIDA", version: VERSION, respuesta: respuestaFinal() },
    abrir: "Cerrar consulta",
    rellenar: SIN_RELLENAR,
    enviar: "Cerrar consulta",
    metodo: "POST",
    subruta: "/cierre",
    luego: { estado: "CERRADA", version: VERSION + 1, respuesta: respuestaFinal(), fecha_cierre: "2026-12-04T10:00:00+00:00" },
  },
  {
    nombre: "Revisar entrada",
    inicial: {
      estado: "REVISION_ANONIMIZACION",
      version: VERSION,
      texto_anonimizado: "Pide el alta del grupo familiar.",
      anonimizacion: { completa: false, entidades: [], cantidades: {}, motivos: ["NOMBRE_DUDOSO"] },
    },
    abrir: "Revisar texto anonimizado",
    rellenar: async () => {
      escribir(enDialogo().getByLabelText("Texto revisado"), "Pide el alta del grupo familiar completo.");
    },
    enviar: "Guardar revisión",
    metodo: "PATCH",
    subruta: "/anonimizacion",
    luego: { estado: "EN_ANALISIS", version: VERSION + 1 },
  },
  {
    nombre: "Revisar sugerencia EX-08",
    inicial: {
      estado: "REVISION_ANONIMIZACION",
      version: VERSION,
      sugerencias: [sugerencia({ anonimizacion_ok: false, texto: "Llamar a ⟦Juan Pérez⟧ por el trámite." })],
    },
    abrir: "Revisar datos resaltados",
    rellenar: async () => {
      escribir(enDialogo().getByLabelText("Texto revisado"), "Llamar a la filial por el trámite.");
    },
    enviar: "Guardar revisión",
    metodo: "PATCH",
    subruta: `/sugerencias/${SID}/anonimizacion`,
    luego: { estado: "EN_ANALISIS", version: VERSION + 1, sugerencias: [sugerencia({ texto: "Llamar a la filial por el trámite." })] },
  },
];

/** Campos que acepta el backend en cada cuerpo (extra="forbid" en schemas.py). */
const CAMPOS_PERMITIDOS: Record<string, string[]> = {
  "POST /respuesta": ["texto", "origen", "sugerencia_id", "marca_codigo", "motivo", "confirmo_baja_confianza", "version_esperada"],
  "PATCH sugerencia": ["accion", "motivo", "version_esperada"],
  "POST /derivaciones": ["area_destino_id", "motivo", "version_esperada"],
  "PATCH derivacion": ["respuesta_nivel_2", "observacion", "version_esperada"],
  "POST /cierre": ["version_esperada"],
  "PATCH anonimizacion": ["texto_revisado", "version_esperada"],
};

function claveContrato(l: Llamada): string {
  if (l.subruta === "/respuesta") return "POST /respuesta";
  if (l.subruta === "/derivaciones") return "POST /derivaciones";
  if (l.subruta === "/cierre") return "POST /cierre";
  if (l.subruta.startsWith("/derivaciones/")) return "PATCH derivacion";
  if (l.subruta.endsWith("/anonimizacion")) return "PATCH anonimizacion";
  return "PATCH sugerencia";
}

async function abrirYRellenar(c: CasoDialogo, user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("button", { name: c.abrir }));
  await c.rellenar(user);
}

const enviarDialogo = (c: CasoDialogo) => enDialogo().getByRole("button", { name: c.enviar });

describe("T-22 QA · cuerpo enviado y version_esperada", () => {
  it.each(CASOS_DIALOGO)("$nombre: método, ruta, version_esperada y solo campos del contrato", async (c) => {
    const { user, llamadas } = montar(c.inicial, () => detalleOk(c.luego));
    await abrirYRellenar(c, user);
    await user.click(enviarDialogo(c));
    await waitFor(() => expect(llamadas).toHaveLength(1));
    const l = llamadas[0]!;
    expect(l.metodo).toBe(c.metodo);
    expect(l.subruta).toBe(c.subruta);
    expect(l.cuerpo.version_esperada).toBe(VERSION);
    const permitidos = CAMPOS_PERMITIDOS[claveContrato(l)]!;
    expect(Object.keys(l.cuerpo).filter((k) => !permitidos.includes(k))).toEqual([]);
    expect(Object.values(l.cuerpo).filter((v) => v === null)).toEqual([]);
  });

  it("las versiones se encadenan: derivar → retorno → responder con Nivel 2 → cerrar", async () => {
    const pasos: Partial<ConsultaDetalle>[] = [
      { estado: "DERIVADA", version: 8, derivaciones: [derivacion()] },
      { estado: "EN_ANALISIS", version: 9, derivaciones: [retornoN2] },
      { estado: "RESPONDIDA", version: 10, derivaciones: [retornoN2], respuesta: respuestaFinal({ origen: "NIVEL_2" }) },
      { estado: "CERRADA", version: 11, derivaciones: [retornoN2], respuesta: respuestaFinal({ origen: "NIVEL_2" }), fecha_cierre: "2026-12-04T10:00:00+00:00" },
    ];
    let i = 0;
    const { user, llamadas } = montar({ estado: "EN_ANALISIS", version: VERSION }, () => detalleOk(pasos[i++]!));

    await user.click(await screen.findByRole("button", { name: "Derivar a Nivel 2" }));
    await user.selectOptions(await enDialogo().findByLabelText("Área de Nivel 2"), "Área de Sistemas");
    escribir(enDialogo().getByLabelText(/^Motivo/), "No documentado.");
    await user.click(enDialogo().getByRole("button", { name: "Derivar" }));

    await user.click(await screen.findByRole("button", { name: "Registrar retorno de Nivel 2" }));
    escribir(enDialogo().getByLabelText("Respuesta de Nivel 2"), "Permiso corregido.");
    await user.click(enDialogo().getByRole("button", { name: "Registrar retorno" }));

    await user.click(await screen.findByRole("button", { name: "Responder con lo de Nivel 2" }));
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));

    await user.click(await screen.findByRole("button", { name: "Cerrar consulta" }));
    await user.click(enDialogo().getByRole("button", { name: "Cerrar consulta" }));
    await waitFor(() => expect(llamadas).toHaveLength(4));
    expect(llamadas.map((l) => l.cuerpo.version_esperada)).toEqual([VERSION, 8, 9, 10]);
  });

  it("Responder con Nivel 2 envía origen NIVEL_2, sin sugerencia_id ni marca (la marca es automática)", async () => {
    const { user, llamadas } = montar({ estado: "EN_ANALISIS", version: VERSION, sugerencias: [sugerencia()], derivaciones: [retornoN2] }, () =>
      detalleOk({ estado: "RESPONDIDA", respuesta: respuestaFinal() }),
    );
    await user.click(await screen.findByRole("button", { name: "Responder con lo de Nivel 2" }));
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
    await waitFor(() => expect(llamadas).toHaveLength(1));
    expect(llamadas[0]!.cuerpo).toMatchObject({ origen: "NIVEL_2", texto: "Permiso corregido." });
    expect(llamadas[0]!.cuerpo).not.toHaveProperty("sugerencia_id");
    expect(llamadas[0]!.cuerpo).not.toHaveProperty("marca_codigo");
  });

  it("con dos retornos de Nivel 2 se ofrece el más reciente", async () => {
    const viejo = derivacion({ id: "6e8f8e6f-0000-4000-8000-000000000009", fecha_retorno: "2026-12-01T10:00:00+00:00", respuesta_nivel_2: "VIEJA" });
    const nuevo = derivacion({ fecha_retorno: "2026-12-03T16:00:00+00:00", respuesta_nivel_2: "NUEVA" });
    const { user } = montar({ estado: "EN_ANALISIS", derivaciones: [nuevo, viejo] });
    await user.click(await screen.findByRole("button", { name: "Responder con lo de Nivel 2" }));
    expect(enDialogo().getByLabelText("Respuesta")).toHaveValue("NUEVA");
  });
});

/* ------------------------------------------------------------------------------------------------ */
/* 3. Doble envío, Esc y Cancelar durante el guardado                                                 */
/* ------------------------------------------------------------------------------------------------ */

describe("T-22 QA · doble envío y cierre durante el guardado", () => {
  it.each(CASOS_DIALOGO)("$nombre: un solo pedido aunque se envíe varias veces; Esc y Cancelar no cierran mientras guarda", async (c) => {
    const espera = diferido();
    const { user, llamadas } = montar(c.inicial, () => espera.promesa);
    await abrirYRellenar(c, user);

    const enviar = enviarDialogo(c);
    await user.dblClick(enviar);
    await waitFor(() => expect(llamadas).toHaveLength(1));
    // Intentos extra: submit directo del formulario (Enter) y otro clic.
    const form = dialogo().querySelector("form")!;
    fireEvent.submit(form);
    fireEvent.submit(form);
    await user.click(enviar);
    expect(enviar).toBeDisabled();
    expect(enviar).toHaveAttribute("aria-busy", "true");
    expect(form).toHaveAttribute("aria-busy", "true");

    // Esc y Cancelar durante el guardado.
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    const cancelar = enDialogo().getByRole("button", { name: "Cancelar" });
    expect(cancelar).toBeDisabled();
    await user.click(cancelar);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(llamadas).toHaveLength(1);

    espera.resolver(detalleOk(c.luego));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(llamadas).toHaveLength(1);
    expect(document.querySelector(".toast")).not.toBeNull();
  });

  it("tras un 422 el botón se rehabilita y Esc vuelve a cerrar el diálogo", async () => {
    const { user, llamadas } = montar(EN_ANALISIS, () => error(422, "DATOS_INVALIDOS", "Revisá el texto."));
    await user.click(await screen.findByRole("button", { name: "Corregir" }));
    escribir(enDialogo().getByLabelText("Respuesta"), "Otro texto.");
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta corregida" }));
    await waitFor(() => expect(llamadas).toHaveLength(1));
    await waitFor(() => expect(enDialogo().getByRole("button", { name: "Registrar respuesta corregida" })).toBeEnabled());
    expect(enDialogo().getByRole("button", { name: "Cancelar" })).toBeEnabled();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("después de un error se puede reintentar y se envía un segundo pedido (no queda bloqueado)", async () => {
    let n = 0;
    const { user, llamadas } = montar({ estado: "RESPONDIDA", version: VERSION, respuesta: respuestaFinal() }, () =>
      ++n === 1 ? error(500, "ERROR_INTERNO", "Falló.") : detalleOk({ estado: "CERRADA", version: 8, respuesta: respuestaFinal() }),
    );
    await user.click(await screen.findByRole("button", { name: "Cerrar consulta" }));
    await user.click(enDialogo().getByRole("button", { name: "Cerrar consulta" }));
    await waitFor(() => expect(enDialogo().getByRole("alert")).toBeInTheDocument());
    await user.click(enDialogo().getByRole("button", { name: "Cerrar consulta" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(llamadas).toHaveLength(2);
  });
});

/* ------------------------------------------------------------------------------------------------ */
/* 4. EX-07                                                                                           */
/* ------------------------------------------------------------------------------------------------ */

describe("T-22 QA · EX-07 baja confianza exige la casilla", () => {
  const baja = (extra: Partial<SugerenciaDetalle> = {}) =>
    ({ ...EN_ANALISIS, sugerencias: [sugerencia({ avisos: ["BAJA_CONFIANZA"], confianza: 0.3, ...extra })] }) as Partial<ConsultaDetalle>;

  it("Usar sin la casilla: no se envía nada, error junto a la casilla y foco en ella", async () => {
    const { user, llamadas } = montar(baja());
    await user.click(await screen.findByRole("button", { name: "Usar" }));
    expect(enDialogo().getByText(MSJ.ex07)).toBeInTheDocument();
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
    const casilla = enDialogo().getByRole("checkbox", { name: "Confirmo que revisé la respuesta" });
    await waitFor(() => expect(casilla).toHaveFocus());
    expect(casilla).toHaveAttribute("aria-invalid", "true");
    expect(casilla).toHaveAccessibleDescription(MSJ.confirmacionRequerida);
    expect(llamadas).toHaveLength(0);
  });

  it("Usar con la casilla: envía confirmo_baja_confianza = true", async () => {
    const { user, llamadas } = montar(baja(), () => detalleOk({ estado: "RESPONDIDA", respuesta: respuestaFinal({ marca_codigo: "CONTROL_SUPERVISOR" }) }));
    await user.click(await screen.findByRole("button", { name: "Usar" }));
    await user.click(enDialogo().getByRole("checkbox", { name: "Confirmo que revisé la respuesta" }));
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
    await waitFor(() => expect(llamadas).toHaveLength(1));
    expect(llamadas[0]!.cuerpo.confirmo_baja_confianza).toBe(true);
  });

  it("marcar y desmarcar la casilla: vuelve a exigirla (no se envía con la casilla desmarcada)", async () => {
    const { user, llamadas } = montar(baja());
    await user.click(await screen.findByRole("button", { name: "Usar" }));
    const casilla = enDialogo().getByRole("checkbox", { name: "Confirmo que revisé la respuesta" });
    await user.click(casilla);
    await user.click(casilla);
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
    expect(llamadas).toHaveLength(0);
  });

  it("requiere_confirmacion = true sin el aviso también exige la casilla", async () => {
    const { user, llamadas } = montar(baja({ avisos: [], requiere_confirmacion: true }));
    await user.click(await screen.findByRole("button", { name: "Usar" }));
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
    expect(llamadas).toHaveLength(0);
    expect(enDialogo().getByRole("checkbox")).toHaveAttribute("aria-invalid", "true");
  });

  it("Corregir sin la casilla: no se envía, error en la casilla; con la casilla envía true", async () => {
    const { user, llamadas } = montar(baja(), () => detalleOk({ estado: "RESPONDIDA", respuesta: respuestaFinal() }));
    await user.click(await screen.findByRole("button", { name: "Corregir" }));
    escribir(enDialogo().getByLabelText("Respuesta"), "Texto corregido distinto.");
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta corregida" }));
    expect(llamadas).toHaveLength(0);
    const casilla = enDialogo().getByRole("checkbox");
    await waitFor(() => expect(casilla).toHaveFocus());
    await user.click(casilla);
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta corregida" }));
    await waitFor(() => expect(llamadas).toHaveLength(1));
    expect(llamadas[0]!.cuerpo.confirmo_baja_confianza).toBe(true);
  });

  it("Corregir con el texto igual al de la sugerencia: error en el texto y no se envía", async () => {
    const { user, llamadas } = montar(EN_ANALISIS);
    await user.click(await screen.findByRole("button", { name: "Corregir" }));
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta corregida" }));
    const texto = enDialogo().getByLabelText("Respuesta");
    await waitFor(() => expect(texto).toHaveFocus());
    expect(texto).toHaveAttribute("aria-invalid", "true");
    expect(llamadas).toHaveLength(0);
  });

  it("sin baja confianza no aparece la casilla y no se manda confirmo_baja_confianza", async () => {
    const { user, llamadas } = montar(EN_ANALISIS, () => detalleOk({ estado: "RESPONDIDA", respuesta: respuestaFinal() }));
    await user.click(await screen.findByRole("button", { name: "Usar" }));
    expect(enDialogo().queryByRole("checkbox")).toBeNull();
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
    await waitFor(() => expect(llamadas).toHaveLength(1));
    expect(llamadas[0]!.cuerpo).not.toHaveProperty("confirmo_baja_confianza");
  });

  // BUG: DialogoUsar declara "confirmo_baja_confianza" y "texto" como campos, pero no renderiza esos campos si la
  // sugerencia no es de baja confianza: el error se guarda en `errores` y nunca se ve (diálogo mudo).
  it("si el backend exige la confirmación (422 CONFIRMACION_REQUERIDA) aunque la pantalla no la pidió, el error se ve", async () => {
    const { user } = montar(EN_ANALISIS, () => ({
      status: 422,
      body: { error: { codigo: "CONFIRMACION_REQUERIDA", mensaje: "Confirmá que revisaste la respuesta.", campo: "confirmo_baja_confianza" } },
    }));
    await user.click(await screen.findByRole("button", { name: "Usar" }));
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
    await waitFor(() => expect(enDialogo().getByRole("button", { name: "Registrar respuesta" })).toBeEnabled());
    // El usuario tiene que recibir alguna explicación (el diálogo no puede quedar mudo).
    expect(dialogo().textContent).toContain(MSJ.confirmacionRequerida);
  });
});

/* ------------------------------------------------------------------------------------------------ */
/* 5. EX-08: el texto marcado no se ve fuera del editor                                               */
/* ------------------------------------------------------------------------------------------------ */

const MARCADO = "Comunicate con ⟦Juan Pérez⟧ de la filial [F1].";
const EX08 = {
  estado: "REVISION_ANONIMIZACION" as const,
  version: VERSION,
  sugerencias: [sugerencia({ anonimizacion_ok: false, texto: MARCADO, confianza: 0.7 })],
};

function hojasConTexto(fragmento: string): Element[] {
  return [...document.body.querySelectorAll("*")].filter((e) => e.children.length === 0 && (e.textContent ?? "").includes(fragmento));
}

describe("T-22 QA · EX-08 no filtra el texto marcado", () => {
  it("fuera del diálogo no hay ni el nombre ni las marcas, ni botón de copiar, ni se toca el portapapeles", async () => {
    const escribirPortapapeles = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: escribirPortapapeles, readText: vi.fn() } });
    montar(EX08);
    await screen.findByRole("button", { name: "Revisar datos resaltados" });
    expect(document.body.textContent).not.toContain("Juan");
    expect(document.body.textContent).not.toContain("⟦");
    expect(document.body.innerHTML).not.toContain("Juan");
    expect(screen.queryByRole("button", { name: /Copiar/ })).toBeNull();
    expect(escribirPortapapeles).not.toHaveBeenCalled();
  });

  it("con el diálogo abierto el texto marcado solo existe dentro del <dialog>", async () => {
    const { user } = montar(EX08);
    await user.click(await screen.findByRole("button", { name: "Revisar datos resaltados" }));
    const hojas = hojasConTexto("Juan");
    expect(hojas.length).toBeGreaterThan(0);
    for (const h of hojas) expect(h.closest("dialog")).not.toBeNull();
    expect(enDialogo().getByLabelText("Texto revisado")).toHaveValue(MARCADO);
  });

  it("al cancelar, el texto marcado desaparece del DOM", async () => {
    const { user } = montar(EX08);
    await user.click(await screen.findByRole("button", { name: "Revisar datos resaltados" }));
    escribir(enDialogo().getByLabelText("Texto revisado"), "Comunicate con ⟦Otro Nombre⟧ ahora.");
    await user.click(enDialogo().getByRole("button", { name: "Cancelar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.querySelector("dialog")).toBeNull();
    expect(document.body.innerHTML).not.toContain("Juan");
    expect(document.body.innerHTML).not.toContain("Otro Nombre");
    expect(document.body.textContent).not.toContain("⟦");
  });

  it("al cerrar con Esc, tampoco queda en el DOM", async () => {
    const { user } = montar(EX08);
    await user.click(await screen.findByRole("button", { name: "Revisar datos resaltados" }));
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.body.innerHTML).not.toContain("Juan");
  });

  it("revisión con marcas sin resolver: no se envía; el mensaje de docs/08 y foco en el editor", async () => {
    const { user, llamadas } = montar(EX08);
    await user.click(await screen.findByRole("button", { name: "Revisar datos resaltados" }));
    await user.click(enDialogo().getByRole("button", { name: "Guardar revisión" }));
    const editor = enDialogo().getByLabelText("Texto revisado");
    await waitFor(() => expect(editor).toHaveFocus());
    expect(editor).toHaveAttribute("aria-invalid", "true");
    expect(dialogo().textContent).toContain(MSJ.marcasSinResolver);
    expect(llamadas).toHaveLength(0);
  });

  it("una sola marca de cierre (⟧ suelta) también bloquea el envío", async () => {
    const { user, llamadas } = montar(EX08);
    await user.click(await screen.findByRole("button", { name: "Revisar datos resaltados" }));
    escribir(enDialogo().getByLabelText("Texto revisado"), "Comunicate con la filial⟧ por el trámite.");
    await user.click(enDialogo().getByRole("button", { name: "Guardar revisión" }));
    expect(llamadas).toHaveLength(0);
    expect(dialogo().textContent).toContain(MSJ.marcasSinResolver);
  });

  it("422 ANONIMIZACION_INSEGURA: mensaje de docs/08 junto al editor, sin reflejar el texto, y el diálogo sigue abierto", async () => {
    const { user } = montar(EX08, () => ({
      status: 422,
      body: { error: { codigo: "ANONIMIZACION_INSEGURA", mensaje: "texto crudo del backend", campo: "texto_revisado" } },
    }));
    await user.click(await screen.findByRole("button", { name: "Revisar datos resaltados" }));
    escribir(enDialogo().getByLabelText("Texto revisado"), "Comunicate con Juan Pérez de la filial.");
    await user.click(enDialogo().getByRole("button", { name: "Guardar revisión" }));
    const editor = enDialogo().getByLabelText("Texto revisado");
    await waitFor(() => expect(editor).toHaveAttribute("aria-invalid", "true"));
    await waitFor(() => expect(editor).toHaveFocus());
    expect(dialogo().textContent).toContain(MSJ.anonimizacionInsegura);
    expect(dialogo().textContent).not.toContain("texto crudo del backend");
  });

  it("revisión exitosa: el nuevo detalle no deja rastro del nombre ni de las marcas", async () => {
    const { user } = montar(EX08, () =>
      detalleOk({ estado: "EN_ANALISIS", version: 8, sugerencias: [sugerencia({ texto: "Comunicate con la filial [F1]." })] }),
    );
    await user.click(await screen.findByRole("button", { name: "Revisar datos resaltados" }));
    escribir(enDialogo().getByLabelText("Texto revisado"), "Comunicate con la filial [F1].");
    await user.click(enDialogo().getByRole("button", { name: "Guardar revisión" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.body.innerHTML).not.toContain("Juan");
    expect(document.body.textContent).not.toContain("⟦");
    expect(document.querySelector("dialog")).toBeNull();
  });

  it("descartar en revisión: el texto marcado nunca se muestra y el detalle recargado ya no lo trae", async () => {
    const { user, llamadas } = montar(EX08, () =>
      detalleOk({ estado: "EN_ANALISIS", version: 8, sugerencias: [sugerencia({ estado: "DESCARTADA", texto: null, anonimizacion_ok: false })] }),
    );
    await user.click(await screen.findByRole("button", { name: "Descartar sugerencia" }));
    expect(document.body.innerHTML).not.toContain("Juan");
    await user.click(enDialogo().getByRole("button", { name: "Descartar sugerencia" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(llamadas[0]!.cuerpo).toMatchObject({ accion: "DESCARTAR", version_esperada: VERSION });
    expect(document.body.innerHTML).not.toContain("Juan");
  });

  it("409 durante la revisión (otro operador la resolvió): se cierra el diálogo y no queda el texto marcado", async () => {
    const { user, setActual } = montar(EX08, () => error(409, "TRANSICION_INVALIDA", "ya no"));
    await user.click(await screen.findByRole("button", { name: "Revisar datos resaltados" }));
    setActual(consultaDetalle({ estado: "EN_ANALISIS", version: 9, sugerencias: [sugerencia({ texto: "Texto limpio [F1]." })] }));
    escribir(enDialogo().getByLabelText("Texto revisado"), "Comunicate con la filial [F1].");
    await user.click(enDialogo().getByRole("button", { name: "Guardar revisión" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.body.innerHTML).not.toContain("Juan");
  });

  it("entrada incompleta: el editor se abre con el texto anonimizado y no se ve el texto original", async () => {
    const { user } = montar({
      estado: "REVISION_ANONIMIZACION",
      texto_original: "Mi madre Lucía Gómez no puede cargar.",
      texto_anonimizado: "Mi madre ⟦nombre⟧ no puede cargar.",
      anonimizacion: { completa: false, entidades: [], cantidades: {}, motivos: ["NOMBRE_DUDOSO"] },
    });
    await user.click(await screen.findByRole("button", { name: "Revisar texto anonimizado" }));
    expect(enDialogo().getByLabelText("Texto revisado")).not.toHaveValue("Mi madre Lucía Gómez no puede cargar.");
  });
});

/* ------------------------------------------------------------------------------------------------ */
/* 6. XSS                                                                                             */
/* ------------------------------------------------------------------------------------------------ */

const XSS = '<img src=x onerror="window.__xss=1"><script>window.__xss=2</script><b>negrita</b>';

function sinHtmlInyectado() {
  expect(document.querySelector("img[src='x']")).toBeNull();
  expect(document.querySelector("script:not([src])")).toBeNull();
  expect(document.querySelector("main b, dialog b, section b")).toBeNull();
  expect((window as unknown as { __xss?: number }).__xss).toBeUndefined();
}

describe("T-22 QA · XSS: todo texto es texto plano", () => {
  afterEach(() => {
    delete (window as unknown as { __xss?: number }).__xss;
  });

  it("respuesta final, motivo, derivaciones, retorno, observación y estado de conocimiento", async () => {
    montar({
      estado: "RESPONDIDA",
      respuesta: respuestaFinal({ texto: XSS, motivo: XSS, marca_codigo: XSS, origen: XSS as never, conocimiento_estado: XSS }),
      derivaciones: [derivacion({ motivo: XSS, fecha_retorno: "2026-12-03T16:00:00+00:00", respuesta_nivel_2: XSS, observacion: XSS })],
    });
    const r = await screen.findByRole("region", { name: "Resolución" });
    expect(r.textContent).toContain("<img src=x");
    expect(r.textContent).toContain("<b>negrita</b>");
    sinHtmlInyectado();
  });

  it("diálogo de Corregir con una sugerencia hostil", async () => {
    const { user } = montar({ ...EN_ANALISIS, sugerencias: [sugerencia({ texto: XSS })] });
    await user.click(await screen.findByRole("button", { name: "Usar" }));
    expect(dialogo().textContent).toContain("<img src=x");
    sinHtmlInyectado();
  });

  it("diálogos de retorno y de respuesta con Nivel 2 con la derivación hostil", async () => {
    const { user } = montar({ estado: "DERIVADA", derivaciones: [derivacion({ motivo: XSS })] });
    await user.click(await screen.findByRole("button", { name: "Registrar retorno de Nivel 2" }));
    expect(dialogo().textContent).toContain("<img src=x");
    sinHtmlInyectado();
  });

  it("Responder con lo de Nivel 2 con retorno hostil", async () => {
    const { user } = montar({ estado: "EN_ANALISIS", derivaciones: [derivacion({ fecha_retorno: "2026-12-03T16:00:00+00:00", respuesta_nivel_2: XSS })] });
    await user.click(await screen.findByRole("button", { name: "Responder con lo de Nivel 2" }));
    expect(enDialogo().getByLabelText("Respuesta")).toHaveValue(XSS);
    sinHtmlInyectado();
  });

  it("vista previa de la revisión EX-08 con HTML dentro de la marca", async () => {
    const { user } = montar({
      estado: "REVISION_ANONIMIZACION",
      sugerencias: [sugerencia({ anonimizacion_ok: false, texto: `Hola ⟦${XSS}⟧ y ${XSS}` })],
    });
    await user.click(await screen.findByRole("button", { name: "Revisar datos resaltados" }));
    expect(dialogo().textContent).toContain("<img src=x");
    sinHtmlInyectado();
  });

  it("un motivo hostil que el operador escribe tampoco se interpreta al volver en la respuesta", async () => {
    const { user } = montar({ estado: "PENDIENTE_SUGERENCIA", version: VERSION }, () =>
      detalleOk({ estado: "RESPONDIDA", respuesta: respuestaFinal({ texto: XSS, motivo: XSS }) }),
    );
    await user.click(await screen.findByRole("button", { name: "Resolver a mano" }));
    escribir(enDialogo().getByLabelText("Respuesta"), XSS);
    await user.selectOptions(await enDialogo().findByLabelText("Marca de resolución"), "Sin documentación");
    escribir(enDialogo().getByLabelText(/^Motivo/), XSS);
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    sinHtmlInyectado();
  });
});

/* ------------------------------------------------------------------------------------------------ */
/* 7. 409 y 422                                                                                       */
/* ------------------------------------------------------------------------------------------------ */

describe("T-22 QA · 409 y 422", () => {
  it.each(CASOS_DIALOGO)("$nombre: 409 TRANSICION_INVALIDA cierra el diálogo, avisa, recarga y deja el foco en Resolución", async (c) => {
    const { user, lecturas } = montar(c.inicial, () => error(409, "TRANSICION_INVALIDA", "La consulta no admite esta acción en su estado actual."));
    await abrirYRellenar(c, user);
    const antes = lecturas.n;
    await user.click(enviarDialogo(c));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(region("Resolución")).toHaveTextContent(MSJ.otroOperador);
    await waitFor(() => expect(lecturas.n).toBeGreaterThan(antes));
    await waitFor(() => expect(screen.getByRole("heading", { name: "Resolución" })).toHaveFocus());
    expect(document.querySelector(".toast")).toBeNull();
  });

  it("409 con otro código muestra el mensaje del backend + 'actualizamos' y recarga con el estado nuevo", async () => {
    const { user, setActual } = montar(EN_ANALISIS, () =>
      error(409, "SUGERENCIA_NO_DISPONIBLE", "La sugerencia ya no está disponible."),
    );
    await user.click(await screen.findByRole("button", { name: "Usar" }));
    setActual(consultaDetalle({ estado: "EN_ANALISIS", version: 9, sugerencias: [sugerencia({ estado: "DESCARTADA" })] }));
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(region("Resolución")).toHaveTextContent("La sugerencia ya no está disponible.");
    expect(region("Resolución")).toHaveTextContent(MSJ.recargado);
    await waitFor(() => expect(boton("Usar")).toBeNull());
  });

  it("después del 409, la acción siguiente usa la versión recargada (no la vieja)", async () => {
    let n = 0;
    const { user, llamadas, setActual } = montar({ estado: "RESPONDIDA", version: VERSION, respuesta: respuestaFinal() }, () =>
      ++n === 1 ? error(409, "CONFLICTO_CONCURRENTE", "Otro usuario modificó.") : detalleOk({ estado: "CERRADA", version: 12, respuesta: respuestaFinal() }),
    );
    await user.click(await screen.findByRole("button", { name: "Cerrar consulta" }));
    setActual(consultaDetalle({ estado: "RESPONDIDA", version: 11, respuesta: respuestaFinal() }));
    await user.click(enDialogo().getByRole("button", { name: "Cerrar consulta" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(region("Resolución")).toHaveTextContent(MSJ.otroOperador));
    await user.click(await screen.findByRole("button", { name: "Cerrar consulta" }));
    await user.click(enDialogo().getByRole("button", { name: "Cerrar consulta" }));
    await waitFor(() => expect(llamadas).toHaveLength(2));
    expect(llamadas.map((l) => l.cuerpo.version_esperada)).toEqual([VERSION, 11]);
  });

  it("422 de Resolver a mano por campo: texto, marca y motivo; el error va junto al campo y el foco también", async () => {
    const campos: [string, string, () => HTMLElement][] = [
      ["texto", "DATOS_INVALIDOS", () => enDialogo().getByLabelText("Respuesta")],
      ["marca_codigo", "MARCA_INVALIDA", () => enDialogo().getByLabelText("Marca de resolución")],
      ["motivo", "MOTIVO_OBLIGATORIO", () => enDialogo().getByLabelText(/^Motivo/)],
    ];
    for (const [campo, codigo, campoEl] of campos) {
      const { user, unmount } = montar({ estado: "PENDIENTE_SUGERENCIA", version: VERSION }, () => ({
        status: 422,
        body: { error: { codigo, mensaje: `Error en ${campo}.`, campo } },
      }));
      await user.click(await screen.findByRole("button", { name: "Resolver a mano" }));
      escribir(enDialogo().getByLabelText("Respuesta"), "Texto.");
      await user.selectOptions(await enDialogo().findByLabelText("Marca de resolución"), "Sin documentación");
      escribir(enDialogo().getByLabelText(/^Motivo/), "Motivo.");
      await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
      await waitFor(() => expect(campoEl()).toHaveAttribute("aria-invalid", "true"));
      await waitFor(() => expect(campoEl()).toHaveFocus());
      expect(campoEl()).toHaveAccessibleDescription(new RegExp(`Error en ${campo}\\.`));
      expect(enDialogo().queryByRole("alert")).toBeNull();
      unmount();
    }
  });

  it("422 con campo 'body.motivo' (prefijo de Pydantic) cae en el campo motivo", async () => {
    const { user } = montar({ estado: "EN_ANALISIS", version: VERSION }, () => ({
      status: 422,
      body: { error: { codigo: "DATOS_INVALIDOS", mensaje: "Muy largo.", campo: "body.motivo" } },
    }));
    await user.click(await screen.findByRole("button", { name: "Derivar a Nivel 2" }));
    await user.selectOptions(await enDialogo().findByLabelText("Área de Nivel 2"), "Área de Sistemas");
    escribir(enDialogo().getByLabelText(/^Motivo/), "Motivo.");
    await user.click(enDialogo().getByRole("button", { name: "Derivar" }));
    await waitFor(() => expect(enDialogo().getByLabelText(/^Motivo/)).toHaveFocus());
  });

  it("422 AREA_DESTINO_INVALIDA va al selector de área, con foco", async () => {
    const { user } = montar({ estado: "EN_ANALISIS", version: VERSION }, () => ({
      status: 422,
      body: { error: { codigo: "AREA_DESTINO_INVALIDA", mensaje: "El área no está activa.", campo: "area_destino_id" } },
    }));
    await user.click(await screen.findByRole("button", { name: "Derivar a Nivel 2" }));
    await user.selectOptions(await enDialogo().findByLabelText("Área de Nivel 2"), "Área de Sistemas");
    escribir(enDialogo().getByLabelText(/^Motivo/), "Motivo.");
    await user.click(enDialogo().getByRole("button", { name: "Derivar" }));
    const area = enDialogo().getByLabelText("Área de Nivel 2");
    await waitFor(() => expect(area).toHaveFocus());
    expect(area).toHaveAttribute("aria-invalid", "true");
  });

  it("422 sin campo (o con campo desconocido) se muestra en un aviso del diálogo, con foco, y no se pierde lo escrito", async () => {
    const { user } = montar(EN_ANALISIS, () => ({
      status: 422,
      body: { error: { codigo: "ORIGEN_INCONSISTENTE", mensaje: "El texto no es el de la sugerencia.", campo: "sugerencia_id" } },
    }));
    await user.click(await screen.findByRole("button", { name: "Corregir" }));
    escribir(enDialogo().getByLabelText("Respuesta"), "Mi texto largo escrito a mano.");
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta corregida" }));
    const alerta = await enDialogo().findByRole("alert");
    expect(alerta).toHaveTextContent("El texto no es el de la sugerencia.");
    await waitFor(() => expect(alerta).toHaveFocus());
    expect(enDialogo().getByLabelText("Respuesta")).toHaveValue("Mi texto largo escrito a mano.");
  });

  it("un 500 o corte de red muestran un mensaje en español sin trazas ni códigos crudos", async () => {
    const { user } = montar({ estado: "RESPONDIDA", version: VERSION, respuesta: respuestaFinal() }, () => ({
      status: 500,
      body: { error: { codigo: "ERROR_INTERNO", mensaje: "Traceback (most recent call last): KeyError", campo: null } },
    }));
    await user.click(await screen.findByRole("button", { name: "Cerrar consulta" }));
    await user.click(enDialogo().getByRole("button", { name: "Cerrar consulta" }));
    const alerta = await enDialogo().findByRole("alert");
    expect(alerta.textContent).not.toMatch(/ERROR_INTERNO|HTTP_\d+|undefined|\[object/);
  });

  // BUG (mismo origen): `texto` está en la lista de campos de DialogoUsar pero ese diálogo no tiene campo de texto.
  it("422 con campo 'texto' en el diálogo de Usar (que no tiene campo de texto) no deja al usuario sin explicación", async () => {
    const { user } = montar(EN_ANALISIS, () => ({
      status: 422,
      body: { error: { codigo: "ORIGEN_INCONSISTENTE", mensaje: "El texto no es el de la sugerencia.", campo: "texto" } },
    }));
    await user.click(await screen.findByRole("button", { name: "Usar" }));
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
    await waitFor(() => expect(enDialogo().getByRole("button", { name: "Registrar respuesta" })).toBeEnabled());
    expect(dialogo().textContent).toContain("El texto no es el de la sugerencia.");
  });
});

/* ------------------------------------------------------------------------------------------------ */
/* 8. Límites en code points                                                                          */
/* ------------------------------------------------------------------------------------------------ */

const EMOJI = "😀"; // 1 code point, 2 unidades UTF-16
const MAX_RESP = 10_000;
const MAX_MOT = 2_000;

describe("T-22 QA · límites en code points", () => {
  it("Resolver a mano: 10.000 emojis de respuesta y 2.000 de motivo pasan (no cuentan UTF-16)", async () => {
    const { user, llamadas } = montar({ estado: "PENDIENTE_SUGERENCIA", version: VERSION }, () => detalleOk({ estado: "RESPONDIDA", respuesta: respuestaFinal() }));
    await user.click(await screen.findByRole("button", { name: "Resolver a mano" }));
    escribir(enDialogo().getByLabelText("Respuesta"), EMOJI.repeat(MAX_RESP));
    await user.selectOptions(await enDialogo().findByLabelText("Marca de resolución"), "Sin documentación");
    escribir(enDialogo().getByLabelText(/^Motivo/), EMOJI.repeat(MAX_MOT));
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
    await waitFor(() => expect(llamadas).toHaveLength(1));
    expect([...(llamadas[0]!.cuerpo.texto as string)]).toHaveLength(MAX_RESP);
    expect([...(llamadas[0]!.cuerpo.motivo as string)]).toHaveLength(MAX_MOT);
  });

  it("Resolver a mano: 10.001 emojis de respuesta no se envían y el contador marca el exceso", async () => {
    const { user, llamadas } = montar({ estado: "PENDIENTE_SUGERENCIA", version: VERSION });
    await user.click(await screen.findByRole("button", { name: "Resolver a mano" }));
    escribir(enDialogo().getByLabelText("Respuesta"), EMOJI.repeat(MAX_RESP + 1));
    await user.selectOptions(await enDialogo().findByLabelText("Marca de resolución"), "Sin documentación");
    escribir(enDialogo().getByLabelText(/^Motivo/), "Motivo.");
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
    const texto = enDialogo().getByLabelText("Respuesta");
    await waitFor(() => expect(texto).toHaveAttribute("aria-invalid", "true"));
    await waitFor(() => expect(texto).toHaveFocus());
    expect(llamadas).toHaveLength(0);
    expect(dialogo().textContent).toMatch(/10\.001/);
  });

  it("Resolver a mano: 2.001 emojis de motivo no se envían", async () => {
    const { user, llamadas } = montar({ estado: "PENDIENTE_SUGERENCIA", version: VERSION });
    await user.click(await screen.findByRole("button", { name: "Resolver a mano" }));
    escribir(enDialogo().getByLabelText("Respuesta"), "Texto.");
    await user.selectOptions(await enDialogo().findByLabelText("Marca de resolución"), "Sin documentación");
    escribir(enDialogo().getByLabelText(/^Motivo/), EMOJI.repeat(MAX_MOT + 1));
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
    expect(llamadas).toHaveLength(0);
    expect(enDialogo().getByLabelText(/^Motivo/)).toHaveAttribute("aria-invalid", "true");
  });

  it("los espacios de los bordes no cuentan (el backend los recorta): 10.000 + espacios pasa", async () => {
    const { user, llamadas } = montar({ estado: "PENDIENTE_SUGERENCIA", version: VERSION }, () => detalleOk({ estado: "RESPONDIDA", respuesta: respuestaFinal() }));
    await user.click(await screen.findByRole("button", { name: "Resolver a mano" }));
    escribir(enDialogo().getByLabelText("Respuesta"), `   ${"a".repeat(MAX_RESP)}   \n`);
    await user.selectOptions(await enDialogo().findByLabelText("Marca de resolución"), "Sin documentación");
    escribir(enDialogo().getByLabelText(/^Motivo/), "Motivo.");
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
    await waitFor(() => expect(llamadas).toHaveLength(1));
    expect((llamadas[0]!.cuerpo.texto as string).length).toBe(MAX_RESP);
  });

  it("solo espacios en un campo obligatorio no se envía", async () => {
    const { user, llamadas } = montar({ estado: "EN_ANALISIS", version: VERSION });
    await user.click(await screen.findByRole("button", { name: "Derivar a Nivel 2" }));
    await user.selectOptions(await enDialogo().findByLabelText("Área de Nivel 2"), "Área de Sistemas");
    escribir(enDialogo().getByLabelText(/^Motivo/), "   \n  ");
    await user.click(enDialogo().getByRole("button", { name: "Derivar" }));
    expect(llamadas).toHaveLength(0);
    expect(enDialogo().getByLabelText(/^Motivo/)).toHaveAttribute("aria-invalid", "true");
  });

  it("Derivar sin elegir el área: error y foco en el selector", async () => {
    const { user, llamadas } = montar({ estado: "EN_ANALISIS", version: VERSION });
    await user.click(await screen.findByRole("button", { name: "Derivar a Nivel 2" }));
    escribir(enDialogo().getByLabelText(/^Motivo/), "Motivo.");
    await user.click(enDialogo().getByRole("button", { name: "Derivar" }));
    await waitFor(() => expect(enDialogo().getByLabelText("Área de Nivel 2")).toHaveFocus());
    expect(llamadas).toHaveLength(0);
  });

  it("Retorno de Nivel 2: 10.001 de respuesta y 2.001 de observación se rechazan; 10.000 / 2.000 pasan", async () => {
    const { user, llamadas } = montar({ estado: "DERIVADA", version: VERSION, derivaciones: [derivacion()] }, () =>
      detalleOk({ estado: "EN_ANALISIS", version: 8, derivaciones: [retornoN2] }),
    );
    await user.click(await screen.findByRole("button", { name: "Registrar retorno de Nivel 2" }));
    escribir(enDialogo().getByLabelText("Respuesta de Nivel 2"), EMOJI.repeat(MAX_RESP + 1));
    await user.click(enDialogo().getByRole("button", { name: "Registrar retorno" }));
    expect(llamadas).toHaveLength(0);
    escribir(enDialogo().getByLabelText("Respuesta de Nivel 2"), EMOJI.repeat(MAX_RESP));
    escribir(enDialogo().getByLabelText(/^Observación/), EMOJI.repeat(MAX_MOT + 1));
    await user.click(enDialogo().getByRole("button", { name: "Registrar retorno" }));
    expect(llamadas).toHaveLength(0);
    escribir(enDialogo().getByLabelText(/^Observación/), EMOJI.repeat(MAX_MOT));
    await user.click(enDialogo().getByRole("button", { name: "Registrar retorno" }));
    await waitFor(() => expect(llamadas).toHaveLength(1));
  });

  it("Descartar: motivo de 2.001 emojis se rechaza", async () => {
    const { user, llamadas } = montar(EN_ANALISIS);
    await user.click(await screen.findByRole("button", { name: "Descartar sugerencia" }));
    escribir(enDialogo().getByLabelText(/^Motivo/), EMOJI.repeat(MAX_MOT + 1));
    await user.click(enDialogo().getByRole("button", { name: "Descartar sugerencia" }));
    expect(llamadas).toHaveLength(0);
  });

  it("Revisión: 10.001 emojis se rechazan", async () => {
    const { user, llamadas } = montar({
      estado: "REVISION_ANONIMIZACION",
      anonimizacion: { completa: false, entidades: [], cantidades: {}, motivos: [] },
    });
    await user.click(await screen.findByRole("button", { name: "Revisar texto anonimizado" }));
    escribir(enDialogo().getByLabelText("Texto revisado"), EMOJI.repeat(MAX_RESP + 1));
    await user.click(enDialogo().getByRole("button", { name: "Guardar revisión" }));
    expect(llamadas).toHaveLength(0);
  });

  it("Corregir: un texto de solo espacios se rechaza como vacío", async () => {
    const { user, llamadas } = montar(EN_ANALISIS);
    await user.click(await screen.findByRole("button", { name: "Corregir" }));
    escribir(enDialogo().getByLabelText("Respuesta"), "    ");
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta corregida" }));
    expect(llamadas).toHaveLength(0);
    expect(dialogo().textContent).toContain(MSJ.obligatorio.texto);
  });
});

/* ------------------------------------------------------------------------------------------------ */
/* 9. 401 en medio de un diálogo                                                                      */
/* ------------------------------------------------------------------------------------------------ */

describe("T-22 QA · sesión vencida en medio de un diálogo", () => {
  it("un 401 al enviar saca al usuario a /ingreso, sin diálogo ni toast ni texto del borrador", async () => {
    const { user, router } = montar({ estado: "PENDIENTE_SUGERENCIA", version: VERSION }, () => error(401, "NO_AUTENTICADO", "Tu sesión terminó."));
    await user.click(await screen.findByRole("button", { name: "Resolver a mano" }));
    escribir(enDialogo().getByLabelText("Respuesta"), "BORRADOR-CONFIDENCIAL");
    await user.selectOptions(await enDialogo().findByLabelText("Marca de resolución"), "Sin documentación");
    escribir(enDialogo().getByLabelText(/^Motivo/), "Motivo.");
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
    await waitFor(() => expect(ubicacion(router)).toMatch(/^\/ingreso/));
    expect(document.querySelector("dialog")).toBeNull();
    expect(document.querySelector(".toast")).toBeNull();
    expect(document.body.textContent).not.toContain("BORRADOR-CONFIDENCIAL");
    expect(document.body.textContent).not.toContain("Respuesta registrada");
  });
});

/* ------------------------------------------------------------------------------------------------ */
/* 10. Foco y modalidad                                                                               */
/* ------------------------------------------------------------------------------------------------ */

describe("T-22 QA · foco atrapado y devuelto", () => {
  let showModal: ReturnType<typeof vi.spyOn>;
  beforeEach(() => {
    showModal = vi.spyOn(HTMLDialogElement.prototype, "showModal");
  });
  afterEach(() => showModal.mockRestore());

  it.each(CASOS_DIALOGO)("$nombre: se abre como modal, el foco entra y vuelve al botón que lo abrió al cancelar", async (c) => {
    const { user } = montar(c.inicial);
    const opener = await screen.findByRole("button", { name: c.abrir });
    await user.click(opener);
    expect(showModal).toHaveBeenCalledTimes(1);
    expect(dialogo()).toHaveAttribute("aria-labelledby");
    // Derivar: ver el test de abajo (el foco inicial se pierde mientras carga el catálogo).
    if (c.nombre !== "Derivar") expect(dialogo().contains(document.activeElement)).toBe(true);
    // El primer Tab no se escapa del diálogo (el aislamiento real lo da showModal en el navegador).
    expect(dialogo().querySelectorAll("button, textarea, select, input").length).toBeGreaterThan(0);
    await user.click(enDialogo().getByRole("button", { name: "Cancelar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(opener).toHaveFocus();
  });

  it.each(CASOS_DIALOGO)("$nombre: Esc devuelve el foco al botón que lo abrió", async (c) => {
    const { user } = montar(c.inicial);
    const opener = await screen.findByRole("button", { name: c.abrir });
    await user.click(opener);
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(opener).toHaveFocus();
  });

  // BUG: el foco inicial de Derivar es el <select> de área, deshabilitado mientras carga el catálogo
  // (useCatalogo arranca en "cargando"); `focus()` sobre un elemento deshabilitado no hace nada y el efecto
  // de Dialogo corre una sola vez. En jsdom el foco queda fuera del diálogo.
  it("Derivar: el foco inicial entra al diálogo aunque el catálogo de áreas todavía esté cargando", async () => {
    const c = CASOS_DIALOGO.find((x) => x.nombre === "Derivar")!;
    const { user } = montar(c.inicial);
    await user.click(await screen.findByRole("button", { name: c.abrir }));
    expect(dialogo().contains(document.activeElement)).toBe(true);
  });

  it("los diálogos destructivos o irreversibles (Descartar, Cerrar) arrancan con el foco en Cancelar", async () => {
    for (const c of CASOS_DIALOGO.filter((x) => ["Descartar", "Cerrar", "Usar"].includes(x.nombre))) {
      const { user, unmount } = montar(c.inicial);
      await user.click(await screen.findByRole("button", { name: c.abrir }));
      expect(screen.getByRole("button", { name: "Cancelar" })).toHaveFocus();
      unmount();
    }
  });

  it("al terminar con éxito el foco va al título de Resolución (no se pierde en <body>) y el toast avisa en una región viva", async () => {
    const c = CASOS_DIALOGO.find((x) => x.nombre === "Usar")!;
    const { user } = montar(c.inicial, () => detalleOk(c.luego));
    await user.click(await screen.findByRole("button", { name: "Usar" }));
    await user.click(enDialogo().getByRole("button", { name: "Registrar respuesta" }));
    await waitFor(() => expect(screen.getByRole("heading", { name: "Resolución" })).toHaveFocus());
    const toast = document.querySelector(".toast-region") as HTMLElement;
    expect(toast).toHaveAttribute("role", "status");
    expect(toast).toHaveAttribute("aria-live", "polite");
    expect(toast).toHaveTextContent(MSJ.exito.usar);
    expect(document.activeElement).not.toBe(document.body);
  });

  it("el toast se cierra con su botón", async () => {
    const c = CASOS_DIALOGO.find((x) => x.nombre === "Cerrar")!;
    const { user } = montar(c.inicial, () => detalleOk(c.luego));
    await user.click(await screen.findByRole("button", { name: "Cerrar consulta" }));
    await user.click(enDialogo().getByRole("button", { name: "Cerrar consulta" }));
    await user.click(await screen.findByRole("button", { name: "Cerrar aviso" }));
    expect(document.querySelector(".toast")).toBeNull();
  });
});

describe("T-22 QA · Toast se va solo a los 8 s", () => {
  it("desaparece pasados 8 segundos", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const c = CASOS_DIALOGO.find((x) => x.nombre === "Cerrar")!;
      const { user } = montar(c.inicial, () => detalleOk(c.luego));
      await user.click(await screen.findByRole("button", { name: "Cerrar consulta" }));
      await user.click(enDialogo().getByRole("button", { name: "Cerrar consulta" }));
      await waitFor(() => expect(document.querySelector(".toast")).not.toBeNull());
      await vi.advanceTimersByTimeAsync(8100);
      expect(document.querySelector(".toast")).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });
});

/* ------------------------------------------------------------------------------------------------ */
/* 11. axe                                                                                            */
/* ------------------------------------------------------------------------------------------------ */

describe("T-22 QA · accesibilidad (axe)", () => {
  it.each(CASOS_DIALOGO)("$nombre: el diálogo abierto no tiene violaciones", async (c) => {
    const { user } = montar(c.inicial);
    await user.click(await screen.findByRole("button", { name: c.abrir }));
    await sinViolacionesAxe(document.body);
  });

  it.each(CASOS_DIALOGO)("$nombre: el diálogo con error de validación no tiene violaciones", async (c) => {
    const { user } = montar(c.inicial, () => error(422, "DATOS_INVALIDOS", "Revisá este campo."));
    await user.click(await screen.findByRole("button", { name: c.abrir }));
    await user.click(enviarDialogo(c));
    await sinViolacionesAxe(document.body);
  });

  it.each(CASOS_ESTADO)("pantalla en estado $nombre no tiene violaciones", async ({ detalle }) => {
    const { container } = montar(detalle);
    await screen.findByRole("region", { name: "Resolución" });
    await sinViolacionesAxe(container);
  });

  it("detalle CERRADA con derivación y respuesta, como supervisor, sin violaciones", async () => {
    const { container } = montar(
      { estado: "CERRADA", fecha_cierre: "2026-12-04T10:00:00+00:00", respuesta: respuestaFinal(), derivaciones: [retornoN2] },
      undefined,
      SESION_SUPERVISOR,
    );
    await screen.findByRole("region", { name: "Resolución" });
    await sinViolacionesAxe(container);
  });

  it("toast de éxito visible sin violaciones", async () => {
    const c = CASOS_DIALOGO.find((x) => x.nombre === "Cerrar")!;
    const { user, container } = montar(c.inicial, () => detalleOk(c.luego));
    await user.click(await screen.findByRole("button", { name: "Cerrar consulta" }));
    await user.click(enDialogo().getByRole("button", { name: "Cerrar consulta" }));
    await waitFor(() => expect(document.querySelector(".toast")).not.toBeNull());
    await sinViolacionesAxe(container);
  });
});

/* ------------------------------------------------------------------------------------------------ */
/* 12. El mock respeta la máquina de estados                                                          */
/* ------------------------------------------------------------------------------------------------ */

const ID_MOCK = (n: number) => `0c5e2f10-0000-4000-8000-00000000${String(n).padStart(4, "0")}`;
const ESTADO_A_NUMERO: Partial<Record<EstadoConsulta, number>> = {
  ABIERTA: 1025,
  EN_ANALISIS: 1024,
  PENDIENTE_SUGERENCIA: 1023,
  REVISION_ANONIMIZACION: 1022,
  CERRADA: 1021,
  DERIVADA: 1018,
};
const SID_FALSO = "5d7e7d5e-0000-4000-8000-0000000000ff";

async function codigoDe(promesa: Promise<unknown>): Promise<string> {
  try {
    await promesa;
    return "OK";
  } catch (e) {
    return e instanceof ErrorApi ? `${e.status} ${e.codigo}` : `otro: ${String(e)}`;
  }
}

/** Cada acción con los estados que docs/05 admite; fuera de ellos debe ser 409 TRANSICION_INVALIDA. */
const ACCIONES_MOCK: { nombre: string; estados: EstadoConsulta[]; ejecutar: (id: string, v: number) => Promise<unknown> }[] = [
  {
    nombre: "ACEPTAR sugerencia",
    estados: ["EN_ANALISIS"],
    ejecutar: (id, v) => accionSugerenciaMock(id, SID_FALSO, { accion: "ACEPTAR", version_esperada: v }),
  },
  {
    nombre: "DESCARTAR sugerencia",
    estados: ["EN_ANALISIS", "PENDIENTE_SUGERENCIA", "REVISION_ANONIMIZACION"],
    ejecutar: (id, v) => accionSugerenciaMock(id, SID_FALSO, { accion: "DESCARTAR", version_esperada: v }),
  },
  {
    nombre: "revisar sugerencia EX-08",
    estados: ["REVISION_ANONIMIZACION"],
    ejecutar: (id, v) => revisarSugerenciaMock(id, SID_FALSO, { texto_revisado: "Texto limpio.", version_esperada: v }),
  },
  {
    nombre: "revisar entrada",
    estados: ["REVISION_ANONIMIZACION"],
    ejecutar: (id, v) => revisarEntradaMock(id, { texto_revisado: "Texto limpio.", version_esperada: v }),
  },
  {
    nombre: "derivar",
    estados: ["EN_ANALISIS", "PENDIENTE_SUGERENCIA"],
    ejecutar: (id, v) => derivarConsultaMock(id, { area_destino_id: 31, motivo: "Motivo.", version_esperada: v }),
  },
  {
    nombre: "retorno de Nivel 2",
    estados: ["DERIVADA"],
    ejecutar: (id, v) => registrarRetornoMock(id, "6e8f8e6f-0000-4000-8000-0000000000ff", { respuesta_nivel_2: "Listo.", version_esperada: v }),
  },
  {
    nombre: "respuesta MANUAL",
    estados: ["EN_ANALISIS", "PENDIENTE_SUGERENCIA"],
    ejecutar: (id, v) =>
      registrarRespuestaMock(id, { texto: "Texto.", origen: "MANUAL", marca_codigo: "RESOLUCION_MANUAL", motivo: "Motivo.", version_esperada: v }),
  },
  {
    nombre: "respuesta ACEPTADA",
    estados: ["EN_ANALISIS"],
    ejecutar: (id, v) => registrarRespuestaMock(id, { texto: "Texto.", origen: "ACEPTADA", sugerencia_id: SID_FALSO, version_esperada: v }),
  },
  {
    nombre: "respuesta CORREGIDA",
    estados: ["EN_ANALISIS"],
    ejecutar: (id, v) => registrarRespuestaMock(id, { texto: "Texto.", origen: "CORREGIDA", sugerencia_id: SID_FALSO, version_esperada: v }),
  },
  {
    nombre: "respuesta NIVEL_2",
    estados: ["EN_ANALISIS"],
    ejecutar: (id, v) => registrarRespuestaMock(id, { texto: "Texto.", origen: "NIVEL_2", version_esperada: v }),
  },
  { nombre: "cerrar", estados: ["RESPONDIDA"], ejecutar: (id, v) => cerrarConsultaMock(id, { version_esperada: v }) },
];

const ESTADOS_PROBADOS: EstadoConsulta[] = ["ABIERTA", "EN_ANALISIS", "PENDIENTE_SUGERENCIA", "REVISION_ANONIMIZACION", "DERIVADA", "RESPONDIDA", "CERRADA"];

async function prepararEstado(estado: EstadoConsulta): Promise<{ id: string; version: number }> {
  if (estado === "RESPONDIDA") {
    const id = ID_MOCK(1024);
    const c = await obtenerConsultaMock(id);
    await registrarRespuestaMock(id, { texto: "Listo.", origen: "MANUAL", marca_codigo: "RESOLUCION_MANUAL", motivo: "Motivo.", version_esperada: c.version });
    const r = await obtenerConsultaMock(id);
    expect(r.estado).toBe("RESPONDIDA");
    return { id, version: r.version };
  }
  const id = ID_MOCK(ESTADO_A_NUMERO[estado]!);
  const c = await obtenerConsultaMock(id);
  expect(c.estado).toBe(estado);
  return { id, version: c.version };
}

describe("T-22 QA · el mock respeta la máquina de estados de docs/04 y docs/05", () => {
  beforeEach(() => reiniciarConsultasMock());

  for (const accion of ACCIONES_MOCK) {
    for (const estado of ESTADOS_PROBADOS) {
      const admitido = accion.estados.includes(estado);
      it(`${accion.nombre} desde ${estado}: ${admitido ? "no es TRANSICION_INVALIDA" : "409 TRANSICION_INVALIDA"}`, async () => {
        const { id, version } = await prepararEstado(estado);
        const antes = await obtenerConsultaMock(id);
        const resultado = await codigoDe(accion.ejecutar(id, version));
        if (admitido) {
          expect(resultado).not.toBe("409 TRANSICION_INVALIDA");
        } else {
          expect(resultado).toBe("409 TRANSICION_INVALIDA");
          // Un rechazo no cambia nada.
          expect(await obtenerConsultaMock(id)).toEqual(antes);
        }
      });
    }
  }

  it("version_esperada vieja → 409 CONFLICTO_CONCURRENTE en cada acción admitida, sin cambios", async () => {
    for (const accion of ACCIONES_MOCK) {
      reiniciarConsultasMock();
      const estado = accion.estados[0]!;
      const { id, version } = await prepararEstado(estado);
      const antes = await obtenerConsultaMock(id);
      expect(await codigoDe(accion.ejecutar(id, version + 5))).toBe("409 CONFLICTO_CONCURRENTE");
      expect(await obtenerConsultaMock(id)).toEqual(antes);
    }
  });

  it("transiciones válidas: cada acción deja el estado y la versión que corresponden", async () => {
    const id = ID_MOCK(1024);
    let c = await obtenerConsultaMock(id);
    const sid = c.sugerencias[0]!.id;
    await registrarRespuestaMock(id, { texto: c.sugerencias[0]!.texto!, origen: "ACEPTADA", sugerencia_id: sid, version_esperada: c.version });
    const r = await obtenerConsultaMock(id);
    expect(r.estado).toBe("RESPONDIDA");
    expect(r.version).toBe(c.version + 1);
    expect(r.sugerencias[0]!.estado).toBe("ACEPTADA");
    expect(r.respuesta?.conocimiento_estado ?? null).toBeNull(); // ACEPTADA no propone conocimiento
    await cerrarConsultaMock(id, { version_esperada: r.version });
    c = await obtenerConsultaMock(id);
    expect(c.estado).toBe("CERRADA");
    expect(c.fecha_cierre).not.toBeNull();
    // Y ya no hay vuelta atrás.
    expect(await codigoDe(cerrarConsultaMock(id, { version_esperada: c.version }))).toBe("409 TRANSICION_INVALIDA");
    expect(await codigoDe(derivarConsultaMock(id, { area_destino_id: 31, motivo: "x", version_esperada: c.version }))).toBe("409 TRANSICION_INVALIDA");
  });

  it("una consulta no admite dos respuestas finales ni cerrarse sin respuesta", async () => {
    const id = ID_MOCK(1024);
    const c = await obtenerConsultaMock(id);
    expect(await codigoDe(cerrarConsultaMock(id, { version_esperada: c.version }))).toBe("409 TRANSICION_INVALIDA");
    await registrarRespuestaMock(id, { texto: "Uno.", origen: "MANUAL", marca_codigo: "RESOLUCION_MANUAL", motivo: "m", version_esperada: c.version });
    const r = await obtenerConsultaMock(id);
    expect(await codigoDe(registrarRespuestaMock(id, { texto: "Dos.", origen: "MANUAL", marca_codigo: "RESOLUCION_MANUAL", motivo: "m", version_esperada: r.version }))).toBe(
      "409 TRANSICION_INVALIDA",
    );
  });

  it("el mock devuelve copias: mutar el resultado no altera el almacén", async () => {
    const id = ID_MOCK(1024);
    const c = await obtenerConsultaMock(id);
    const devuelto = await derivarConsultaMock(id, { area_destino_id: 31, motivo: "Motivo.", version_esperada: c.version });
    devuelto.estado = "CERRADA";
    devuelto.derivaciones.length = 0;
    const real = await obtenerConsultaMock(id);
    expect(real.estado).toBe("DERIVADA");
    expect(real.derivaciones).toHaveLength(1);
  });

  it("descartar en REVISION_ANONIMIZACION borra el texto marcado del almacén", async () => {
    const id = ID_MOCK(1020);
    const c = await obtenerConsultaMock(id);
    expect(c.sugerencias[0]!.texto).toContain("⟦");
    const r = await accionSugerenciaMock(id, c.sugerencias[0]!.id, { accion: "DESCARTAR", version_esperada: c.version });
    expect(r.estado).toBe("EN_ANALISIS");
    expect(JSON.stringify(await obtenerConsultaMock(id))).not.toContain("Juan");
  });

  it("revisión de la entrada: no se puede revisar una consulta EX-08 por la ruta de la entrada, ni al revés", async () => {
    const entrada = await obtenerConsultaMock(ID_MOCK(1022));
    const ex08 = await obtenerConsultaMock(ID_MOCK(1020));
    expect(await codigoDe(revisarEntradaMock(ID_MOCK(1020), { texto_revisado: "Texto limpio.", version_esperada: ex08.version }))).toBe("409 TRANSICION_INVALIDA");
    expect(
      await codigoDe(revisarSugerenciaMock(ID_MOCK(1022), ex08.sugerencias[0]!.id, { texto_revisado: "Texto limpio.", version_esperada: entrada.version })),
    ).toMatch(/^404|^409/);
  });

  it("Responder con NIVEL_2 sin retorno registrado → 422 ORIGEN_INCONSISTENTE", async () => {
    const id = ID_MOCK(1024);
    const c = await obtenerConsultaMock(id);
    expect(await codigoDe(registrarRespuestaMock(id, { texto: "x", origen: "NIVEL_2", version_esperada: c.version }))).toBe("422 ORIGEN_INCONSISTENTE");
  });

  it("MANUAL sin motivo o con marca de otro origen → 422", async () => {
    const id = ID_MOCK(1023);
    const c = await obtenerConsultaMock(id);
    expect(await codigoDe(registrarRespuestaMock(id, { texto: "x", origen: "MANUAL", marca_codigo: "RESOLUCION_MANUAL", version_esperada: c.version }))).toBe(
      "422 MOTIVO_OBLIGATORIO",
    );
    expect(
      await codigoDe(registrarRespuestaMock(id, { texto: "x", origen: "MANUAL", marca_codigo: "RESOLUCION_NIVEL_2", motivo: "m", version_esperada: c.version })),
    ).toBe("422 MARCA_INVALIDA");
  });

  // docs/05: "`marca_codigo` ... si se manda, debe coincidir con la que corresponde (si no, 422 `MARCA_INVALIDA`)".
  it("ACEPTADA con una marca que no corresponde → 422 MARCA_INVALIDA (el mock la ignora)", async () => {
    const id = ID_MOCK(1024);
    const c = await obtenerConsultaMock(id);
    const s = c.sugerencias[0]!;
    expect(
      await codigoDe(registrarRespuestaMock(id, { texto: s.texto!, origen: "ACEPTADA", sugerencia_id: s.id, marca_codigo: "SIN_DOCUMENTACION", version_esperada: c.version })),
    ).toBe("422 MARCA_INVALIDA");
  });

  // docs/05 tabla de origen: MANUAL → `sugerencia_id` "No se admite".
  it("MANUAL con sugerencia_id → 422 ORIGEN_INCONSISTENTE (el mock lo ignora)", async () => {
    const id = ID_MOCK(1024);
    const c = await obtenerConsultaMock(id);
    expect(
      await codigoDe(
        registrarRespuestaMock(id, {
          texto: "x",
          origen: "MANUAL",
          marca_codigo: "RESOLUCION_MANUAL",
          motivo: "m",
          sugerencia_id: c.sugerencias[0]!.id,
          version_esperada: c.version,
        }),
      ),
    ).toBe("422 ORIGEN_INCONSISTENTE");
  });
});
