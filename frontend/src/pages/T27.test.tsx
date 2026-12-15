/** Pantallas 8 (Tablero) y 9 (Auditoría), T-27. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Faltantes, Indicadores, RegistroAuditoria, SesionYo } from "../api/tipos";
import { ID_CONSULTA, SESION_SUPERVISOR, sinViolacionesAxe } from "../test/consultas";
import { renderApp, sesion, simularFetch, type RespuestaSimulada } from "../test/utilidades";

const ERROR: RespuestaSimulada = { status: 500, body: { error: { codigo: "ERROR_INTERNO", mensaje: "Ocurrió un error." } } };

/* ------------------------------------------------------------------ Tablero */

const DATOS: Indicadores = {
  total: 10,
  por_estado: { EN_ANALISIS: 3, RESPONDIDA: 2, CERRADA: 5 },
  respondidas: 7,
  por_origen: { ACEPTADA: 4, CORREGIDA: 2, MANUAL: 1, NIVEL_2: 0 },
  minutos_medios_respuesta: 90,
  aceptadas: { cantidad: 4, porcentaje: 57.1 },
  derivadas: { cantidad: 1, porcentaje: 10 },
  reabiertas: { cantidad: 2, porcentaje: 20 },
};
const FALTANTES: Faltantes = {
  total: 1,
  items: [
    { consulta_id: ID_CONSULTA, numero: 1024, asunto: "Reintegro", estado: "EN_ANALISIS", motivo: "SIN_DOCUMENTACION", fecha: "2026-12-10T14:05:00Z" },
  ],
};

function tablero(ruta: string, indicadores: () => RespuestaSimulada, faltantes: Faltantes = FALTANTES, s: SesionYo = SESION_SUPERVISOR) {
  const urls: string[] = [];
  simularFetch(async (_m, r, _i, url) => {
    if (r === "/sesion/yo") return { status: 200, body: s };
    if (r.startsWith("/indicadores")) urls.push(url);
    if (r === "/indicadores") return indicadores();
    if (r === "/indicadores/faltantes") return { status: 200, body: faltantes };
    return { status: 404, body: { error: { codigo: "NO_ENCONTRADO", mensaje: "No existe." } } };
  });
  return { urls, ...renderApp(ruta) };
}

describe("Pantalla 8 · Tablero", () => {
  it("muestra los indicadores, los estados y las consultas sin documentación", async () => {
    const { container } = tablero("/tablero", () => ({ status: 200, body: DATOS }));
    expect(await screen.findByText("1,5 h")).toBeInTheDocument();
    expect(screen.getByText("57,1 %")).toBeInTheDocument();
    expect(screen.getByText("3 sin responder todavía")).toBeInTheDocument();
    expect(screen.getByText("2 de 10 consultas necesitaron otra respuesta")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Consulta #1024" })).toHaveAttribute("href", `/consultas/${ID_CONSULTA}`);
    expect(screen.getByText("No encontró documentación")).toBeInTheDocument();
    await sinViolacionesAxe(container);
  });

  it("el período elegido va en el pedido; invertido, avisa y no pide", async () => {
    const { urls } = tablero("/tablero?desde=2026-11-01&hasta=2026-11-30", () => ({ status: 200, body: DATOS }));
    await screen.findByText("1,5 h");
    expect(urls.every((u) => u.includes("desde=2026-11-01") && u.includes("hasta=2026-11-30"))).toBe(true);
    const antes = urls.length;
    const user = userEvent.setup();
    const desde = screen.getByLabelText("Registradas desde");
    await user.clear(desde);
    await user.type(desde, "2026-12-01");
    await user.click(screen.getByRole("button", { name: "Ver período" }));
    expect(screen.getByText(/no puede ser anterior/)).toBeInTheDocument();
    expect(urls).toHaveLength(antes);
  });

  it("sin consultas: mensaje de vacío; con error: Reintentar", async () => {
    let falla = true;
    const vacio = { ...DATOS, total: 0, respondidas: 0 };
    tablero("/tablero", () => (falla ? ERROR : { status: 200, body: vacio }), { total: 0, items: [] });
    await screen.findByText("No pudimos cargar el tablero");
    falla = false;
    await userEvent.setup().click(screen.getByRole("button", { name: /Reintentar/ }));
    expect(await screen.findByText(/No hay consultas registradas en este período/)).toBeInTheDocument();
  });

  it("otro perfil: aviso, sin pedir datos", async () => {
    const { urls } = tablero("/tablero", () => ({ status: 200, body: DATOS }), FALTANTES, sesion());
    expect(await screen.findByText("El tablero es para los supervisores.")).toBeInTheDocument();
    expect(urls).toHaveLength(0);
  });
});

/* ------------------------------------------------------------------ Auditoría */

const ID_USUARIO = "00000000-0000-4000-8000-000000000001";
const AUDITOR = sesion({ perfil: { codigo: "AUDITOR", nombre: "Auditor" }, menu: ["auditoria"] });

function registro(parcial: Partial<RegistroAuditoria> = {}): RegistroAuditoria {
  return {
    id: 1,
    usuario_id: ID_USUARIO,
    usuario_nombre: "Operador Uno",
    fecha_hora: "2026-12-10T14:05:00Z",
    ip: "10.0.0.1",
    accion: "CONSULTA_ESTADO_CAMBIADO",
    entidad: "consulta",
    entidad_id: ID_CONSULTA,
    valor_anterior: { estado: "ABIERTA" },
    valor_nuevo: { estado: "EN_ANALISIS", motivo_codigo: null },
    ...parcial,
  };
}

function auditoria(ruta: string, lista: () => RespuestaSimulada, s: SesionYo = AUDITOR) {
  const urls: string[] = [];
  simularFetch(async (_m, r, _i, url) => {
    if (r === "/sesion/yo") return { status: 200, body: s };
    if (r === "/auditoria/usuarios") return { status: 200, body: [{ id: ID_USUARIO, nombre: "Operador Uno" }] };
    if (r === "/auditoria") {
      urls.push(url);
      return lista();
    }
    return { status: 404, body: { error: { codigo: "NO_ENCONTRADO", mensaje: "No existe." } } };
  });
  return { urls, ...renderApp(ruta) };
}

const pagina = (items: RegistroAuditoria[], total = items.length, numero = 1): RespuestaSimulada => ({
  status: 200,
  body: { items, total, pagina: numero, tamano: 50 },
});

describe("Pantalla 9 · Auditoría", () => {
  it("muestra nombre, acción en lenguaje claro y detalle; sin usuario es Sistema", async () => {
    const sistema = registro({ id: 2, usuario_id: null, usuario_nombre: null, accion: "VERSION_PROCESADA", valor_anterior: null });
    const { container } = auditoria("/auditoria", () => pagina([registro(), sistema]));
    const tabla = await screen.findByRole("table");
    const [, primera, segunda] = within(tabla).getAllByRole("row");
    expect(primera).toHaveTextContent("Operador Uno");
    expect(primera).toHaveTextContent("Cambio de estado de la consulta");
    expect(primera).toHaveTextContent("Antes · Estado: ABIERTA");
    expect(primera).not.toHaveTextContent("Motivo");
    expect(segunda).toHaveTextContent("Sistema");
    await sinViolacionesAxe(container);
  });

  it("filtra por usuario y acción, y vuelve a la página 1", async () => {
    const { urls } = auditoria("/auditoria?pagina=2", () => pagina([registro()], 120, 2));
    await screen.findByRole("table");
    expect(urls[urls.length - 1]).toContain("pagina=2");
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText("Usuario"), await screen.findByRole("option", { name: "Operador Uno" }));
    await user.selectOptions(screen.getByLabelText("Acción"), "LOGIN_OK");
    await user.click(screen.getByRole("button", { name: "Filtrar" }));
    await screen.findByRole("table");
    expect(urls[urls.length - 1]).toContain(`usuario=${ID_USUARIO}`);
    expect(urls[urls.length - 1]).toContain("accion=LOGIN_OK");
    expect(urls[urls.length - 1]).toContain("pagina=1");
  });

  it("pagina con Anterior y Siguiente", async () => {
    const { urls } = auditoria("/auditoria", () => pagina([registro()], 120));
    await userEvent.setup().click(await screen.findByRole("button", { name: "Siguiente" }));
    await screen.findByRole("table");
    expect(urls[urls.length - 1]).toContain("pagina=2");
  });

  it("sin resultados ofrece limpiar; con error, reintentar; otro perfil no pide datos", async () => {
    const a = auditoria("/auditoria?accion=LOGOUT", () => pagina([]));
    expect(await screen.findByText("No hay registros con esos filtros.")).toBeInTheDocument();
    a.unmount();
    const b = auditoria("/auditoria", () => ERROR);
    expect(await screen.findByText("No pudimos cargar la auditoría")).toBeInTheDocument();
    b.unmount();
    const c = auditoria("/auditoria", () => pagina([registro()]), sesion());
    expect(await screen.findByText("La auditoría es para los auditores.")).toBeInTheDocument();
    expect(c.urls).toHaveLength(0);
  });
});
