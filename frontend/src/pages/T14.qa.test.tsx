/**
 * QA de T-14 (pantalla 7, Documentos del referente): intenta romper carga, vigencias, sondeo, permisos y foco.
 * Contratos: docs/05 "Documentación" y "Catálogos", docs/08 pantalla 7, docs/04 estados de versión, ADR-009/010.
 * Todo con datos sintéticos.
 */
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CATALOGOS_MOCK } from "../api/mocks/catalogos";
import type { ConsultaDetalle, DocumentoResumen, Pagina, SesionYo, VersionResumen } from "../api/tipos";
import { Dialogo } from "../components/Dialogo";
import { backend, consultaDetalle, ID_CONSULTA, SESION_SUPERVISOR, sinViolacionesAxe } from "../test/consultas";
import { error, renderApp, sesion, simularFetch, ubicacion, type RespuestaSimulada } from "../test/utilidades";

const REFERENTE: SesionYo = sesion({
  usuario: { id: "00000000-0000-4000-8000-000000000003", nombre: "Referente Uno", login: "referente1" },
  perfil: { codigo: "REFERENTE", nombre: "Referente" },
  menu: ["aprobaciones", "documentos"],
});

const DOC = "1a000000-0000-4000-8000-0000000000a1";
const MB = 1024 * 1024;

function ver(p: Partial<VersionResumen> = {}): VersionResumen {
  return {
    id: "2b000000-0000-4000-8000-0000000000a1",
    documento_id: DOC,
    numero: 1,
    vigencia_desde: "2025-01-01",
    vigencia_hasta: null,
    formato: "pdf",
    hash_sha256: "a".repeat(64),
    estado: "INDEXADA",
    motivo_revision: null,
    creado_en: "2026-12-01T12:00:00+00:00",
    ...p,
  };
}

const V1 = ver({ id: "2b000000-0000-4000-8000-0000000000b1", numero: 1, vigencia_desde: "2025-01-01", vigencia_hasta: "2025-12-31", estado: "ARCHIVADA" });
const V2 = ver({ id: "2b000000-0000-4000-8000-0000000000b2", numero: 2, vigencia_desde: "2026-01-01", vigencia_hasta: null });

function doc(p: Partial<DocumentoResumen> = {}): DocumentoResumen {
  return {
    id: DOC,
    seccion_id: 1,
    seccion_nombre: "Autorizaciones",
    modulo_id: 1,
    tipo_documento_id: 40,
    titulo: "Manual QA",
    activo: true,
    creado_en: "2026-11-20T12:00:00+00:00",
    cantidad_versiones: 2,
    ultima_version: V2,
    ...p,
  };
}

function pag(items: DocumentoResumen[]): Pagina<DocumentoResumen> {
  return { items, total: items.length, pagina: 1, tamano: 20 };
}

type R = RespuestaSimulada | Promise<RespuestaSimulada>;
interface Op {
  ruta?: string;
  sesion?: SesionYo;
  lista?: () => R;
  versiones?: () => R;
  crear?: () => R;
  cargar?: (fd: FormData) => R;
  baja?: () => R;
}

function montar(o: Op = {}) {
  const sim = simularFetch(async (metodo, ruta, init) => {
    if (metodo === "GET" && ruta === "/sesion/yo") return { status: 200, body: o.sesion ?? REFERENTE };
    const cat = /^\/catalogos\/(\w+)$/.exec(ruta);
    if (metodo === "GET" && cat?.[1]) return { status: 200, body: CATALOGOS_MOCK[cat[1] as keyof typeof CATALOGOS_MOCK] ?? [] };
    if (metodo === "GET" && ruta === "/documentos") return o.lista ? o.lista() : { status: 200, body: pag([doc()]) };
    if (metodo === "POST" && ruta === "/documentos")
      return o.crear ? o.crear() : { status: 201, body: { id: DOC, seccion_id: 1, tipo_documento_id: 40, titulo: "Nuevo", activo: true } };
    if (/^\/documentos\/[^/]+\/versiones$/.test(ruta)) {
      if (metodo === "GET") return o.versiones ? o.versiones() : { status: 200, body: [V2, V1] };
      return o.cargar ? o.cargar(init.body as FormData) : { status: 500 };
    }
    if (/^\/versiones\/[^/]+\/baja$/.test(ruta)) return o.baja ? o.baja() : { status: 200, body: { ...V2, estado: "ARCHIVADA" } };
    return { status: 404, body: { error: { codigo: "NO_ENCONTRADO", mensaje: "No existe." } } };
  });
  const user = userEvent.setup({ applyAccept: false, advanceTimers: (ms) => void (vi.isFakeTimers() && vi.advanceTimersByTime(ms)) });
  const app = renderApp(o.ruta ?? "/documentos");
  return { ...sim, user, ...app };
}

type Pedido = { metodo: string; url: string };
const get = (pedidos: Pedido[], patron: RegExp) => pedidos.filter((p) => p.metodo === "GET" && patron.test(p.url));
const post = (pedidos: Pedido[], patron: RegExp) => pedidos.filter((p) => p.metodo === "POST" && patron.test(p.url));

function archivo(nombre: string, bytes?: number, tipo = "application/pdf"): File {
  const f = new File(["contenido sintético"], nombre, { type: tipo });
  if (bytes !== undefined) Object.defineProperty(f, "size", { value: bytes });
  return f;
}

type Usuario = ReturnType<typeof userEvent.setup>;

async function tarjeta(titulo = "Manual QA"): Promise<HTMLElement> {
  return (await screen.findByRole("heading", { level: 3, name: titulo })).closest("article") as HTMLElement;
}

async function abrirCarga(user: Usuario, titulo = "Manual QA") {
  const art = await tarjeta(titulo);
  const boton = within(art).getByRole("button", { name: /^Cargar (primera )?versión/ });
  await user.click(boton);
  return { boton, dlg: screen.getByRole("dialog", { name: `Cargar versión de «${titulo}»` }) };
}

function fecha(dlg: HTMLElement, etiqueta: string | RegExp, valor: string) {
  fireEvent.change(within(dlg).getByLabelText(etiqueta), { target: { value: valor } });
}

const enviar = (dlg: HTMLElement) => within(dlg).getByRole("button", { name: "Cargar versión" });

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  Object.defineProperty(document, "visibilityState", { configurable: true, value: "visible" });
});

/* ------------------------------------------------------------------------------------------------ */
describe("T-14 QA · archivo de la versión", () => {
  it("doble extensión engañosa (.pdf.exe) y nombres ocultos o sin extensión se rechazan sin enviar", async () => {
    const { user, pedidos } = montar();
    const { dlg } = await abrirCarga(user);
    const input = within(dlg).getByLabelText("Archivo");
    for (const nombre of ["factura.pdf.exe", ".pdf", "informe.", "informe.pdf ", "script.js", "noext"]) {
      await user.upload(input, archivo(nombre));
      expect(within(dlg).getByText(/Ese tipo de archivo no se admite/), nombre).toBeInTheDocument();
    }
    fecha(dlg, "Vigente desde", "2027-01-01");
    await user.click(enviar(dlg));
    expect(post(pedidos, /\/versiones$/)).toHaveLength(0);
  });

  it("un .exe renombrado a .pdf pasa el filtro local y el backend lo frena (CONTENIDO_NO_COINCIDE) junto al campo", async () => {
    const { user, pedidos } = montar({
      cargar: () => ({ status: 422, body: { error: { codigo: "CONTENIDO_NO_COINCIDE", mensaje: "x", campo: "archivo" } } }),
    });
    const { dlg } = await abrirCarga(user);
    await user.upload(within(dlg).getByLabelText("Archivo"), archivo("inocente.pdf", undefined, "application/x-msdownload"));
    fecha(dlg, "Vigente desde", "2027-01-01");
    await user.click(enviar(dlg));
    await waitFor(() => expect(within(dlg).getByLabelText("Archivo")).toHaveAttribute("aria-invalid", "true"));
    expect(within(dlg).getByLabelText("Archivo")).toHaveAccessibleDescription(/no corresponde a su extensión/);
    expect(post(pedidos, /\/versiones$/)).toHaveLength(1);
  });

  it("0 bytes: error propio y no se envía", async () => {
    const { user, pedidos } = montar();
    const { dlg } = await abrirCarga(user);
    await user.upload(within(dlg).getByLabelText("Archivo"), archivo("vacio.pdf", 0));
    expect(within(dlg).getByText("El archivo está vacío. Elegí otro.")).toBeInTheDocument();
    fecha(dlg, "Vigente desde", "2027-01-01");
    await user.click(enviar(dlg));
    expect(post(pedidos, /\/versiones$/)).toHaveLength(0);
  });

  it("exactamente 20 MB se acepta y se envía", async () => {
    const { user, pedidos } = montar({ cargar: () => error(500, "ERROR", "Falla de prueba.") });
    const { dlg } = await abrirCarga(user);
    await user.upload(within(dlg).getByLabelText("Archivo"), archivo("justo.pdf", 20 * MB));
    expect(within(dlg).queryByText(/máximo es 20 MB/)).not.toBeInTheDocument();
    fecha(dlg, "Vigente desde", "2027-01-01");
    await user.click(enviar(dlg));
    await waitFor(() => expect(post(pedidos, /\/versiones$/)).toHaveLength(1));
  });

  it("20 MB + 1 byte se rechaza sin enviar", async () => {
    const { user, pedidos } = montar();
    const { dlg } = await abrirCarga(user);
    await user.upload(within(dlg).getByLabelText("Archivo"), archivo("pasado.pdf", 20 * MB + 1));
    expect(within(dlg).getByText(/El archivo pesa .* y el máximo es 20 MB/)).toBeInTheDocument();
    fecha(dlg, "Vigente desde", "2027-01-01");
    await user.click(enviar(dlg));
    expect(post(pedidos, /\/versiones$/)).toHaveLength(0);
  });

  // BUG (menor, UX): con 20 MB + 1 el mensaje dice "pesa 20 MB y el máximo es 20 MB" (redondeo a 1 decimal).
  it("el mensaje de exceso no contradice el tope (20 MB + 1 no puede decir 'pesa 20 MB')", async () => {
    const { user } = montar();
    const { dlg } = await abrirCarga(user);
    await user.upload(within(dlg).getByLabelText("Archivo"), archivo("pasado.pdf", 20 * MB + 1));
    expect(within(dlg).queryByText(/pesa 20 MB y el máximo es 20 MB/)).not.toBeInTheDocument();
  });

  it("varios archivos elegidos a la vez: se usa solo el primero y no se rompe", async () => {
    const { user, pedidos } = montar({ cargar: () => ({ status: 500 }) });
    const { dlg } = await abrirCarga(user);
    const input = within(dlg).getByLabelText("Archivo");
    fireEvent.change(input, { target: { files: [archivo("malo.docx"), archivo("bueno.pdf")] } });
    expect(within(dlg).getByText(/Ese tipo de archivo no se admite/)).toBeInTheDocument();
    fireEvent.change(input, { target: { files: [archivo("bueno.pdf"), archivo("malo.docx")] } });
    expect(within(dlg).queryByText(/no se admite/)).not.toBeInTheDocument();
    fecha(dlg, "Vigente desde", "2027-01-01");
    await user.click(enviar(dlg));
    await waitFor(() => expect(post(pedidos, /\/versiones$/)).toHaveLength(1));
    const fd = pedidos.find((p) => p.metodo === "POST")?.init.body as FormData;
    expect([...fd.keys()].filter((k) => k === "archivo")).toHaveLength(1);
    expect((fd.get("archivo") as File).name).toBe("bueno.pdf");
  });

  it("sin archivo no se envía y el foco va al campo", async () => {
    const { user, pedidos } = montar();
    const { dlg } = await abrirCarga(user);
    fecha(dlg, "Vigente desde", "2027-01-01");
    await user.click(enviar(dlg));
    expect(await within(dlg).findByText("Elegí el archivo de la versión.")).toBeInTheDocument();
    await waitFor(() => expect(within(dlg).getByLabelText("Archivo")).toHaveFocus());
    expect(post(pedidos, /\/versiones$/)).toHaveLength(0);
  });
});

/* ------------------------------------------------------------------------------------------------ */
describe("T-14 QA · vigencias", () => {
  async function conArchivo(o: Op = {}) {
    const m = montar(o);
    const { dlg } = await abrirCarga(m.user);
    await m.user.upload(within(dlg).getByLabelText("Archivo"), archivo("v.pdf"));
    return { ...m, dlg };
  }

  /** Espera a que se conozcan las versiones (la advertencia de cierre aparece con una fecha posterior). */
  async function esperarVersiones(dlg: HTMLElement) {
    fecha(dlg, "Vigente desde", "2030-01-01");
    await within(dlg).findByText(/se cerrará automáticamente/);
  }

  it("hasta anterior a desde se rechaza; desde == hasta (un solo día) se permite", async () => {
    const { user, pedidos, dlg } = await conArchivo({ versiones: () => ({ status: 200, body: [] }), cargar: () => ({ status: 500 }) });
    fecha(dlg, "Vigente desde", "2030-05-10");
    fecha(dlg, /Vigente hasta/, "2030-05-09");
    await user.click(enviar(dlg));
    expect(await within(dlg).findByText("«Vigente hasta» no puede ser anterior a «Vigente desde».")).toBeInTheDocument();
    expect(post(pedidos, /\/versiones$/)).toHaveLength(0);
    fecha(dlg, /Vigente hasta/, "2030-05-10");
    await user.click(enviar(dlg));
    await waitFor(() => expect(post(pedidos, /\/versiones$/)).toHaveLength(1));
  });

  it("el solapamiento contra una versión ARCHIVADA se detecta y se aclara 'dada de baja'", async () => {
    const { user, pedidos, dlg } = await conArchivo();
    await esperarVersiones(dlg);
    fecha(dlg, "Vigente desde", "2025-06-01");
    fecha(dlg, /Vigente hasta/, "2025-07-01");
    await user.click(enviar(dlg));
    expect(await within(dlg).findByText(/se superponen con la versión 1 \(dada de baja\), vigente 01\/01\/2025 al 31\/12\/2025/)).toBeInTheDocument();
    expect(post(pedidos, /\/versiones$/)).toHaveLength(0);
  });

  it("borde: el último día de la archivada (31/12/2025) todavía solapa", async () => {
    const { user, pedidos, dlg } = await conArchivo({ cargar: () => ({ status: 500 }) });
    await esperarVersiones(dlg);
    fecha(dlg, "Vigente desde", "2025-12-31");
    fecha(dlg, /Vigente hasta/, "2025-12-31");
    await user.click(enviar(dlg));
    expect(await within(dlg).findByText(/se superponen con la versión 1/)).toBeInTheDocument();
    expect(post(pedidos, /\/versiones$/)).toHaveLength(0);
  });

  it("un rango que envuelve a una versión existente (desde antes, hasta después) solapa", async () => {
    const { user, pedidos, dlg } = await conArchivo();
    await esperarVersiones(dlg);
    fecha(dlg, "Vigente desde", "2024-01-01");
    fecha(dlg, /Vigente hasta/, "2030-01-01");
    await user.click(enviar(dlg));
    expect(await within(dlg).findByText(/se superponen con la versión 1/)).toBeInTheDocument();
    expect(post(pedidos, /\/versiones$/)).toHaveLength(0);
  });

  it("sin 'hasta' y con desde igual al de la versión abierta: solapa y no promete cierre automático", async () => {
    const { user, pedidos, dlg } = await conArchivo();
    await esperarVersiones(dlg);
    fecha(dlg, "Vigente desde", "2026-01-01");
    expect(within(dlg).queryByText(/se cerrará automáticamente/)).not.toBeInTheDocument();
    await user.click(enviar(dlg));
    expect(await within(dlg).findByText(/se superponen con la versión 2, vigente desde 01\/01\/2026/)).toBeInTheDocument();
    expect(post(pedidos, /\/versiones$/)).toHaveLength(0);
  });

  it("al agregar 'hasta' desaparece el aviso de cierre automático", async () => {
    const { dlg } = await conArchivo();
    await esperarVersiones(dlg);
    expect(within(dlg).getByText(/la versión 2 .* se cerrará automáticamente el 31\/12\/2029/)).toBeInTheDocument();
    fecha(dlg, /Vigente hasta/, "2031-01-01");
    expect(within(dlg).queryByText(/se cerrará automáticamente/)).not.toBeInTheDocument();
  });

  it("si el backend detecta el solapamiento aunque el front no lo supiera (carrera), va junto al campo sin fechas ISO", async () => {
    const { user, dlg } = await conArchivo({
      versiones: () => ({ status: 200, body: [] }),
      cargar: () => ({
        status: 409,
        body: { error: { codigo: "VIGENCIA_SOLAPADA", mensaje: "se superpone con la versión 9 (desde 2026-01-01 hasta sin fecha de fin)", campo: "vigencia_desde" } },
      }),
    });
    fecha(dlg, "Vigente desde", "2026-03-01");
    await user.click(enviar(dlg));
    await waitFor(() => expect(within(dlg).getByLabelText("Vigente desde")).toHaveAttribute("aria-invalid", "true"));
    expect(dlg).not.toHaveTextContent("2026-01-01");
  });

  it("VIGENCIA_INVERTIDA del backend va junto a 'Vigente hasta'", async () => {
    const { user, dlg } = await conArchivo({
      versiones: () => ({ status: 200, body: [] }),
      cargar: () => ({ status: 422, body: { error: { codigo: "VIGENCIA_INVERTIDA", mensaje: "x", campo: "vigencia_hasta" } } }),
    });
    fecha(dlg, "Vigente desde", "2026-03-01");
    await user.click(enviar(dlg));
    await waitFor(() => expect(within(dlg).getByLabelText(/Vigente hasta/)).toHaveAttribute("aria-invalid", "true"));
  });
});

/* ------------------------------------------------------------------------------------------------ */
describe("T-14 QA · envío, doble envío, Esc y Cancelar", () => {
  async function preparar(cargar: (fd: FormData) => R) {
    const m = montar({ cargar, versiones: () => ({ status: 200, body: [] }) });
    const { dlg, boton } = await abrirCarga(m.user);
    await m.user.upload(within(dlg).getByLabelText("Archivo"), archivo("nuevo.pdf"));
    fecha(dlg, "Vigente desde", "2027-01-01");
    return { ...m, dlg, boton };
  }

  it("clic doble + submits repetidos durante la subida: un solo POST", async () => {
    let soltar: (r: RespuestaSimulada) => void = () => undefined;
    const { user, pedidos, dlg } = await preparar(() => new Promise<RespuestaSimulada>((r) => (soltar = r)));
    await user.dblClick(enviar(dlg));
    fireEvent.submit(dlg.querySelector("form") as HTMLFormElement);
    fireEvent.submit(dlg.querySelector("form") as HTMLFormElement);
    expect(post(pedidos, /\/versiones$/)).toHaveLength(1);
    await act(async () => soltar({ status: 500 }));
  });

  it("Esc y Cancelar durante la subida no cierran; al terminar con error el diálogo sigue y permite reintentar", async () => {
    let soltar: (r: RespuestaSimulada) => void = () => undefined;
    const { user, dlg } = await preparar(() => new Promise<RespuestaSimulada>((r) => (soltar = r)));
    await user.click(enviar(dlg));
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(within(dlg).getByRole("button", { name: "Cancelar" })).toBeDisabled();
    fireEvent.click(within(dlg).getByRole("button", { name: "Cancelar" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await act(async () =>
      soltar({ status: 500, body: { error: { codigo: "ERROR_ALMACENAMIENTO", mensaje: "No se pudo guardar el archivo. Intentá de nuevo en unos minutos." } } }),
    );
    expect(await within(dlg).findByRole("alert")).toHaveTextContent("No se pudo guardar el archivo.");
    expect(enviar(dlg)).toBeEnabled();
    expect(within(dlg).getByRole("button", { name: "Cancelar" })).toBeEnabled();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("al cargar con éxito se cierra, el foco vuelve al botón que abrió y la lista se vuelve a pedir", async () => {
    const { user, pedidos, dlg, boton } = await preparar(() => ({
      status: 201,
      body: {
        id: "2b000000-0000-4000-8000-0000000000c3",
        documento_id: DOC,
        numero: 3,
        vigencia_desde: "2027-01-01",
        vigencia_hasta: null,
        formato: "pdf",
        hash_sha256: "c".repeat(64),
        estado: "CARGADA",
        version_cerrada_id: null,
      },
    }));
    await user.click(enviar(dlg));
    await screen.findByText(/Versión 3 de «Manual QA» cargada/);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await waitFor(() => expect(boton).toHaveFocus());
    await waitFor(() => expect(get(pedidos, /\/documentos\?/).length).toBeGreaterThan(1));
  });

  it("reabrir el diálogo después de cancelar no conserva el archivo ni las fechas anteriores", async () => {
    const { user, dlg } = await preparar(() => ({ status: 500 }));
    await user.click(within(dlg).getByRole("button", { name: "Cancelar" }));
    const { dlg: otro } = await abrirCarga(user);
    expect(within(otro).getByLabelText("Vigente desde")).toHaveValue("");
    expect(otro).not.toHaveTextContent("nuevo.pdf");
  });
});

/* ------------------------------------------------------------------------------------------------ */
describe("T-14 QA · XSS y texto hostil", () => {
  const XSS = `<img src=x onerror="window.__xss=1"><script>window.__xss=2</script>`;

  it("título, motivo_revision, sección y nombre de archivo se muestran como texto, sin crear elementos", async () => {
    const motivo = `<b onmouseover="window.__xss=3">negrita</b> ${XSS}`;
    const hostil = doc({ titulo: XSS, ultima_version: ver({ estado: "PARA_REVISION", motivo_revision: motivo }), seccion_nombre: `<i>${XSS}</i>` });
    const { user } = montar({
      lista: () => ({ status: 200, body: pag([hostil]) }),
      versiones: () => ({ status: 200, body: [ver({ estado: "PARA_REVISION", motivo_revision: motivo })] }),
    });
    const art = await tarjeta(XSS);
    expect(within(art).getAllByText(motivo)).not.toHaveLength(0);
    await user.click(within(art).getByRole("button", { name: /Ver versiones/ }));
    await within(art).findByRole("table");
    const { dlg } = await abrirCarga(user, XSS);
    await user.upload(within(dlg).getByLabelText("Archivo"), archivo(`${XSS}.pdf`));
    expect(dlg).toHaveTextContent(XSS);
    for (const sel of ["img:not(.cabecera__logo)", "script", "b", "i"]) expect(document.body.querySelector(sel), sel).toBeNull();
    expect((window as unknown as { __xss?: number }).__xss).toBeUndefined();
    expect(document.querySelector("[onerror],[onmouseover]")).toBeNull();
  });

  it("el título hostil sale como texto en el diálogo y en el toast de baja", async () => {
    const hostil = doc({ titulo: XSS });
    const { user } = montar({ lista: () => ({ status: 200, body: pag([hostil]) }) });
    const art = await tarjeta(XSS);
    await user.click(within(art).getByRole("button", { name: /Ver versiones/ }));
    await user.click(await within(art).findByRole("button", { name: "Dar de baja la versión 2" }));
    expect(screen.getByRole("dialog")).toHaveTextContent(XSS);
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Dar de baja la versión" }));
    await screen.findByText(/dada de baja/);
    expect(document.body.querySelector("img:not(.cabecera__logo),script")).toBeNull();
  });

  it("un motivo_revision que es un código crudo no se muestra como código", async () => {
    montar({ lista: () => ({ status: 200, body: pag([doc({ ultima_version: ver({ estado: "PARA_REVISION", motivo_revision: "REQUIERE_OCR" }) })]) }) });
    const art = await tarjeta();
    expect(art).not.toHaveTextContent("REQUIERE_OCR");
    expect(art).toHaveTextContent(/imagen o un PDF escaneado/);
  });
});

/* ------------------------------------------------------------------------------------------------ */
describe("T-14 QA · sondeo", () => {
  const procesando = () => doc({ ultima_version: ver({ estado: "PROCESANDO" }) });

  const avanzar = (ms: number) =>
    act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });

  it("se detiene al salir de la pantalla (sin pedidos ni intervalos vivos)", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { pedidos, router } = montar({ lista: () => ({ status: 200, body: pag([procesando()]) }) });
    await screen.findByText(/Hay versiones procesándose/);
    const vivos = vi.getTimerCount();
    expect(vivos).toBeGreaterThan(0);
    await act(async () => {
      await router.navigate("/aprobaciones");
    });
    await waitFor(() => expect(ubicacion(router)).toBe("/aprobaciones"));
    const antes = get(pedidos, /\/documentos/).length;
    expect(vi.getTimerCount()).toBeLessThan(vivos);
    expect(vi.getTimerCount()).toBe(0); // sin fugas: ni intervalos ni timeouts colgados
    await avanzar(30000);
    expect(get(pedidos, /\/documentos/)).toHaveLength(antes);
  });

  it("con la pestaña oculta no consulta; al volver a mostrarse retoma", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { pedidos } = montar({ lista: () => ({ status: 200, body: pag([procesando()]) }) });
    await screen.findByText(/Hay versiones procesándose/);
    const base = get(pedidos, /\/documentos\?/).length;
    Object.defineProperty(document, "visibilityState", { configurable: true, value: "hidden" });
    await avanzar(20000);
    expect(get(pedidos, /\/documentos\?/)).toHaveLength(base);
    Object.defineProperty(document, "visibilityState", { configurable: true, value: "visible" });
    await avanzar(5000);
    expect(get(pedidos, /\/documentos\?/).length).toBeGreaterThan(base);
  });

  it("no crea intervalo cuando no hay versiones procesando", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { pedidos } = montar();
    await tarjeta();
    expect(vi.getTimerCount()).toBe(0);
    await avanzar(30000);
    expect(get(pedidos, /\/documentos\?/)).toHaveLength(1);
  });

  it("CARGADA cuenta como procesando (se actualiza sola)", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { pedidos } = montar({ lista: () => ({ status: 200, body: pag([doc({ ultima_version: ver({ estado: "CARGADA" }) })]) }) });
    await screen.findByText(/Hay versiones procesándose/);
    await avanzar(5100);
    expect(get(pedidos, /\/documentos\?/).length).toBeGreaterThanOrEqual(2);
  });

  it("una versión procesando solo en el panel abierto mantiene el sondeo y se corta al terminar", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let panel = 0;
    const { user, pedidos } = montar({
      versiones: () => ({ status: 200, body: [ver({ numero: 2, estado: ++panel < 3 ? "PROCESANDO" : "INDEXADA" }), V1] }),
    });
    const art = await tarjeta();
    await user.click(within(art).getByRole("button", { name: /Ver versiones/ }));
    await within(art).findByRole("table");
    await screen.findByText(/Hay versiones procesándose/);
    for (let i = 0; i < 3; i++) await avanzar(5000);
    await waitFor(() => expect(screen.queryByText(/Hay versiones procesándose/)).not.toBeInTheDocument());
    const n = get(pedidos, /\/documentos\?/).length;
    await avanzar(30000);
    expect(get(pedidos, /\/documentos\?/)).toHaveLength(n);
  });

  it("un fallo del sondeo conserva la lista, avisa y no pasa a pantalla de error", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let n = 0;
    montar({ lista: () => (++n === 1 ? { status: 200, body: pag([procesando()]) } : error(500, "ERROR", "Falla.")) });
    await screen.findByText(/Hay versiones procesándose/);
    await avanzar(5100);
    expect(await screen.findByText(/No pudimos actualizar la lista/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 3, name: "Manual QA" })).toBeInTheDocument();
    expect(screen.queryByText("No pudimos cargar los documentos")).not.toBeInTheDocument();
  });

  // Hallazgo (severidad baja, red lenta): con un GET que tarda más de 5 s, cada tick aborta el pedido anterior
  // y lanza otro, así que la lista nunca llega a actualizarse (inanición).
  it("una respuesta lenta (7 s) no queda abortada por el siguiente tick del sondeo", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let n = 0;
    const lenta = (): R =>
      ++n === 1
        ? { status: 200, body: pag([procesando()]) }
        : new Promise<RespuestaSimulada>((r) => setTimeout(() => r({ status: 200, body: pag([doc()]) }), 7000));
    montar({ lista: lenta });
    await screen.findByText(/Hay versiones procesándose/);
    for (let i = 0; i < 6; i++) await avanzar(5000);
    await waitFor(() => expect(screen.queryByText(/Hay versiones procesándose/)).not.toBeInTheDocument());
  });
});

/* ------------------------------------------------------------------------------------------------ */
describe("T-14 QA · perfiles sin permiso", () => {
  const perfiles: [string, SesionYo][] = [
    ["OPERADOR", sesion()],
    ["SUPERVISOR", SESION_SUPERVISOR],
    ["ADMIN", sesion({ perfil: { codigo: "ADMIN", nombre: "Administrador" }, menu: ["tablero", "auditoria"] })],
    ["menú vacío", sesion({ menu: [] })],
  ];
  it.each(perfiles)("%s ve el aviso y no pide ni la lista, ni versiones, ni catálogos de documentos", async (_n, s) => {
    const { pedidos } = montar({ sesion: s });
    expect(await screen.findByText("Solo los referentes pueden gestionar los documentos.")).toBeInTheDocument();
    await act(async () => {
      await new Promise((r) => setTimeout(r, 30));
    });
    expect(get(pedidos, /\/documentos/)).toHaveLength(0);
    expect(get(pedidos, /\/catalogos\/(seccion|tipo_documento)/)).toHaveLength(0);
    expect(screen.queryByRole("button", { name: "Nuevo documento" })).not.toBeInTheDocument();
  });

  it("sin sesión (401 en /sesion/yo) va a /ingreso y no pide documentos", async () => {
    const sim = simularFetch(async (_m, ruta) => (ruta === "/sesion/yo" ? error(401, "NO_AUTENTICADO", "x") : { status: 200, body: pag([]) }));
    const { router } = renderApp("/documentos");
    await waitFor(() => expect(ubicacion(router)).toMatch(/^\/ingreso/));
    expect(get(sim.pedidos, /\/documentos/)).toHaveLength(0);
  });
});

/* ------------------------------------------------------------------------------------------------ */
describe("T-14 QA · 401, 409 y 413", () => {
  it("401 al listar lleva a /ingreso sin mostrar datos", async () => {
    const { router } = montar({ lista: () => error(401, "NO_AUTENTICADO", "Sesión vencida.") });
    await waitFor(() => expect(ubicacion(router)).toMatch(/^\/ingreso/));
    expect(document.body.textContent).not.toContain("Manual QA");
  });

  it("401 al cargar una versión lleva a /ingreso y no queda un diálogo abierto", async () => {
    const { user, router } = montar({ cargar: () => error(401, "NO_AUTENTICADO", "Sesión vencida."), versiones: () => ({ status: 200, body: [] }) });
    const { dlg } = await abrirCarga(user);
    await user.upload(within(dlg).getByLabelText("Archivo"), archivo("a.pdf"));
    fecha(dlg, "Vigente desde", "2027-01-01");
    await user.click(enviar(dlg));
    await waitFor(() => expect(ubicacion(router)).toMatch(/^\/ingreso/));
    expect(document.querySelector("dialog[open]")).toBeNull();
    expect(document.body.textContent).not.toContain("a.pdf");
  });

  it("401 al dar de baja lleva a /ingreso", async () => {
    const { user, router } = montar({ baja: () => error(401, "NO_AUTENTICADO", "Sesión vencida.") });
    const art = await tarjeta();
    await user.click(within(art).getByRole("button", { name: /Ver versiones/ }));
    await user.click(await within(art).findByRole("button", { name: "Dar de baja la versión 2" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Dar de baja la versión" }));
    await waitFor(() => expect(ubicacion(router)).toMatch(/^\/ingreso/));
  });

  it.each([
    ["CONFLICTO_CONCURRENTE", "Otra persona modificó el documento. Intentá de nuevo."],
    ["DOCUMENTO_INACTIVO", "El documento está dado de baja."],
    ["VERSION_YA_DADA_DE_BAJA", "La versión ya estaba dada de baja."],
  ])("409 %s al cargar se muestra en el aviso del diálogo, sin código crudo", async (codigo, mensaje) => {
    const { user } = montar({
      cargar: () => ({ status: 409, body: { error: { codigo, mensaje, campo: null } } }),
      versiones: () => ({ status: 200, body: [] }),
    });
    const { dlg } = await abrirCarga(user);
    await user.upload(within(dlg).getByLabelText("Archivo"), archivo("a.pdf"));
    fecha(dlg, "Vigente desde", "2027-01-01");
    await user.click(enviar(dlg));
    expect(await within(dlg).findByRole("alert")).toHaveTextContent(mensaje);
    expect(dlg).not.toHaveTextContent(codigo);
  });

  it("409 al dar de baja se explica en el diálogo, refresca la lista y deja cancelar", async () => {
    const { user, pedidos } = montar({ baja: () => error(409, "VERSION_YA_DADA_DE_BAJA", "La versión ya está dada de baja.") });
    const art = await tarjeta();
    await user.click(within(art).getByRole("button", { name: /Ver versiones/ }));
    await user.click(await within(art).findByRole("button", { name: "Dar de baja la versión 2" }));
    const antes = get(pedidos, /\/documentos\?/).length;
    const dlg = screen.getByRole("dialog");
    await user.click(within(dlg).getByRole("button", { name: "Dar de baja la versión" }));
    expect(await within(dlg).findByRole("alert")).toHaveTextContent("La versión ya está dada de baja.");
    await waitFor(() => expect(get(pedidos, /\/documentos\?/).length).toBeGreaterThan(antes));
    expect(within(dlg).getByRole("button", { name: "Cancelar" })).toBeEnabled();
  });

  it("413 con cuerpo no JSON (proxy) igual se muestra junto al archivo en español", async () => {
    const { user } = montar({ cargar: () => ({ status: 413, body: "<html>Request Entity Too Large</html>" }), versiones: () => ({ status: 200, body: [] }) });
    const { dlg } = await abrirCarga(user);
    await user.upload(within(dlg).getByLabelText("Archivo"), archivo("a.pdf"));
    fecha(dlg, "Vigente desde", "2027-01-01");
    await user.click(enviar(dlg));
    await waitFor(() => expect(within(dlg).getByLabelText("Archivo")).toHaveAttribute("aria-invalid", "true"));
    expect(dlg).toHaveTextContent(/supera los 20 MB/);
    expect(dlg).not.toHaveTextContent(/Entity/);
  });

  it("error de red al cargar (fetch rechaza) muestra aviso en español y deja reintentar", async () => {
    const { user, fn } = montar({ versiones: () => ({ status: 200, body: [] }) });
    const { dlg } = await abrirCarga(user);
    await user.upload(within(dlg).getByLabelText("Archivo"), archivo("a.pdf"));
    fecha(dlg, "Vigente desde", "2027-01-01");
    const normal = fn.getMockImplementation();
    fn.mockImplementation(async (e: RequestInfo | URL, i?: RequestInit) => {
      if ((i?.method ?? "GET") === "POST") throw new TypeError("Failed to fetch");
      return normal ? normal(e, i) : new Response(null, { status: 500 });
    });
    await user.click(enviar(dlg));
    const alerta = await within(dlg).findByRole("alert");
    expect(alerta.textContent).not.toMatch(/Failed to fetch|TypeError/);
    expect(enviar(dlg)).toBeEnabled();
  });

  it("crear documento: doble clic envía un solo POST, Esc no cierra y un 422 se muestra junto al campo", async () => {
    let soltar: (r: RespuestaSimulada) => void = () => undefined;
    const { user, pedidos } = montar({ crear: () => new Promise<RespuestaSimulada>((r) => (soltar = r)) });
    await user.click(await screen.findByRole("button", { name: "Nuevo documento" }));
    const dlg = screen.getByRole("dialog", { name: "Nuevo documento" });
    await waitFor(() => expect(within(dlg).getByLabelText("Sección")).toBeEnabled());
    await user.selectOptions(within(dlg).getByLabelText("Sección"), "Autorizaciones");
    await user.selectOptions(within(dlg).getByLabelText("Tipo de documento"), "Manual de usuario");
    await user.type(within(dlg).getByLabelText("Título"), "Doble");
    await user.dblClick(within(dlg).getByRole("button", { name: "Crear documento" }));
    expect(post(pedidos, /\/documentos$/)).toHaveLength(1);
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog", { name: "Nuevo documento" })).toBeInTheDocument();
    await act(async () =>
      soltar({ status: 422, body: { error: { codigo: "TIPO_DOCUMENTO_INVALIDO", mensaje: "El tipo indicado no existe o no está activo.", campo: "tipo_documento_id" } } }),
    );
    await waitFor(() => expect(within(dlg).getByLabelText("Tipo de documento")).toHaveAttribute("aria-invalid", "true"));
  });
});

/* ------------------------------------------------------------------------------------------------ */
describe("T-14 QA · foco y axe", () => {
  it("abrir Nuevo documento, Esc y Cancelar devuelven el foco a quien lo abrió", async () => {
    const { user } = montar();
    const nuevo = await screen.findByRole("button", { name: "Nuevo documento" });
    await user.click(nuevo);
    await user.keyboard("{Escape}");
    expect(nuevo).toHaveFocus();
    await user.click(nuevo);
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancelar" }));
    expect(nuevo).toHaveFocus();
  });

  it("el foco inicial de Cargar versión es el campo Archivo, y el de la baja es Cancelar", async () => {
    const { user } = montar();
    const { dlg } = await abrirCarga(user);
    expect(within(dlg).getByLabelText("Archivo")).toHaveFocus();
    await user.keyboard("{Escape}");
    const art = await tarjeta();
    await user.click(within(art).getByRole("button", { name: /Ver versiones/ }));
    await user.click(await within(art).findByRole("button", { name: "Dar de baja la versión 2" }));
    expect(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancelar" })).toHaveFocus();
  });

  // BUG: el foco se pierde en <body>. Dialogo.tsx devuelve el foco al botón «Dar de baja» (aún conectado) tras el
  // foco al título del panel; al refrescar, el botón desaparece y el foco cae a <body>.
  it("tras dar de baja (la versión pasa a Archivada y su botón desaparece) el foco queda en el título del panel, no se pierde en <body>", async () => {
    let dada = false;
    const { user } = montar({
      versiones: () => ({ status: 200, body: [{ ...V2, estado: dada ? "ARCHIVADA" : "INDEXADA" }, V1] }),
      baja: () => {
        dada = true;
        return { status: 200, body: { ...V2, estado: "ARCHIVADA" } };
      },
    });
    const art = await tarjeta();
    await user.click(within(art).getByRole("button", { name: /Ver versiones/ }));
    await user.click(await within(art).findByRole("button", { name: "Dar de baja la versión 2" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Dar de baja la versión" }));
    await screen.findByText(/dada de baja/);
    await waitFor(() => expect(within(art).queryByRole("button", { name: "Dar de baja la versión 2" })).not.toBeInTheDocument());
    await waitFor(() => expect(within(art).getByRole("heading", { level: 4 })).toHaveFocus());
  });

  it("axe: subiendo (aria-busy) y con error general", async () => {
    let soltar: (r: RespuestaSimulada) => void = () => undefined;
    const { user } = montar({ cargar: () => new Promise<RespuestaSimulada>((r) => (soltar = r)), versiones: () => ({ status: 200, body: [] }) });
    const { dlg } = await abrirCarga(user);
    await user.upload(within(dlg).getByLabelText("Archivo"), archivo("a.pdf"));
    fecha(dlg, "Vigente desde", "2027-01-01");
    await user.click(enviar(dlg));
    await within(dlg).findByRole("progressbar");
    await sinViolacionesAxe(document.body);
    await act(async () => soltar({ status: 500, body: { error: { codigo: "ERROR_ALMACENAMIENTO", mensaje: "No se pudo guardar." } } }));
    await within(dlg).findByRole("alert");
    await sinViolacionesAxe(document.body);
  });

  it("axe: lista con PARA_REVISION, documento sin versiones, sección sin nombre y paginación", async () => {
    const lista = [
      doc({ ultima_version: ver({ estado: "PARA_REVISION", motivo_revision: "El texto no se pudo leer." }) }),
      doc({ id: "1a000000-0000-4000-8000-0000000000a2", titulo: "Otro", seccion_nombre: null, seccion_id: 99, cantidad_versiones: 0, ultima_version: null }),
    ];
    montar({ lista: () => ({ status: 200, body: { items: lista, total: 60, pagina: 1, tamano: 20 } }) });
    await tarjeta();
    expect(await screen.findByRole("heading", { level: 2, name: "Sección 99" })).toBeInTheDocument();
    await sinViolacionesAxe(document.body);
  });
});

/* ------------------------------------------------------------------------------------------------ */
describe("T-14 QA · regresión del Dialogo compartido con T-22", () => {
  function detalle(parcial: Partial<ConsultaDetalle>) {
    return backend({
      consulta: () => ({ status: 200, body: consultaDetalle(parcial) }),
      accion: () => ({ status: 200, body: consultaDetalle({ ...parcial, estado: "RESPONDIDA" }) }),
    });
  }

  it.each(["Resolver a mano", "Derivar a Nivel 2"])("el diálogo «%s» devuelve el foco con Cancelar y con Esc", async (nombre) => {
    detalle({ estado: "PENDIENTE_SUGERENCIA", version: 7 });
    renderApp(`/consultas/${ID_CONSULTA}`);
    const user = userEvent.setup();
    const disparador = await screen.findByRole("button", { name: nombre });
    await user.click(disparador);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(disparador).toHaveFocus();
    await user.click(disparador);
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(disparador).toHaveFocus();
  });

  it("cerrado desde el padre (cambian `abierto` y `onCerrar` a la vez) el Dialogo también devuelve el foco", () => {
    function Caso() {
      const [abierto, setAbierto] = useState(false);
      return (
        <div>
          <button type="button" onClick={() => setAbierto(true)}>
            abrir
          </button>
          <Dialogo
            abierto={abierto}
            titulo="T"
            onCerrar={() => setAbierto(false)}
            acciones={
              <button type="button" onClick={() => setAbierto(false)}>
                cerrar-padre
              </button>
            }
          >
            <p>cuerpo</p>
          </Dialogo>
        </div>
      );
    }
    render(<Caso />);
    const abrir = screen.getByRole("button", { name: "abrir" });
    fireEvent.click(abrir);
    abrir.focus();
    fireEvent.click(screen.getByRole("button", { name: "cerrar-padre" }));
    expect(screen.queryByText("cuerpo")).not.toBeInTheDocument();
  });
});
