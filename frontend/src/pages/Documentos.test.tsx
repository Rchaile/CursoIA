/** T-14 · Pantalla 7 · Documentos (Referente): lista, alta, carga de versión, versiones, baja, sondeo y axe. */
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CATALOGOS_MOCK } from "../api/mocks/catalogos";
import type { DocumentoResumen, Pagina, SesionYo, VersionResumen } from "../api/tipos";
import { sinViolacionesAxe } from "../test/consultas";
import { error, renderApp, sesion, simularFetch, type RespuestaSimulada } from "../test/utilidades";

const SESION_REFERENTE: SesionYo = sesion({
  usuario: { id: "00000000-0000-4000-8000-000000000003", nombre: "Referente Uno", login: "referente1" },
  perfil: { codigo: "REFERENTE", nombre: "Referente" },
  menu: ["aprobaciones", "documentos"],
});

const DOC_MANUAL = "1a000000-0000-4000-8000-000000000001";
const DOC_GUIA = "1a000000-0000-4000-8000-000000000002";
const DOC_ERRORES = "1a000000-0000-4000-8000-000000000003";
const DOC_VACIO = "1a000000-0000-4000-8000-000000000004";
const MOTIVO_OCR =
  "La imagen solo es legible con OCR, que todavía no está disponible. Revisar el documento o cargarlo en un formato con texto.";

function version(parcial: Partial<VersionResumen> = {}): VersionResumen {
  return {
    id: "2b000000-0000-4000-8000-000000000001",
    documento_id: DOC_MANUAL,
    numero: 1,
    vigencia_desde: "2025-01-01",
    vigencia_hasta: null,
    formato: "pdf",
    hash_sha256: "a".repeat(64),
    estado: "INDEXADA",
    motivo_revision: null,
    creado_en: "2026-12-01T12:00:00+00:00",
    ...parcial,
  };
}

const V1_MANUAL = version({ id: "2b000000-0000-4000-8000-000000000011", numero: 1, vigencia_desde: "2025-01-01", vigencia_hasta: "2025-12-31" });
const V2_MANUAL = version({ id: "2b000000-0000-4000-8000-000000000012", numero: 2, vigencia_desde: "2026-01-01" });

function documento(parcial: Partial<DocumentoResumen> = {}): DocumentoResumen {
  return {
    id: DOC_MANUAL,
    seccion_id: 1,
    seccion_nombre: "Autorizaciones",
    modulo_id: 1,
    tipo_documento_id: 40,
    titulo: "Manual de Circuitos SIA",
    activo: true,
    creado_en: "2026-11-20T12:00:00+00:00",
    cantidad_versiones: 2,
    ultima_version: V2_MANUAL,
    ...parcial,
  };
}

const LISTA: DocumentoResumen[] = [
  documento(),
  documento({
    id: DOC_GUIA,
    seccion_id: 2,
    seccion_nombre: "Internación domiciliaria",
    tipo_documento_id: 41,
    titulo: "Guía de internación",
    cantidad_versiones: 1,
    ultima_version: version({ documento_id: DOC_GUIA, estado: "PARA_REVISION", motivo_revision: MOTIVO_OCR, formato: "png" }),
  }),
  documento({
    id: DOC_ERRORES,
    seccion_id: 5,
    seccion_nombre: null, // sin nombre: sale del catálogo `seccion`
    tipo_documento_id: 45,
    titulo: "Errores frecuentes",
    cantidad_versiones: 1,
    ultima_version: version({ documento_id: DOC_ERRORES, estado: "ARCHIVADA" }),
  }),
  documento({ id: DOC_VACIO, seccion_id: 1, tipo_documento_id: 43, titulo: "Instructivo vacío", cantidad_versiones: 0, ultima_version: null }),
];

function pagina(items: DocumentoResumen[], total = items.length, numero = 1): Pagina<DocumentoResumen> {
  return { items, total, pagina: numero, tamano: 20 };
}

type R = RespuestaSimulada | Promise<RespuestaSimulada>;
interface Opciones {
  ruta?: string;
  sesion?: SesionYo;
  lista?: (url: string) => R;
  versiones?: (documentoId: string) => R;
  crear?: (cuerpo: unknown) => R;
  cargar?: (documentoId: string, datos: FormData) => R;
  baja?: (versionId: string) => R;
  reintento?: (versionId: string) => R;
}

const CREADO = { id: "1a000000-0000-4000-8000-000000000099", seccion_id: 1, tipo_documento_id: 40, titulo: "Circular nueva", activo: true };

function montar(o: Opciones = {}) {
  const sim = simularFetch(async (metodo, ruta, init, url) => {
    if (metodo === "GET" && ruta === "/sesion/yo") return { status: 200, body: o.sesion ?? SESION_REFERENTE };
    const cat = /^\/catalogos\/(\w+)$/.exec(ruta);
    if (metodo === "GET" && cat?.[1]) return { status: 200, body: CATALOGOS_MOCK[cat[1] as keyof typeof CATALOGOS_MOCK] ?? [] };
    if (metodo === "GET" && ruta === "/documentos") return o.lista ? o.lista(url) : { status: 200, body: pagina(LISTA) };
    if (metodo === "POST" && ruta === "/documentos") {
      const cuerpo = JSON.parse(String(init.body)) as unknown;
      return o.crear ? o.crear(cuerpo) : { status: 201, body: CREADO };
    }
    const ver = /^\/documentos\/([^/]+)\/versiones$/.exec(ruta);
    if (ver?.[1] && metodo === "GET") {
      if (o.versiones) return o.versiones(ver[1]);
      return { status: 200, body: ver[1] === DOC_MANUAL ? [V2_MANUAL, V1_MANUAL] : [] };
    }
    if (ver?.[1] && metodo === "POST") return o.cargar ? o.cargar(ver[1], init.body as FormData) : { status: 500 };
    const baja = /^\/versiones\/([^/]+)\/baja$/.exec(ruta);
    if (baja?.[1] && metodo === "POST") return o.baja ? o.baja(baja[1]) : { status: 200, body: { ...V2_MANUAL, estado: "ARCHIVADA" } };
    const reintento = /^\/versiones\/([^/]+)\/reintento$/.exec(ruta);
    if (reintento?.[1] && metodo === "POST" && o.reintento) return o.reintento(reintento[1]);
    return { status: 404, body: { error: { codigo: "NO_ENCONTRADO", mensaje: "No existe." } } };
  });
  // applyAccept: false → se puede elegir un archivo fuera de `accept` (como "Todos los archivos" del navegador).
  const user = userEvent.setup({ applyAccept: false, advanceTimers: (ms) => void (vi.isFakeTimers() && vi.advanceTimersByTime(ms)) });
  const app = renderApp(o.ruta ?? "/documentos");
  return { ...sim, user, ...app };
}

function conCampo(status: number, codigo: string, mensaje: string, campo: string): RespuestaSimulada {
  return { status, body: { error: { codigo, mensaje, campo } } };
}

function archivo(nombre: string, bytes?: number): File {
  const f = new File(["contenido sintético"], nombre, { type: "application/pdf" });
  if (bytes !== undefined) Object.defineProperty(f, "size", { value: bytes });
  return f;
}

async function tarjeta(titulo: string): Promise<HTMLElement> {
  const h = await screen.findByRole("heading", { level: 3, name: titulo });
  return h.closest("article") as HTMLElement;
}

function pedidosA(pedidos: { metodo: string; url: string }[], metodo: string, patron: RegExp) {
  return pedidos.filter((p) => p.metodo === metodo && patron.test(p.url));
}

type Usuario = ReturnType<typeof userEvent.setup>;

async function abrirCarga(user: Usuario, titulo = "Manual de Circuitos SIA") {
  const art = await tarjeta(titulo);
  await user.click(within(art).getByRole("button", { name: /^Cargar (primera )?versión/ }));
  return screen.getByRole("dialog", { name: `Cargar versión de «${titulo}»` });
}

async function completarCarga(user: Usuario, dlg: HTMLElement, nombre = "x.pdf", desde = "2027-01-01") {
  await user.upload(within(dlg).getByLabelText("Archivo"), archivo(nombre));
  await user.type(within(dlg).getByLabelText("Vigente desde"), desde);
  await user.click(within(dlg).getByRole("button", { name: "Cargar versión" }));
}

async function abrirNuevo(user: Usuario) {
  await user.click(await screen.findByRole("button", { name: "Nuevo documento" }));
  const dlg = screen.getByRole("dialog", { name: "Nuevo documento" });
  await waitFor(() => expect(within(dlg).getByLabelText("Sección")).toBeEnabled());
  return dlg;
}

async function abrirBaja(user: Usuario) {
  const art = await tarjeta("Manual de Circuitos SIA");
  await user.click(within(art).getByRole("button", { name: /Ver versiones/ }));
  const boton = await within(art).findByRole("button", { name: "Dar de baja la versión 2" });
  await user.click(boton);
  return { boton, dlg: screen.getByRole("dialog") };
}

afterEach(() => {
  vi.useRealTimers();
});

describe("T-14 · lista de documentos", () => {
  it("agrupa por sección, resuelve el tipo con el catálogo y muestra el estado con texto, ícono y motivo", async () => {
    const { pedidos } = montar();
    expect(await screen.findByRole("heading", { level: 2, name: "Autorizaciones" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Internación domiciliaria" })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { level: 2, name: "Errores del sistema" })).toBeInTheDocument();
    const manual = await tarjeta("Manual de Circuitos SIA");
    expect(await within(manual).findByText(/Manual de usuario · 2 versiones/)).toBeInTheDocument();
    expect(manual).toHaveTextContent("Última versión: v2, vigente desde 01/01/2026");
    expect(within(manual).getByText("Indexada")).toBeInTheDocument();
    const guia = await tarjeta("Guía de internación");
    expect(within(guia).getByText("Para revisión")).toBeInTheDocument();
    expect(within(guia).getByText(MOTIVO_OCR)).toBeInTheDocument(); // texto del worker, tal cual
    expect(within(await tarjeta("Errores frecuentes")).getByText("Archivada")).toBeInTheDocument();
    const vacio = await tarjeta("Instructivo vacío");
    expect(within(vacio).getByText(/Todavía no tiene versiones/)).toBeInTheDocument();
    expect(within(vacio).getByRole("button", { name: "Cargar primera versión de «Instructivo vacío»" })).toBeInTheDocument();
    expect(within(vacio).queryByRole("button", { name: /Ver versiones/ })).not.toBeInTheDocument();
    expect(screen.getByText(/Mostrando 1–4 de 4 documentos/)).toBeInTheDocument();
    expect(pedidosA(pedidos, "GET", /\/documentos\?/)[0]?.url).toContain("pagina=1&tamano=20");
  });

  it("motivo con «Página N: …» (ajuste 2026-12-05): completo en la tarjeta y en el detalle de versiones", async () => {
    const motivo =
      "Página 12: una parte del texto del documento es demasiado larga para anonimizarla de forma segura. Dividí el documento en archivos más chicos y volvé a cargarlos.";
    const v = version({ documento_id: DOC_GUIA, estado: "PARA_REVISION", motivo_revision: motivo });
    const { user } = montar({
      lista: () => ({ status: 200, body: pagina([documento({ id: DOC_GUIA, titulo: "Guía de internación", cantidad_versiones: 1, ultima_version: v })]) }),
      versiones: () => ({ status: 200, body: [v] }),
    });
    const guia = await tarjeta("Guía de internación");
    expect(within(guia).getByText(motivo)).toBeInTheDocument(); // sin recortar ni reinterpretar como código
    await user.click(within(guia).getByRole("button", { name: /Ver versiones/ }));
    const tabla = await within(guia).findByRole("table");
    expect(within(tabla).getByText(motivo)).toBeInTheDocument();
  });

  it("error con Reintentar y lista vacía", async () => {
    let n = 0;
    const { user } = montar({ lista: () => (++n === 1 ? error(500, "ERROR", "Ocurrió un problema inesperado.") : { status: 200, body: pagina([]) }) });
    expect(await screen.findByText("No pudimos cargar los documentos")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText(/Todavía no hay documentos cargados/)).toBeInTheDocument();
  });

  it("paginación en la URL y página fuera de rango con «Ir a la página 1»", async () => {
    const { user, router } = montar({
      ruta: "/documentos?pagina=3",
      lista: (url) => ({ status: 200, body: url.includes("pagina=3") ? pagina([], 45, 3) : pagina(LISTA, 45, 1) }),
    });
    expect(await screen.findByText("Esta página ya no tiene documentos (puede que la lista haya cambiado).")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Ir a la página 1" }));
    expect(await screen.findByText("Página 1 de 3")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Siguiente" }));
    expect(router.state.location.search).toBe("?pagina=2");
  });

  it("otro perfil ve el aviso y no pide documentos", async () => {
    const { pedidos } = montar({ sesion: sesion() });
    expect(await screen.findByText("Solo los referentes pueden gestionar los documentos.")).toBeInTheDocument();
    expect(pedidosA(pedidos, "GET", /\/documentos/)).toHaveLength(0);
  });

  it("un 403 del backend se muestra como error, sin códigos", async () => {
    montar({ lista: () => error(403, "SIN_PERMISO", "No tenés permiso para realizar esta acción.") });
    expect(await screen.findByText("No tenés permiso para realizar esta acción.")).toBeInTheDocument();
    expect(screen.queryByText(/SIN_PERMISO/)).not.toBeInTheDocument();
  });
});

describe("T-14 · nuevo documento", () => {
  it("valida antes de enviar con foco en el primer error", async () => {
    const { user, pedidos } = montar();
    const dlg = await abrirNuevo(user);
    await user.click(within(dlg).getByRole("button", { name: "Crear documento" }));
    expect(await within(dlg).findByText("Elegí la sección del documento.")).toBeInTheDocument();
    expect(within(dlg).getByText("Elegí el tipo de documento.")).toBeInTheDocument();
    expect(within(dlg).getByText("Ingresá el título del documento.")).toBeInTheDocument();
    await waitFor(() => expect(within(dlg).getByLabelText("Sección")).toHaveFocus());
    expect(pedidosA(pedidos, "POST", /\/documentos$/)).toHaveLength(0);
  });

  it("cuenta el título en code points y rechaza más de 200", async () => {
    const { user, pedidos } = montar();
    const dlg = await abrirNuevo(user);
    await user.click(within(dlg).getByLabelText("Título"));
    await user.paste("😀".repeat(201));
    expect(within(dlg).getByText("201 / 200 caracteres")).toBeInTheDocument();
    await user.click(within(dlg).getByRole("button", { name: "Crear documento" }));
    expect(await within(dlg).findByText("El título puede tener hasta 200 caracteres (tiene 201).")).toBeInTheDocument();
    expect(pedidosA(pedidos, "POST", /\/documentos$/)).toHaveLength(0);
  });

  it("crea el documento y a continuación ofrece cargar la primera versión", async () => {
    let cuerpo: unknown = null;
    const { user } = montar({
      crear: (c) => {
        cuerpo = c;
        return { status: 201, body: CREADO };
      },
    });
    const boton = await screen.findByRole("button", { name: "Nuevo documento" });
    const dlg = await abrirNuevo(user);
    await user.selectOptions(within(dlg).getByLabelText("Sección"), "Autorizaciones");
    await user.selectOptions(within(dlg).getByLabelText("Tipo de documento"), "Manual de usuario");
    await user.type(within(dlg).getByLabelText("Título"), "  Circular nueva  ");
    await user.click(within(dlg).getByRole("button", { name: "Crear documento" }));
    const carga = await screen.findByRole("dialog", { name: "Cargar versión de «Circular nueva»" });
    expect(cuerpo).toEqual({ seccion_id: 1, tipo_documento_id: 40, titulo: "Circular nueva" });
    expect(within(carga).getByText(/Se creó el documento «Circular nueva»/)).toBeInTheDocument();
    expect(within(carga).getByLabelText("Archivo")).toHaveFocus();
    // Cancelar ("más tarde") devuelve el foco al botón que inició el flujo.
    await user.click(within(carga).getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(boton).toHaveFocus();
  });

  it("SECCION_INVALIDA se muestra junto a la sección, con foco", async () => {
    const { user } = montar({ crear: () => conCampo(422, "SECCION_INVALIDA", "La sección indicada no existe o no está activa.", "seccion_id") });
    const dlg = await abrirNuevo(user);
    await user.selectOptions(within(dlg).getByLabelText("Sección"), "Facturación");
    await user.selectOptions(within(dlg).getByLabelText("Tipo de documento"), "Normativa");
    await user.type(within(dlg).getByLabelText("Título"), "Algo");
    await user.click(within(dlg).getByRole("button", { name: "Crear documento" }));
    const seccion = within(dlg).getByLabelText("Sección");
    await waitFor(() => expect(seccion).toHaveAttribute("aria-invalid", "true"));
    expect(seccion).toHaveAccessibleDescription(/La sección indicada no existe o no está activa\./);
    await waitFor(() => expect(seccion).toHaveFocus());
  });
});

describe("T-14 · cargar versión", () => {
  it("valida el archivo al elegirlo (extensión y 20 MB) y no envía", async () => {
    const { user, pedidos } = montar();
    const dlg = await abrirCarga(user);
    const input = within(dlg).getByLabelText("Archivo");
    await user.upload(input, archivo("planilla.docx"));
    expect(within(dlg).getByText("Ese tipo de archivo no se admite. Elegí un PDF, JPG, PNG, CSV o TXT.")).toBeInTheDocument();
    await user.upload(input, archivo("enorme.pdf", 21 * 1024 * 1024));
    expect(within(dlg).getByText(/El archivo pesa 21 MB y el máximo es 20 MB/)).toBeInTheDocument();
    await user.type(within(dlg).getByLabelText("Vigente desde"), "2026-06-01");
    await user.click(within(dlg).getByRole("button", { name: "Cargar versión" }));
    await waitFor(() => expect(input).toHaveFocus());
    expect(pedidosA(pedidos, "POST", /\/versiones$/)).toHaveLength(0);
  });

  it("avisa que una imagen quedará Para revisión (sin OCR)", async () => {
    const { user } = montar();
    const dlg = await abrirCarga(user);
    await user.upload(within(dlg).getByLabelText("Archivo"), archivo("foto.PNG"));
    expect(within(dlg).getByText(/Es una imagen: AIMA todavía no puede leer texto de imágenes/)).toBeInTheDocument();
  });

  it("fechas: obligatoria, «hasta» no anterior y solapamiento detectado antes de enviar", async () => {
    const { user, pedidos } = montar();
    const dlg = await abrirCarga(user);
    await user.upload(within(dlg).getByLabelText("Archivo"), archivo("v3.pdf"));
    await user.click(within(dlg).getByRole("button", { name: "Cargar versión" }));
    expect(await within(dlg).findByText("Ingresá desde cuándo rige la versión.")).toBeInTheDocument();
    await user.type(within(dlg).getByLabelText("Vigente desde"), "2025-06-01");
    await user.type(within(dlg).getByLabelText(/Vigente hasta/), "2025-05-01");
    await user.click(within(dlg).getByRole("button", { name: "Cargar versión" }));
    expect(await within(dlg).findByText("«Vigente hasta» no puede ser anterior a «Vigente desde».")).toBeInTheDocument();
    await user.clear(within(dlg).getByLabelText(/Vigente hasta/));
    await user.type(within(dlg).getByLabelText(/Vigente hasta/), "2025-07-31");
    await user.click(within(dlg).getByRole("button", { name: "Cargar versión" }));
    expect(await within(dlg).findByText(/se superponen con la versión 1, vigente 01\/01\/2025 al 31\/12\/2025/)).toBeInTheDocument();
    expect(pedidosA(pedidos, "POST", /\/versiones$/)).toHaveLength(0);
  });

  it("anticipa el cierre automático, envía una sola vez con aria-busy e informa la versión cerrada", async () => {
    let soltar: (r: RespuestaSimulada) => void = () => undefined;
    let datos: FormData | null = null;
    const { user, pedidos } = montar({
      cargar: (_id, fd) => {
        datos = fd;
        return new Promise<RespuestaSimulada>((r) => {
          soltar = r;
        });
      },
    });
    const dlg = await abrirCarga(user);
    await user.upload(within(dlg).getByLabelText("Archivo"), archivo("manual-v3.pdf"));
    await user.type(within(dlg).getByLabelText("Vigente desde"), "2026-06-01");
    expect(
      await within(dlg).findByText("Al guardar, la versión 2 (vigente desde 01/01/2026) se cerrará automáticamente el 31/05/2026."),
    ).toBeInTheDocument();
    const enviar = within(dlg).getByRole("button", { name: "Cargar versión" });
    await user.click(enviar);
    await user.click(enviar);
    expect(enviar).toBeDisabled();
    expect(enviar).toHaveAttribute("aria-busy", "true");
    expect(dlg).toHaveAttribute("aria-busy", "true");
    expect(within(dlg).getByText(/Subiendo «manual-v3\.pdf»/)).toBeInTheDocument();
    expect(within(dlg).getByRole("progressbar", { name: "Subiendo el archivo" })).toBeInTheDocument();
    expect(within(dlg).getByRole("button", { name: "Cancelar" })).toBeDisabled();
    expect(pedidosA(pedidos, "POST", /\/versiones$/)).toHaveLength(1);
    const fd = datos as unknown as FormData;
    expect(fd.get("vigencia_desde")).toBe("2026-06-01");
    expect(fd.get("vigencia_hasta")).toBeNull();
    expect((fd.get("archivo") as File).name).toBe("manual-v3.pdf");
    await act(async () => {
      soltar({
        status: 201,
        body: {
          id: "2b000000-0000-4000-8000-000000000013",
          documento_id: DOC_MANUAL,
          numero: 3,
          vigencia_desde: "2026-06-01",
          vigencia_hasta: null,
          formato: "pdf",
          hash_sha256: "b".repeat(64),
          estado: "CARGADA",
          version_cerrada_id: V2_MANUAL.id,
        },
      });
    });
    const toast = await screen.findByText(/Versión 3 de «Manual de Circuitos SIA» cargada/);
    expect(toast).toHaveTextContent("La versión 2 se cerró automáticamente el 31/05/2026.");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    // Aviso persistente en el panel de versiones (se abre solo), hasta cerrarlo o cambiar de documento.
    const art = await tarjeta("Manual de Circuitos SIA");
    const aviso = await within(art).findByText("La versión 2 se cerró automáticamente el 31/05/2026 al cargar la versión 3.");
    expect(within(art).getByRole("button", { name: /Ocultar versiones/ })).toHaveAttribute("aria-expanded", "true");
    await user.click(within(art).getByRole("button", { name: "Cerrar aviso" }));
    expect(aviso).not.toBeInTheDocument();
  });

  it("el aviso de cierre automático se descarta al pasar a otro documento", async () => {
    const { user } = montar({
      cargar: () => ({
        status: 201,
        body: { id: "2b000000-0000-4000-8000-000000000013", documento_id: DOC_MANUAL, numero: 3, vigencia_desde: "2026-06-01", vigencia_hasta: null, formato: "pdf", hash_sha256: "b".repeat(64), estado: "CARGADA", version_cerrada_id: V2_MANUAL.id },
      }),
    });
    const dlg = await abrirCarga(user);
    await completarCarga(user, dlg, "manual-v3.pdf", "2026-06-01");
    const art = await tarjeta("Manual de Circuitos SIA");
    await within(art).findByText(/se cerró automáticamente el 31\/05\/2026 al cargar la versión 3/);
    await user.click(within(await tarjeta("Guía de internación")).getByRole("button", { name: /Ver versiones/ }));
    expect(within(art).queryByText(/al cargar la versión 3/)).not.toBeInTheDocument();
  });

  it.each([
    [
      "VIGENCIA_SOLAPADA",
      conCampo(409, "VIGENCIA_SOLAPADA", "La vigencia indicada se superpone con la versión 1 (dada de baja) del documento (desde 2025-01-01 hasta 2025-12-31).", "vigencia_desde"),
      "Vigente desde",
      /se superponen con la versión 1 \(dada de baja\), vigente 01\/01\/2025 al 31\/12\/2025/,
    ],
    ["ARCHIVO_DUPLICADO", conCampo(409, "ARCHIVO_DUPLICADO", "Este archivo ya fue cargado.", "archivo"), "Archivo", /ya está cargado como versión de algún documento/],
    ["413", conCampo(413, "ARCHIVO_DEMASIADO_GRANDE", "El archivo supera el tamaño máximo de 20 MB.", "archivo"), "Archivo", /supera los 20 MB/],
    ["FORMATO_NO_PERMITIDO", conCampo(422, "FORMATO_NO_PERMITIDO", "Formato no permitido.", "archivo"), "Archivo", /Ese tipo de archivo no se admite/],
    ["CONTENIDO_NO_COINCIDE", conCampo(422, "CONTENIDO_NO_COINCIDE", "No coincide.", "archivo"), "Archivo", /no corresponde a su extensión/],
  ])("%s del backend se muestra junto al campo, con foco", async (_n, respuesta, etiqueta, texto) => {
    const versiones = [version({ numero: 1, estado: "ARCHIVADA", vigencia_desde: "2025-01-01", vigencia_hasta: "2025-12-31" })];
    const { user } = montar({ cargar: () => respuesta, versiones: () => ({ status: 200, body: versiones }) });
    const dlg = await abrirCarga(user);
    await completarCarga(user, dlg);
    const campo = within(dlg).getByLabelText(etiqueta);
    await waitFor(() => expect(campo).toHaveAttribute("aria-invalid", "true"));
    expect(campo).toHaveAccessibleDescription(texto);
    await waitFor(() => expect(campo).toHaveFocus());
    expect(screen.getByRole("dialog", { name: /Cargar versión/ })).toBeInTheDocument();
  });

  it("VIGENCIA_SOLAPADA sin versiones conocidas usa el mensaje genérico (sin fechas ISO)", async () => {
    const { user } = montar({
      cargar: () =>
        conCampo(409, "VIGENCIA_SOLAPADA", "La vigencia indicada se superpone con la versión 7 del documento (desde 2025-01-01 hasta sin fecha de fin).", "vigencia_desde"),
      versiones: () => error(500, "X", "falla"),
    });
    const dlg = await abrirCarga(user);
    await completarCarga(user, dlg);
    const desde = within(dlg).getByLabelText("Vigente desde");
    await waitFor(() => expect(desde).toHaveAccessibleDescription(/se superponen con otra versión de este documento/));
    expect(dlg).not.toHaveTextContent("2025-01-01");
  });

  it("un error sin campo (500 de almacenamiento) va al aviso general del diálogo", async () => {
    const { user } = montar({ cargar: () => error(500, "ERROR_ALMACENAMIENTO", "No se pudo guardar el archivo. Intentá de nuevo en unos minutos.") });
    const dlg = await abrirCarga(user);
    await completarCarga(user, dlg);
    expect(await within(dlg).findByRole("alert")).toHaveTextContent("No se pudo guardar el archivo.");
  });
});

describe("T-14 · versiones y baja", () => {
  it("muestra las versiones y da de baja con una confirmación que explica ADR-009", async () => {
    let bajada = "";
    const { user } = montar({
      baja: (id) => {
        bajada = id;
        return { status: 200, body: { ...V2_MANUAL, estado: "ARCHIVADA" } };
      },
    });
    const art = await tarjeta("Manual de Circuitos SIA");
    const ver = within(art).getByRole("button", { name: "Ver versiones (2) de «Manual de Circuitos SIA»" });
    expect(ver).toHaveAttribute("aria-expanded", "false");
    await user.click(ver);
    expect(ver).toHaveAttribute("aria-expanded", "true");
    const tabla = await within(art).findByRole("table", { name: /Versiones de «Manual de Circuitos SIA»/ });
    expect(within(tabla).getAllByRole("row")).toHaveLength(3);
    expect(within(tabla).getByText("01/01/2025 al 31/12/2025")).toBeInTheDocument();
    await user.click(within(tabla).getByRole("button", { name: "Dar de baja la versión 2" }));
    const dlg = screen.getByRole("dialog", { name: "¿Dar de baja la versión 2?" });
    expect(dlg).toHaveTextContent("pasa a Archivada");
    expect(dlg).toHaveTextContent("el asistente deja de usarla");
    expect(dlg).toHaveTextContent("Sus fechas no cambian: el período desde 01/01/2026 sigue ocupado");
    expect(dlg).toHaveTextContent("Tampoco se podrá volver a subir el mismo archivo.");
    expect(within(dlg).getByRole("button", { name: "Cancelar" })).toHaveFocus(); // destructivo sin foco inicial
    await user.click(within(dlg).getByRole("button", { name: "Dar de baja la versión" }));
    expect(await screen.findByText(/Versión 2 de «Manual de Circuitos SIA» dada de baja: quedó Archivada/)).toBeInTheDocument();
    expect(bajada).toBe(V2_MANUAL.id);
  });

  it("Esc cierra la confirmación sin dar de baja y devuelve el foco", async () => {
    const { user, pedidos } = montar();
    const { boton } = await abrirBaja(user);
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(boton).toHaveFocus();
    expect(pedidosA(pedidos, "POST", /\/baja$/)).toHaveLength(0);
  });

  it("409 VERSION_EN_PROCESO se explica en el diálogo y se actualiza la lista", async () => {
    const { user, pedidos } = montar({ baja: () => error(409, "VERSION_EN_PROCESO", "La versión se está procesando. Esperá a que termine para darla de baja.") });
    const { dlg } = await abrirBaja(user);
    const antes = pedidosA(pedidos, "GET", /\/documentos\?/).length;
    await user.click(within(dlg).getByRole("button", { name: "Dar de baja la versión" }));
    expect(await within(dlg).findByRole("alert")).toHaveTextContent("Esperá a que termine para darla de baja. Actualizamos la lista");
    await waitFor(() => expect(pedidosA(pedidos, "GET", /\/documentos\?/).length).toBeGreaterThan(antes));
  });

  it("no ofrece la baja en versiones procesando ni archivadas", async () => {
    const { user } = montar({
      versiones: () => ({
        status: 200,
        body: [
          version({ id: "2b000000-0000-4000-8000-000000000031", numero: 2, estado: "PROCESANDO" }),
          version({ numero: 1, estado: "ARCHIVADA", vigencia_hasta: "2025-12-31" }),
        ],
      }),
    });
    const art = await tarjeta("Manual de Circuitos SIA");
    await user.click(within(art).getByRole("button", { name: /Ver versiones/ }));
    expect(await within(art).findByText("Se podrá dar de baja cuando termine de procesarse.")).toBeInTheDocument();
    expect(within(art).queryByRole("button", { name: /Dar de baja/ })).not.toBeInTheDocument();
    // El original se puede abrir en cualquier estado, también archivada.
    expect(within(art).getAllByRole("link", { name: /^Ver documento ?: Manual de Circuitos SIA, versión \d/ })).toHaveLength(2);
    expect(within(art).getByRole("link", { name: /versión 2/ })).toHaveAttribute(
      "href",
      "/api/v1/versiones/2b000000-0000-4000-8000-000000000031/original",
    );
  });
});

describe("T-14 · procesamiento", () => {
  it("se actualiza sola cada 5 s mientras hay versiones procesando y anuncia cuando terminan", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let n = 0;
    const procesando = documento({ ultima_version: version({ id: V2_MANUAL.id, numero: 2, estado: "PROCESANDO", vigencia_desde: "2026-01-01" }) });
    const { pedidos } = montar({ lista: () => ({ status: 200, body: pagina([++n < 3 ? procesando : documento()]) }) });
    expect(await screen.findByText(/Hay versiones procesándose/)).toBeInTheDocument();
    expect(screen.getByText("Procesando")).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(await screen.findByText("La versión 2 de «Manual de Circuitos SIA» quedó Indexada.")).toBeInTheDocument();
    expect(screen.queryByText(/Hay versiones procesándose/)).not.toBeInTheDocument();
    const lecturas = pedidosA(pedidos, "GET", /\/documentos\?/).length;
    expect(lecturas).toBe(3);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(15000);
    });
    expect(pedidosA(pedidos, "GET", /\/documentos\?/)).toHaveLength(lecturas); // sin versiones procesando no consulta
  });

  it("«Actualizar» vuelve a pedir la lista sin borrarla", async () => {
    const { user, pedidos } = montar();
    await tarjeta("Manual de Circuitos SIA");
    await user.click(screen.getByRole("button", { name: "Actualizar" }));
    await waitFor(() => expect(pedidosA(pedidos, "GET", /\/documentos\?/)).toHaveLength(2));
    expect(screen.getByRole("heading", { level: 3, name: "Manual de Circuitos SIA" })).toBeInTheDocument();
  });
});

describe("T-14 · accesibilidad (axe)", () => {
  it("lista con versiones abiertas", async () => {
    const { user } = montar();
    const art = await tarjeta("Manual de Circuitos SIA");
    await user.click(within(art).getByRole("button", { name: /Ver versiones/ }));
    await within(art).findByRole("table");
    await sinViolacionesAxe(document.body);
  });

  it("diálogo de nuevo documento con errores", async () => {
    const { user } = montar();
    const dlg = await abrirNuevo(user);
    await user.click(within(dlg).getByRole("button", { name: "Crear documento" }));
    await within(dlg).findByText("Elegí la sección del documento.");
    await sinViolacionesAxe(document.body);
  });

  it("diálogo de carga con error y aviso de imagen", async () => {
    const { user } = montar();
    const dlg = await abrirCarga(user);
    await user.upload(within(dlg).getByLabelText("Archivo"), archivo("foto.png"));
    await user.click(within(dlg).getByRole("button", { name: "Cargar versión" }));
    await within(dlg).findByText("Ingresá desde cuándo rige la versión.");
    await sinViolacionesAxe(document.body);
  });

  it("confirmación de baja", async () => {
    const { user } = montar();
    await abrirBaja(user);
    await sinViolacionesAxe(document.body);
  });
});

describe("Continuar la indexación (pedido del 2026-12-14)", () => {
  const BOTON = { name: "Continuar indexación de «Guía de internación»" };

  it("solo en las versiones Para revisión: un pedido, aviso y recarga de la lista", async () => {
    const pedidas: string[] = [];
    let listas = 0;
    const { user } = montar({
      lista: () => {
        listas += 1;
        return { status: 200, body: pagina(LISTA) };
      },
      reintento: (id) => {
        pedidas.push(id);
        return { status: 200, body: version({ id, documento_id: DOC_GUIA, estado: "CARGADA" }) };
      },
    });
    const boton = await screen.findByRole("button", BOTON);
    expect(screen.getAllByRole("button", { name: /^Continuar indexación/ })).toHaveLength(1);
    const antes = listas;
    await user.click(boton);
    expect(await screen.findByText(/volvió a la cola/)).toBeInTheDocument();
    expect(pedidas).toEqual(["2b000000-0000-4000-8000-000000000001"]);
    await waitFor(() => expect(listas).toBeGreaterThan(antes));
  });

  it("si el servidor lo rechaza, muestra el motivo y el botón sigue disponible", async () => {
    const { user } = montar({
      reintento: () => conCampo(409, "VERSION_NO_REINTENTABLE", "Solo se puede reintentar una versión Para revisión.", "estado"),
    });
    await user.click(await screen.findByRole("button", BOTON));
    expect(await screen.findByText(/Solo se puede reintentar/)).toBeInTheDocument();
    expect(await screen.findByRole("button", BOTON)).toBeEnabled();
  });
});
