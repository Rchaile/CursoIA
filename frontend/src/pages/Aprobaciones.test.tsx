/** T-24 · Pantalla 6 · Bandeja de aprobación de conocimiento (HU-06): lista, filtros, aprobar, rechazar, propias, 403/409 y axe. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { CATALOGOS_MOCK } from "../api/mocks/catalogos";
import { respuestaSugerenciaMock } from "../api/mocks/consultas";
import type { CasoConocimiento, Pagina, SesionYo } from "../api/tipos";
import { MSJ_CONOC } from "../conocimiento/mensajes";
import { backend, ID_CONSULTA, respuestaOk, sinViolacionesAxe } from "../test/consultas";
import { error, renderApp, sesion, simularFetch, ubicacion, type RespuestaSimulada } from "../test/utilidades";

const SESION_SUPERVISOR: SesionYo = sesion({
  usuario: { id: "00000000-0000-4000-8000-000000000002", nombre: "Supervisor Uno", login: "supervisor1" },
  perfil: { codigo: "SUPERVISOR", nombre: "Supervisor" },
  menu: ["consultas", "aprobaciones", "tablero"],
});
const SESION_REFERENTE: SesionYo = sesion({
  usuario: { id: "00000000-0000-4000-8000-000000000003", nombre: "Referente Uno", login: "referente1" },
  perfil: { codigo: "REFERENTE", nombre: "Referente" },
  menu: ["aprobaciones", "documentos"],
});

function caso(parcial: Partial<CasoConocimiento> = {}): CasoConocimiento {
  return {
    id: "5a000000-0000-4000-8000-000000001009",
    estado: "PENDIENTE_APROBACION",
    modulo_id: 1,
    pregunta_anonimizada: "El afiliado <DNI> no puede autorizar una práctica.",
    respuesta: "Verificá el padrón.\nLuego reenviá la autorización <b>ahora</b>.",
    consulta_numero: 1009,
    origen: "CORREGIDA",
    marca_codigo: null,
    autor: { id: "00000000-0000-4000-8000-000000000001", nombre: "Operador Uno" },
    es_propia: false,
    revisor: null,
    fecha_revision: null,
    motivo_rechazo: null,
    indexado: false,
    creado_en: "2026-12-03T14:20:00-03:00",
    ...parcial,
  };
}

const AJENO = caso();
const MANUAL = caso({ id: "5a000000-0000-4000-8000-000000001012", consulta_numero: 1012, origen: "MANUAL", marca_codigo: "RESOLUCION_MANUAL" });
const PROPIO = caso({ id: "5a000000-0000-4000-8000-000000001018", consulta_numero: 1018, es_propia: true, autor: { id: "x", nombre: "Supervisor Uno" } });

function pagina(items: CasoConocimiento[], total = items.length, numero = 1): Pagina<CasoConocimiento> {
  return { items, total, pagina: numero, tamano: 20 };
}

type R = RespuestaSimulada | Promise<RespuestaSimulada>;
interface Opciones {
  ruta?: string;
  sesion?: SesionYo;
  lista?: (url: string) => R;
  aprobar?: (id: string) => R;
  rechazar?: (id: string, cuerpo: { motivo: string }) => R;
}

function montar(o: Opciones = {}) {
  const sim = simularFetch(async (metodo, ruta, init, url) => {
    if (metodo === "GET" && ruta === "/sesion/yo") return { status: 200, body: o.sesion ?? SESION_SUPERVISOR };
    const cat = /^\/catalogos\/(\w+)$/.exec(ruta);
    if (metodo === "GET" && cat?.[1]) return { status: 200, body: CATALOGOS_MOCK[cat[1] as keyof typeof CATALOGOS_MOCK] ?? [] };
    if (metodo === "GET" && ruta === "/bandejas/aprobacion") return o.lista ? o.lista(url) : { status: 200, body: pagina([AJENO, MANUAL, PROPIO]) };
    const accion = /^\/conocimiento\/([^/]+)\/(aprobar|rechazar)$/.exec(ruta);
    if (accion?.[1] && metodo === "POST") {
      if (accion[2] === "aprobar") return o.aprobar ? o.aprobar(accion[1]) : { status: 200, body: caso({ estado: "APROBADA" }) };
      const cuerpo = JSON.parse(String(init.body)) as { motivo: string };
      return o.rechazar ? o.rechazar(accion[1], cuerpo) : { status: 200, body: caso({ estado: "RECHAZADA", motivo_rechazo: cuerpo.motivo }) };
    }
    return { status: 404, body: { error: { codigo: "NO_ENCONTRADO", mensaje: "No existe." } } };
  });
  const user = userEvent.setup();
  const app = renderApp(o.ruta ?? "/aprobaciones");
  return { ...sim, user, ...app };
}

const listas = (pedidos: { metodo: string; url: string }[]) => pedidos.filter((p) => p.metodo === "GET" && p.url.includes("/bandejas/aprobacion"));
const posts = (pedidos: { metodo: string; url: string }[], accion: string) => pedidos.filter((p) => p.metodo === "POST" && p.url.endsWith(`/${accion}`));

async function revisar(user: ReturnType<typeof userEvent.setup>, numero: number) {
  await user.click(await screen.findByRole("button", { name: new RegExp(`^(Revisar|Ver) el caso de la consulta n\\.º ${numero}$`) }));
  return screen.getByRole("region", { name: `Caso de la consulta n.º ${numero}` });
}

describe("Pantalla 6 · Bandeja de aprobación", () => {
  it("el menú del supervisor incluye la bandeja y apunta a /aprobaciones", async () => {
    montar();
    const menu = await screen.findByRole("navigation", { name: "Menú principal" });
    expect(within(menu).getByRole("link", { name: /Bandeja de aprobación/ })).toHaveAttribute("href", "/aprobaciones");
  });

  it("referente ve la bandeja", async () => {
    montar({ sesion: SESION_REFERENTE });
    expect(await screen.findByRole("heading", { level: 1, name: "Bandeja de aprobación" })).toBeInTheDocument();
    expect(await screen.findByRole("table")).toBeInTheDocument();
  });

  it("un perfil sin la entrada de menú no ve la lista (y la pantalla no pide nada)", async () => {
    const { pedidos } = montar({ sesion: sesion() });
    expect(await screen.findByText(MSJ_CONOC.sinPermiso)).toBeInTheDocument();
    expect(listas(pedidos)).toHaveLength(0);
    expect(screen.queryByRole("link", { name: /Bandeja de aprobación/ })).not.toBeInTheDocument();
  });

  it("lista los pendientes por defecto con las columnas del docs/08", async () => {
    const { pedidos } = montar();
    expect(await screen.findByText(MSJ_CONOC.cargando)).toBeInTheDocument();
    const tabla = await screen.findByRole("table");
    for (const col of ["Consulta n.º", "Módulo", "Marca y origen", "Autor", "Fecha", "Estado", "Indexación"]) {
      expect(within(tabla).getByRole("columnheader", { name: col })).toBeInTheDocument();
    }
    const filas = within(tabla).getAllByRole("row");
    expect(filas).toHaveLength(4);
    expect(await within(filas[1] as HTMLElement).findByText("SIA")).toBeInTheDocument();
    expect(within(filas[1] as HTMLElement).getByText("— · Sugerencia corregida")).toBeInTheDocument();
    expect(within(filas[2] as HTMLElement).getByText("Resolución manual · Resolución manual")).toBeInTheDocument();
    expect(within(filas[3] as HTMLElement).getByText("Supervisor Uno (vos)")).toBeInTheDocument();
    expect(within(filas[1] as HTMLElement).getByText("Pendiente de aprobación")).toBeInTheDocument();
    expect(new URL(listas(pedidos)[0]?.url ?? "", "http://x").searchParams.get("estado")).toBe("PENDIENTE_APROBACION");
    await sinViolacionesAxe(document.body);
  });

  it("un ?estado= inválido vuelve a Pendientes", async () => {
    const { pedidos } = montar({ ruta: "/aprobaciones?estado=INVENTADO" });
    await screen.findByRole("table");
    expect(new URL(listas(pedidos)[0]?.url ?? "", "http://x").searchParams.get("estado")).toBe("PENDIENTE_APROBACION");
    expect(screen.getByLabelText("Estado")).toHaveValue("PENDIENTE_APROBACION");
  });

  it("vacío, error con Reintentar y página fuera de rango", async () => {
    let falla = true;
    const { user } = montar({ lista: () => (falla ? error(500, "ERROR_INTERNO", "Algo falló") : { status: 200, body: pagina([]) }) });
    expect(await screen.findByText(MSJ_CONOC.errorLista)).toBeInTheDocument();
    falla = false;
    await user.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText(MSJ_CONOC.vacioPendientes)).toBeInTheDocument();
  });

  it("página fuera de rango ofrece volver a la primera", async () => {
    montar({ ruta: "/aprobaciones?pagina=5", lista: () => ({ status: 200, body: pagina([], 3, 5) }) });
    expect(await screen.findByText(MSJ_CONOC.paginaFueraDeRango)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ir a la página 1" })).toBeInTheDocument();
  });

  it("filtra por estado (URL + pedido) y muestra 'Pendiente de indexar' mientras indexado=false", async () => {
    const aprobado = caso({ estado: "APROBADA", indexado: false, revisor: { id: "r", nombre: "Referente Uno" }, fecha_revision: "2026-12-04T10:00:00-03:00" });
    const indexado = caso({ id: "5a000000-0000-4000-8000-000000001001", consulta_numero: 1001, estado: "APROBADA", indexado: true });
    const { user, pedidos, router } = montar({
      lista: (url) =>
        url.includes("estado=APROBADA") ? { status: 200, body: pagina([aprobado, indexado]) } : { status: 200, body: pagina([AJENO]) },
    });
    await screen.findByRole("table");
    await user.selectOptions(screen.getByLabelText("Estado"), "APROBADA");
    await user.click(screen.getByRole("button", { name: "Filtrar" }));
    await waitFor(() => expect(ubicacion(router)).toBe("/aprobaciones?estado=APROBADA"));
    const tabla = await screen.findByRole("table");
    expect(within(tabla).getByText("Pendiente de indexar")).toBeInTheDocument();
    expect(within(tabla).getByText("Indexado")).toBeInTheDocument();
    expect(listas(pedidos).some((p) => p.url.includes("estado=APROBADA"))).toBe(true);
    // Un caso aprobado no tiene acciones; el detalle explica que falta indexar.
    await revisar(user, 1009);
    expect(screen.getByText(MSJ_CONOC.explicacionIndexar)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Aprobar/ })).not.toBeInTheDocument();
    await sinViolacionesAxe(document.body);
  });

  it("el detalle muestra pregunta y respuesta como texto plano (sin interpretar HTML) y el motivo con marcadores", async () => {
    const rechazado = caso({ estado: "RECHAZADA", revisor: { id: "r", nombre: "Referente Uno" }, fecha_revision: "2026-12-04T10:00:00-03:00", motivo_rechazo: "Menciona a <DNI> y no aclara el circuito." });
    const { user, container } = montar({ ruta: "/aprobaciones?estado=RECHAZADA", lista: () => ({ status: 200, body: pagina([rechazado]) }) });
    const panel = await revisar(user, 1009);
    expect(container.querySelector("b")).toBeNull();
    expect(within(panel).getByText(/Luego reenviá la autorización <b>ahora<\/b>/)).toBeInTheDocument();
    expect(within(panel).getByText("Menciona a <DNI> y no aclara el circuito.")).toBeInTheDocument();
    expect(within(panel).getByText("El afiliado <DNI> no puede autorizar una práctica.")).toBeInTheDocument();
    expect(within(panel).getByText(/Referente Uno/)).toBeInTheDocument();
    expect(panel.querySelector("h2")).toHaveFocus();
  });

  it("valores nulos del backend (número, origen, nombres): fallbacks legibles y nunca 'null'", async () => {
    const nulo = caso({
      id: "5a000000-0000-4000-8000-000000001099",
      consulta_numero: null,
      origen: null,
      autor: { id: "a", nombre: null },
      estado: "RECHAZADA",
      revisor: { id: "r", nombre: null },
      fecha_revision: "2026-12-04T10:00:00-03:00",
    });
    const { user, container } = montar({ lista: () => ({ status: 200, body: pagina([nulo]) }) });
    const tabla = await screen.findByRole("table");
    expect(within(tabla).getByText("sin número")).toBeInTheDocument();
    expect(within(tabla).getByText("Usuario")).toBeInTheDocument();
    const panel = await (async () => {
      await user.click(screen.getByRole("button", { name: "Ver el caso de una consulta sin número" }));
      return screen.getByRole("region", { name: "Caso de una consulta sin número" });
    })();
    expect(within(panel).getAllByText(/Usuario/).length).toBeGreaterThan(0);
    expect(container.textContent).not.toMatch(/null|undefined/);
    await sinViolacionesAxe(document.body);
  });

  it("aprobar: confirmación, POST, toast con 'pendiente de indexar' y lista refrescada", async () => {
    let pendiente = true;
    const { user, pedidos } = montar({
      lista: () => ({ status: 200, body: pagina(pendiente ? [AJENO, MANUAL] : [MANUAL]) }),
      aprobar: () => {
        pendiente = false;
        return { status: 200, body: caso({ estado: "APROBADA", indexado: false }) };
      },
    });
    await revisar(user, 1009);
    await user.click(screen.getByRole("button", { name: /^Aprobar el caso/ }));
    const dialogo = screen.getByRole("dialog", { name: "¿Aprobar el caso de la consulta n.º 1009?" });
    expect(within(dialogo).getByRole("button", { name: "Cancelar" })).toHaveFocus();
    await sinViolacionesAxe(dialogo);
    await user.click(within(dialogo).getByRole("button", { name: "Aprobar caso" }));
    expect(await screen.findByText(MSJ_CONOC.aprobado(1009, false))).toBeInTheDocument();
    expect(posts(pedidos, "aprobar")).toHaveLength(1);
    expect(new Headers(pedidos.find((p) => p.url.endsWith("/aprobar"))?.init.headers).get("X-Requested-With")).toBe("XMLHttpRequest");
    await waitFor(() => expect(screen.queryByRole("button", { name: /^Revisar el caso de la consulta n\.º 1009$/ })).not.toBeInTheDocument());
    expect(listas(pedidos)).toHaveLength(2);
    expect(screen.queryByRole("region", { name: /^Caso de la consulta/ })).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("heading", { level: 2, name: "Casos pendientes de aprobación" })).toHaveFocus());
  });

  it("rechazar: motivo obligatorio con contador, validación previa y envío con el motivo", async () => {
    const { user, pedidos } = montar();
    await revisar(user, 1009);
    await user.click(screen.getByRole("button", { name: /^Rechazar el caso/ }));
    const dialogo = screen.getByRole("dialog", { name: "Rechazar el caso de la consulta n.º 1009" });
    const campo = within(dialogo).getByLabelText("Motivo del rechazo");
    expect(campo).toHaveFocus();
    expect(within(dialogo).getByText(MSJ_CONOC.avisoDatos)).toBeInTheDocument();
    expect(within(dialogo).getByText(/0 \/ 2\.000 caracteres/)).toBeInTheDocument();
    await user.click(within(dialogo).getByRole("button", { name: "Rechazar caso" }));
    expect(await within(dialogo).findByText(MSJ_CONOC.motivoObligatorio)).toBeInTheDocument();
    expect(campo).toHaveAttribute("aria-invalid", "true");
    expect(posts(pedidos, "rechazar")).toHaveLength(0);
    await user.type(campo, "   ");
    await user.click(within(dialogo).getByRole("button", { name: "Rechazar caso" }));
    expect(await within(dialogo).findByText(MSJ_CONOC.motivoObligatorio)).toBeInTheDocument();
    await user.clear(campo);
    await user.type(campo, "Falta aclarar el circuito.");
    expect(within(dialogo).getByText(/26 \/ 2\.000 caracteres/)).toBeInTheDocument();
    await user.click(within(dialogo).getByRole("button", { name: "Rechazar caso" }));
    expect(await screen.findByText(MSJ_CONOC.rechazado(1009))).toBeInTheDocument();
    const enviado = pedidos.find((p) => p.metodo === "POST" && p.url.endsWith("/rechazar"));
    expect(JSON.parse(String(enviado?.init.body))).toEqual({ motivo: "Falta aclarar el circuito." });
    expect(listas(pedidos)).toHaveLength(2);
  });

  it("rechazar: el 422 por datos personales se muestra junto al campo y no cierra el diálogo", async () => {
    const { user } = montar({
      rechazar: () => ({ status: 422, body: { error: { codigo: "MOTIVO_CON_DATOS_PERSONALES", mensaje: "texto del backend", campo: "motivo" } } }),
    });
    await revisar(user, 1009);
    await user.click(screen.getByRole("button", { name: /^Rechazar el caso/ }));
    const dialogo = screen.getByRole("dialog");
    await user.type(within(dialogo).getByLabelText("Motivo del rechazo"), "Es de Juan Pérez");
    await user.click(within(dialogo).getByRole("button", { name: "Rechazar caso" }));
    const campo = within(dialogo).getByLabelText("Motivo del rechazo");
    expect(await within(dialogo).findByText(MSJ_CONOC.motivoConDatos)).toBeInTheDocument();
    expect(campo).toHaveAttribute("aria-invalid", "true");
    expect(campo.getAttribute("aria-describedby")).toContain("-error");
    await waitFor(() => expect(campo).toHaveFocus());
    expect(dialogo).toHaveAttribute("open");
    await sinViolacionesAxe(dialogo);
  });

  it("rechazar: DATOS_INVALIDOS (422) usa el mensaje del backend en el campo", async () => {
    const { user } = montar({
      rechazar: () => ({ status: 422, body: { error: { codigo: "DATOS_INVALIDOS", mensaje: "El motivo no es válido.", campo: "motivo" } } }),
    });
    await revisar(user, 1009);
    await user.click(screen.getByRole("button", { name: /^Rechazar el caso/ }));
    await user.type(screen.getByLabelText("Motivo del rechazo"), "x");
    await user.click(screen.getByRole("button", { name: "Rechazar caso" }));
    expect(await screen.findByText("El motivo no es válido.")).toBeInTheDocument();
  });

  it("caso propio: botones deshabilitados con la explicación visible y vinculada", async () => {
    const { user, pedidos } = montar();
    const panel = await revisar(user, 1018);
    const aviso = within(panel).getByText(MSJ_CONOC.propia);
    expect(aviso).toBeVisible();
    for (const nombre of [/^Aprobar el caso/, /^Rechazar el caso/]) {
      const boton = within(panel).getByRole("button", { name: nombre });
      expect(boton).toBeDisabled();
      expect(boton).toHaveAccessibleDescription(MSJ_CONOC.propia.replace("ℹ ", ""));
      await user.click(boton);
    }
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(pedidos.filter((p) => p.metodo === "POST")).toHaveLength(0);
    await sinViolacionesAxe(document.body);
  });

  it("403 SEGREGACION_FUNCIONES llegado del backend: mensaje en español en el diálogo", async () => {
    const { user } = montar({ aprobar: () => error(403, "SEGREGACION_FUNCIONES", "texto crudo") });
    await revisar(user, 1009);
    await user.click(screen.getByRole("button", { name: /^Aprobar el caso/ }));
    await user.click(screen.getByRole("button", { name: "Aprobar caso" }));
    const alerta = await screen.findByRole("alert");
    expect(alerta).toHaveTextContent(MSJ_CONOC.segregacion("aprobar"));
    expect(screen.getByRole("dialog")).toHaveAttribute("open");
  });

  it("409 al aprobar: avisa que lo revisó otra persona y refresca la lista", async () => {
    let n = 0;
    const { user, pedidos } = montar({
      lista: () => ({ status: 200, body: pagina(++n === 1 ? [AJENO, MANUAL] : [MANUAL]) }),
      aprobar: () => error(409, "TRANSICION_INVALIDA", "El caso ya fue revisado."),
    });
    await revisar(user, 1009);
    await user.click(screen.getByRole("button", { name: /^Aprobar el caso/ }));
    await user.click(screen.getByRole("button", { name: "Aprobar caso" }));
    expect(await screen.findByText(MSJ_CONOC.yaRevisado)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("button", { name: /consulta n\.º 1009$/ })).not.toBeInTheDocument());
    expect(listas(pedidos)).toHaveLength(2);
    expect(screen.queryByRole("dialog", { name: /Aprobar/ })).not.toBeInTheDocument();
  });

  it("409 CONFLICTO_CONCURRENTE al rechazar: mismo aviso y refresco", async () => {
    const { user, pedidos } = montar({ rechazar: () => error(409, "CONFLICTO_CONCURRENTE", "Otra persona lo revisó.") });
    await revisar(user, 1009);
    await user.click(screen.getByRole("button", { name: /^Rechazar el caso/ }));
    await user.type(screen.getByLabelText("Motivo del rechazo"), "No sirve");
    await user.click(screen.getByRole("button", { name: "Rechazar caso" }));
    expect(await screen.findByText(MSJ_CONOC.yaRevisado)).toBeInTheDocument();
    await waitFor(() => expect(listas(pedidos)).toHaveLength(2));
  });
});

describe("Pantalla 3 · fuente de tipo CONOCIMIENTO", () => {
  it("se muestra como 'Caso resuelto · consulta n.º X'", async () => {
    backend({
      sugerencia: () =>
        respuestaOk({
          ...respuestaSugerenciaMock("OK"),
          texto_sugerido: "Seguí el procedimiento del caso anterior [C1].",
          fuentes: [{ ref: "C1", tipo: "CONOCIMIENTO", consulta_origen_numero: 4521 }],
        }),
    });
    renderApp(`/consultas/${ID_CONSULTA}`);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Pedir sugerencia" }));
    expect(await screen.findByText("Caso resuelto · consulta n.º 4521")).toBeInTheDocument();
    expect(screen.queryByText(/Caso aprobado/)).not.toBeInTheDocument();
  });

  it("sin número de origen, 'Caso resuelto por la mesa'", async () => {
    backend({
      sugerencia: () =>
        respuestaOk({ ...respuestaSugerenciaMock("OK"), texto_sugerido: "Ver [C1].", fuentes: [{ ref: "C1", tipo: "CONOCIMIENTO" }] }),
    });
    renderApp(`/consultas/${ID_CONSULTA}`);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Pedir sugerencia" }));
    expect(await screen.findByText("Caso resuelto por la mesa")).toBeInTheDocument();
  });
});
