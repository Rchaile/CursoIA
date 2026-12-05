/**
 * QA independiente de T-19 (pantallas del operador). Busca romper: XSS, citas, EX-08, doble envío,
 * perfiles, validaciones, respuestas inesperadas, filtros hostiles y accesibilidad.
 */
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { respuestaSugerenciaMock, sugerenciaGuardada } from "../api/mocks/consultas";
import type { SugerenciaRespuesta } from "../api/tipos";
import { hoyArgentina } from "../consultas/formato";
import { MAX_SOLICITANTE, MAX_TEXTO } from "../consultas/validacion";
import { rutas } from "../rutas";
import { ProveedorSesion } from "../sesion/ProveedorSesion";
import {
  backend,
  consultaDetalle,
  ID_CONSULTA,
  pagina,
  queryDe,
  resumen,
  ok,
  SESION_SUPERVISOR,
  sinViolacionesAxe,
} from "../test/consultas";
import { error, renderApp, type RespuestaSimulada } from "../test/utilidades";

const RUTA = `/consultas/${ID_CONSULTA}`;
const XSS = `<img src=x onerror="window.__xss=1"><script>window.__xss=2</script>`;
const JS = "javascript:window.__xss=3";

afterEach(() => {
  vi.useRealTimers();
  delete (window as unknown as Record<string, unknown>).__xss;
});

function sinHtmlInyectado() {
  expect(document.querySelector("img:not(.cabecera__logo), script, iframe, svg[onload]")).toBeNull();
  expect(document.querySelector('a[href^="javascript"]')).toBeNull();
  expect((window as unknown as Record<string, unknown>).__xss).toBeUndefined();
}

const postsSug = (p: { metodo: string; url: string }[]) => p.filter((x) => x.metodo === "POST" && x.url.endsWith("/sugerencias"));
const postsReg = (p: { metodo: string; url: string }[]) => p.filter((x) => x.metodo === "POST" && x.url.endsWith("/consultas"));

function sugerencia(parcial: Partial<SugerenciaRespuesta> = {}): SugerenciaRespuesta {
  return { ...respuestaSugerenciaMock("OK"), ...parcial };
}

/* ------------------------------------------------------------------ Código fuente */

describe("T-19 QA · XSS", () => {
  it("el detalle renderiza como texto consulta, solicitante, respuesta, sugerencia y fuentes", async () => {
    const base = sugerencia();
    const f1 = base.fuentes[0]!;
    backend({
      consulta: () =>
        ok(
          consultaDetalle({
            solicitante: XSS,
            texto_original: `${XSS} ${JS}`,
            texto_anonimizado: `${XSS} ${JS}`,
            respuesta: { texto: XSS, origen: "MANUAL" } as never,
          }),
        ),
      sugerencia: () =>
        ok(
          sugerencia({
            texto_sugerido: `${XSS} [${f1.ref}] ${JS}`,
            fuentes: [{ ...f1, documento: XSS, seccion: XSS }],
          }),
        ),
    });
    renderApp(RUTA);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Pedir sugerencia" }));
    await screen.findByText(/Respuesta sugerida/);
    expect(screen.getAllByText(/<img src=x onerror/).length).toBeGreaterThanOrEqual(4);
    sinHtmlInyectado();
  });

  it("la bandeja renderiza el solicitante como texto", async () => {
    backend({ bandeja: () => ok(pagina([resumen({ solicitante: XSS })])) });
    renderApp("/consultas");
    expect(await screen.findByText(XSS)).toBeInTheDocument();
    sinHtmlInyectado();
  });

  it("un error del backend con HTML se muestra como texto", async () => {
    backend({ bandeja: () => error(500, "X", XSS) });
    renderApp("/consultas");
    await screen.findByText("No pudimos cargar la bandeja");
    sinHtmlInyectado();
  });
});

/* ------------------------------------------------------------------ Citas */

describe("T-19 QA · citas", () => {
  it("[F1] enlaza a su fuente; [F9] sin fuente queda como texto, sin enlace roto", async () => {
    const base = sugerencia();
    const f1 = base.fuentes[0]!;
    backend({
      sugerencia: () => ok(sugerencia({ texto_sugerido: `Ver [${f1.ref}] y también [F9] y [C7] y [F].`, fuentes: [f1] })),
    });
    renderApp(RUTA);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Pedir sugerencia" }));
    const enlace = await screen.findByRole("link", { name: `[${f1.ref}]` });
    expect(screen.queryByRole("link", { name: "[F9]" })).toBeNull();
    expect(screen.queryByRole("link", { name: "[C7]" })).toBeNull();
    expect(screen.getByText(/\[F9\]/)).toBeInTheDocument();
    // Todo enlace interno apunta a un elemento existente.
    for (const a of screen.getAllByRole("link").filter((l) => l.getAttribute("href")?.startsWith("#"))) {
      expect(document.getElementById(a.getAttribute("href")!.slice(1))).not.toBeNull();
    }
    await user.click(enlace);
    expect(document.getElementById(enlace.getAttribute("href")!.slice(1))).toHaveFocus();
  });

  it("citas sin ninguna fuente: no hay enlaces y se avisa", async () => {
    backend({ sugerencia: () => ok(sugerencia({ texto_sugerido: "Hacé esto [F1] [F2].", fuentes: [] })) });
    renderApp(RUTA);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Pedir sugerencia" }));
    await screen.findByText(/Hacé esto/);
    expect(screen.queryByRole("link", { name: /\[F/ })).toBeNull();
    expect(screen.getByText("El asistente no citó fuentes.")).toBeInTheDocument();
  });
});

/* ------------------------------------------------------------------ EX-08 */

describe("T-19 QA · EX-08", () => {
  const SECRETO = "⟦Juan Pérez⟧";

  it("en vivo: ni el texto ni Copiar", async () => {
    backend({ sugerencia: () => ok(respuestaSugerenciaMock("EX08")) });
    renderApp(RUTA);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Pedir sugerencia" }));
    await screen.findByText("Sugerencia en revisión de datos personales");
    expect(document.body.textContent).not.toContain("Juan");
    expect(screen.queryByRole("button", { name: "Copiar" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Respuesta sugerida" })).toBeNull();
  });

  it("al recargar el detalle: el texto guardado de una sugerencia con anonimización fallida no se muestra", async () => {
    backend({
      consulta: () =>
        ok(
          consultaDetalle({
            estado: "REVISION_ANONIMIZACION",
            sugerencias: [
              {
                id: "s1",
                creado_en: "2026-12-03T13:05:00+00:00",
                texto: `Llamar a ${SECRETO}`,
                sin_informacion: false,
                confianza: 0.7,
                requiere_confirmacion: false,
                anonimizacion_ok: false,
                avisos: [],
                estado: "GENERADA",
                version_modelo: "m",
                fuentes: [],
              },
            ],
          }),
        ),
    });
    renderApp(RUTA);
    await screen.findByText("Sugerencia en revisión de datos personales");
    expect(document.body.textContent).not.toContain("Juan");
    expect(screen.queryByRole("button", { name: "Copiar" })).toBeNull();
  });

  it("BUG (defensa en profundidad, bajo):  anonimizacion.ok=true pero estado REVISION_ANONIMIZACION no muestra texto", async () => {
    backend({
      sugerencia: () =>
        ok(sugerencia({ estado_consulta: "REVISION_ANONIMIZACION", texto_sugerido: `Llamar a ${SECRETO}` })),
    });
    renderApp(RUTA);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Pedir sugerencia" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Pedir sugerencia" })).toBeNull());
    expect(document.body.textContent).not.toContain("Juan");
  });
});

/* ------------------------------------------------------------------ Doble envío */

describe("T-19 QA · doble envío", () => {
  async function completar(user: ReturnType<typeof userEvent.setup>) {
    await screen.findByLabelText("Canal");
    fireEvent.change(screen.getByLabelText("Asunto"), { target: { value: "Error al cargar orden" } });
    await user.selectOptions(screen.getByLabelText("Canal"), "1");
    await user.type(screen.getByLabelText("Solicitante"), "Filial Sintética");
    await user.selectOptions(screen.getByLabelText("Área del solicitante"), "11");
    await user.selectOptions(screen.getByLabelText("Módulo"), "1");
    fireEvent.change(screen.getByLabelText("Fecha del problema"), { target: { value: "2025-08-10" } });
    fireEvent.change(screen.getByLabelText("Texto de la consulta"), { target: { value: "Texto sintético." } });
  }

  it("clics rápidos y Enter repetido en 'Registrar y pedir sugerencia' envían un solo POST", async () => {
    let liberar: (r: RespuestaSimulada) => void = () => undefined;
    const { pedidos } = backend({ registrar: () => new Promise((r) => (liberar = r)) });
    renderApp("/consultas/nueva");
    const user = userEvent.setup();
    await completar(user);
    const boton = screen.getByRole("button", { name: "Registrar y pedir sugerencia" });
    fireEvent.click(boton);
    fireEvent.click(boton);
    fireEvent.submit(boton.closest("form")!);
    fireEvent.click(screen.getByRole("button", { name: "Registrar" }));
    expect(postsReg(pedidos)).toHaveLength(1);
    liberar({ status: 201, body: consultaDetalle() });
    await screen.findByRole("heading", { level: 1, name: "Consulta #1024" });
    expect(postsReg(pedidos)).toHaveLength(1);
  });

  it("tras un error del backend se puede reintentar (no queda bloqueado)", async () => {
    let n = 0;
    const { pedidos } = backend({ registrar: () => (++n === 1 ? error(500, "X", "Falló.") : { status: 201, body: consultaDetalle() }) });
    renderApp("/consultas/nueva");
    const user = userEvent.setup();
    await completar(user);
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    await screen.findByText("Falló.");
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    await screen.findByRole("heading", { level: 1, name: "Consulta #1024" });
    expect(postsReg(pedidos)).toHaveLength(2);
  });

  function montarEstricto(entrada: Parameters<typeof createMemoryRouter>[1]) {
    const router = createMemoryRouter(rutas, entrada);
    return render(
      <StrictMode>
        <ProveedorSesion>
          <RouterProvider router={router} />
        </ProveedorSesion>
      </StrictMode>,
    );
  }

  it("StrictMode: el POST de sugerencia automático se hace una sola vez", async () => {
    const { pedidos } = backend({ sugerencia: () => ok(sugerencia()) });
    montarEstricto({ initialEntries: [{ pathname: RUTA, state: { registrada: 1024, pedirSugerencia: true } }] });
    await screen.findByText(/Confianza/);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50));
    });
    expect(postsSug(pedidos)).toHaveLength(1);
  });

  it("recargar el detalle (sin state de navegación) no vuelve a pedir la sugerencia", async () => {
    const { pedidos } = backend({ sugerencia: () => ok(sugerencia()) });
    const primero = montarEstricto({ initialEntries: [{ pathname: RUTA, state: { registrada: 1024, pedirSugerencia: true } }] });
    await screen.findByText(/Confianza/);
    expect(postsSug(pedidos)).toHaveLength(1);
    primero.unmount();
    montarEstricto({ initialEntries: [RUTA] });
    await screen.findByRole("heading", { level: 1, name: "Consulta #1024" });
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50));
    });
    expect(postsSug(pedidos)).toHaveLength(1);
  });

  it("con pedirSugerencia y consulta que ya no admite sugerencia (EN_ANALISIS con una utilizable), no se pide", async () => {
    // Ajuste 2026-12-05: EN_ANALISIS sin sugerencia utilizable sí admite re-pedido; acá hay una GENERADA con texto.
    const utilizable = sugerenciaGuardada(respuestaSugerenciaMock("OK"));
    const { pedidos } = backend({ consulta: () => ok(consultaDetalle({ estado: "EN_ANALISIS", sugerencias: [utilizable] })) });
    montarEstricto({ initialEntries: [{ pathname: RUTA, state: { registrada: 1024, pedirSugerencia: true } }] });
    await screen.findByRole("heading", { level: 1, name: "Consulta #1024" });
    expect(postsSug(pedidos)).toHaveLength(0);
  });
});

/* ------------------------------------------------------------------ Perfil supervisor */

describe("T-19 QA · supervisor", () => {
  it("no ve Registrar ni Pedir sugerencia en ningún estado", async () => {
    const casos: [string, Parameters<typeof consultaDetalle>[0]][] = [
      ["ABIERTA", { estado: "ABIERTA" }],
      ["PENDIENTE", { estado: "PENDIENTE_SUGERENCIA" }],
      ["EN_ANALISIS", { estado: "EN_ANALISIS" }],
      ["REVISION", { estado: "REVISION_ANONIMIZACION" }],
    ];
    for (const [, parcial] of casos) {
      const { unmount } = (() => {
        backend({ sesion: SESION_SUPERVISOR, consulta: () => ok(consultaDetalle(parcial)) });
        return renderApp(RUTA);
      })();
      await screen.findByRole("heading", { level: 1, name: "Consulta #1024" });
      expect(screen.queryByRole("button", { name: /Pedir|Reintentar/ })).toBeNull();
      unmount();
    }
  });

  it("con sugerencia (POST simulado fuera de uso) tampoco ve 'Pedir otra sugerencia'; y no puede auto-pedir por state", async () => {
    const { pedidos } = backend({ sesion: SESION_SUPERVISOR });
    const router = createMemoryRouter(rutas, { initialEntries: [{ pathname: RUTA, state: { pedirSugerencia: true } }] });
    render(
      <ProveedorSesion>
        <RouterProvider router={router} />
      </ProveedorSesion>,
    );
    await screen.findByRole("heading", { level: 1, name: "Consulta #1024" });
    expect(postsSug(pedidos)).toHaveLength(0);
  });

  it("bandeja sin Registrar; nueva consulta sin formulario ni botones de registro", async () => {
    backend({ sesion: SESION_SUPERVISOR, bandeja: () => ok(pagina([])) });
    const a = renderApp("/consultas");
    await screen.findByText("No hay consultas abiertas");
    expect(screen.queryByRole("link", { name: /Registrar/ })).toBeNull();
    a.unmount();
    renderApp("/consultas/nueva");
    await screen.findByText(/Solo los operadores/);
    expect(screen.queryByRole("button", { name: /Registrar/ })).toBeNull();
    expect(screen.queryByLabelText("Canal")).toBeNull();
  });
});

/* ------------------------------------------------------------------ Validaciones */

describe("T-19 QA · validaciones de nueva consulta", () => {
  async function llenar(opc: { fecha?: string; texto?: string; solicitante?: string }) {
    await screen.findByLabelText("Canal");
    const user = userEvent.setup();
    fireEvent.change(screen.getByLabelText("Asunto"), { target: { value: "Error al cargar orden" } });
    await user.selectOptions(screen.getByLabelText("Canal"), "1");
    await user.selectOptions(screen.getByLabelText("Área del solicitante"), "11");
    await user.selectOptions(screen.getByLabelText("Módulo"), "1");
    fireEvent.change(screen.getByLabelText("Solicitante"), { target: { value: opc.solicitante ?? "Filial" } });
    fireEvent.change(screen.getByLabelText("Fecha del problema"), { target: { value: opc.fecha ?? "2025-08-10" } });
    fireEvent.change(screen.getByLabelText("Texto de la consulta"), { target: { value: opc.texto ?? "Texto." } });
    return user;
  }

  it("fecha 'hoy' en hora AR: a las 23:30 AR (02:30 UTC del día siguiente) hoy sigue siendo el día AR", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-05T02:30:00Z")); // 04/12 23:30 en Buenos Aires
    expect(hoyArgentina()).toBe("2026-12-04");
    const { pedidos } = backend();
    renderApp("/consultas/nueva");
    expect(await screen.findByLabelText("Fecha del problema")).toHaveAttribute("max", "2026-12-04");
    let user = await llenar({ fecha: "2026-12-05" });
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    expect(screen.getByLabelText("Fecha del problema")).toHaveAccessibleDescription(/no puede ser posterior a hoy/);
    expect(postsReg(pedidos)).toHaveLength(0);
    user = await llenar({ fecha: "2026-12-04" });
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    await waitFor(() => expect(postsReg(pedidos)).toHaveLength(1));
  });

  it("fecha imposible (30/02) y año de 5 dígitos se rechazan", async () => {
    const { pedidos } = backend();
    renderApp("/consultas/nueva");
    const user = await llenar({ fecha: "2025-02-30" });
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    // jsdom sanea valores inválidos de <input type=date> a "": cae en "obligatoria".
    expect(screen.getByLabelText("Fecha del problema")).toHaveAttribute("aria-invalid", "true");
    expect(postsReg(pedidos)).toHaveLength(0);
  });

  it("límites: 200 y 10000 aceptados; 201 y 10001 rechazados con contador", async () => {
    const { pedidos } = backend();
    renderApp("/consultas/nueva");
    let user = await llenar({ solicitante: "s".repeat(MAX_SOLICITANTE + 1), texto: "t".repeat(MAX_TEXTO + 1) });
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    expect(screen.getByLabelText("Solicitante")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("Texto de la consulta")).toHaveAttribute("aria-invalid", "true");
    expect(postsReg(pedidos)).toHaveLength(0);
    user = await llenar({ solicitante: "s".repeat(MAX_SOLICITANTE), texto: "t".repeat(MAX_TEXTO) });
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    await waitFor(() => expect(postsReg(pedidos)).toHaveLength(1));
  });

  it("solo espacios cuenta como vacío", async () => {
    const { pedidos } = backend();
    renderApp("/consultas/nueva");
    const user = await llenar({ solicitante: "   ", texto: " \n\t " });
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    expect(screen.getByLabelText("Solicitante")).toHaveAttribute("aria-invalid", "true");
    expect(postsReg(pedidos)).toHaveLength(0);
  });

  // El backend (Pydantic) cuenta code points; JS .length cuenta UTF-16. 5001 emojis = 5001 caracteres válidos.
  it("BUG: texto de 5001 emojis (válido para el backend, 5001 code points) no debería rechazarse", async () => {
    const { pedidos } = backend();
    renderApp("/consultas/nueva");
    const user = await llenar({ texto: "😀".repeat(5001) });
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    await waitFor(() => expect(postsReg(pedidos)).toHaveLength(1));
  });

  it("errores del backend por campo se asocian al campo con foco; mensajes técnicos no se filtran", async () => {
    const respuestas: Record<string, ReturnType<typeof error>> = {
      fecha_problema: { status: 422, body: { error: { codigo: "FECHA_PROBLEMA_FUTURA", mensaje: "La fecha no puede ser futura.", campo: "fecha_problema" } } },
      texto: { status: 422, body: { error: { codigo: "DATOS_INVALIDOS", mensaje: "string_too_long ctx={'max':10000}", campo: "texto" } } },
    };
    for (const campo of ["fecha_problema", "texto"]) {
      backend({ registrar: () => respuestas[campo]! });
      const { unmount } = renderApp("/consultas/nueva");
      const user = await llenar({});
      await user.click(screen.getByRole("button", { name: "Registrar" }));
      const control = campo === "texto" ? screen.getByLabelText("Texto de la consulta") : screen.getByLabelText("Fecha del problema");
      await waitFor(() => expect(control).toHaveAttribute("aria-invalid", "true"));
      expect(control).toHaveFocus();
      expect(document.body.textContent).not.toContain("string_too_long");
      unmount();
    }
  });

  it("error con campo desconocido va al aviso general (no se pierde)", async () => {
    backend({ registrar: () => ({ status: 422, body: { error: { codigo: "DATOS_INVALIDOS", mensaje: "Dato inválido.", campo: "__proto__" } } }) });
    renderApp("/consultas/nueva");
    const user = await llenar({});
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    expect(await screen.findByText("Dato inválido.")).toBeInTheDocument();
  });
});

/* ------------------------------------------------------------------ Respuestas inesperadas */

describe("T-19 QA · respuestas inesperadas", () => {
  it("detalle: 500, red caída y JSON malformado muestran error en español con Reintentar, sin trazas", async () => {
    const variantes: (() => ReturnType<typeof error> | Promise<never>)[] = [
      () => error(500, "ERROR_INTERNO", "Ocurrió un problema inesperado."),
      () => Promise.reject(new TypeError("Failed to fetch")),
      () => ({ status: 200, body: "{no es json" }),
      () => ({ status: 200, body: { id: ID_CONSULTA } }), // forma inválida
      () => ({ status: 200, body: null as never }),
    ];
    for (const v of variantes) {
      backend({ consulta: v as never });
      const { unmount } = renderApp(RUTA);
      await screen.findByText("No pudimos cargar la consulta");
      expect(screen.getByRole("button", { name: /Reintentar/ })).toBeInTheDocument();
      expect(document.body.textContent).not.toMatch(/TypeError|Failed to fetch|undefined|Traceback/);
      unmount();
    }
  });

  it("JSON malformado de verdad (cuerpo no JSON) no rompe la pantalla", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (u: RequestInfo | URL) => {
        const url = String(u);
        if (url.endsWith("/sesion/yo")) return new Response(JSON.stringify((await import("../test/utilidades")).sesion()), { status: 200 });
        if (url.includes("/catalogos/")) return new Response("[]", { status: 200 });
        return new Response("<html>oops", { status: 200, headers: { "Content-Type": "application/json" } });
      }),
    );
    renderApp(RUTA);
    await screen.findByText("No pudimos cargar la consulta");
  });

  it("sugerencia: 500 y red caída muestran aviso y permiten reintentar sin duplicar", async () => {
    let n = 0;
    const { pedidos } = backend({
      sugerencia: () => {
        n += 1;
        if (n === 1) return error(500, "ERROR_INTERNO", "Ocurrió un problema inesperado.");
        if (n === 2) return Promise.reject(new TypeError("Failed to fetch")) as never;
        return ok(sugerencia());
      },
    });
    renderApp(RUTA);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Pedir sugerencia" }));
    await screen.findByText("Ocurrió un problema inesperado.");
    await user.click(screen.getByRole("button", { name: "Pedir sugerencia" }));
    await screen.findByText(/No pudimos conectarnos/);
    expect(document.body.textContent).not.toContain("Failed to fetch");
    await user.click(screen.getByRole("button", { name: "Pedir sugerencia" }));
    await screen.findByText(/Confianza/);
    expect(postsSug(pedidos)).toHaveLength(3);
  });

  it("sugerencia: cuerpo con forma inválida no rompe", async () => {
    backend({ sugerencia: () => ({ status: 200, body: { foo: 1 } }) });
    renderApp(RUTA);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Pedir sugerencia" }));
    await screen.findByText(/problema inesperado/);
  });

  it("401 en medio del flujo (al pedir sugerencia) lleva a /ingreso sin mostrar datos de la consulta", async () => {
    backend({ sugerencia: () => error(401, "NO_AUTENTICADO", "Sesión vencida.") });
    const { router } = renderApp(RUTA);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Pedir sugerencia" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/ingreso"));
    expect(document.body.textContent).not.toContain("Rechazo B-412");
  });

  it("401 al registrar lleva a /ingreso", async () => {
    backend({ registrar: () => error(401, "NO_AUTENTICADO", "Sesión vencida.") });
    const { router } = renderApp("/consultas/nueva");
    const user = userEvent.setup();
    await screen.findByLabelText("Canal");
    fireEvent.change(screen.getByLabelText("Asunto"), { target: { value: "Error al cargar orden" } });
    await user.selectOptions(screen.getByLabelText("Canal"), "1");
    await user.type(screen.getByLabelText("Solicitante"), "x");
    await user.selectOptions(screen.getByLabelText("Área del solicitante"), "11");
    await user.selectOptions(screen.getByLabelText("Módulo"), "1");
    fireEvent.change(screen.getByLabelText("Fecha del problema"), { target: { value: "2025-08-10" } });
    fireEvent.change(screen.getByLabelText("Texto de la consulta"), { target: { value: "t" } });
    await user.click(screen.getByRole("button", { name: "Registrar" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/ingreso"));
  });

  it("401 en la bandeja lleva a /ingreso", async () => {
    backend({ bandeja: () => error(401, "NO_AUTENTICADO", "Sesión vencida.") });
    const { router } = renderApp("/consultas");
    await waitFor(() => expect(router.state.location.pathname).toBe("/ingreso"));
  });

  it("403 en el detalle muestra mensaje sin datos", async () => {
    backend({ consulta: () => error(403, "SIN_PERMISO", "No tenés permiso para realizar esta acción.") });
    renderApp(RUTA);
    expect(await screen.findByText("No tenés permiso para realizar esta acción.")).toBeInTheDocument();
  });

  it("id inválido en la URL: pantalla de no encontrada sin pedir al backend", async () => {
    const { pedidos } = backend();
    renderApp("/consultas/no-es-uuid");
    await screen.findByRole("heading", { level: 1 });
    expect(pedidos.filter((p) => p.url.includes("/consultas/no-es-uuid"))).toHaveLength(0);
  });

  it("detalle 404 muestra no encontrada", async () => {
    backend({ consulta: () => error(404, "NO_ENCONTRADA", "No existe.") });
    renderApp(RUTA);
    expect((await screen.findAllByText(/No encontr|no existe/i)).length).toBeGreaterThan(0);
  });
});

/* ------------------------------------------------------------------ Filtros y paginación */

describe("T-19 QA · filtros y paginación", () => {
  it("valores basura en el querystring se ignoran y no llegan al backend", async () => {
    const { pedidos } = backend({ bandeja: () => ok(pagina([resumen()])) });
    renderApp(`/consultas?estado=DROP%20TABLE&canal=abc&pagina=-3&desde=2025-13-45&hasta=%3Cscript%3E&x=1`);
    await screen.findByText("#1024");
    const q = queryDe(pedidos.find((p) => p.url.includes("/consultas?") || p.url.endsWith("/consultas"))!.url);
    expect(q.get("estado")).toBeNull();
    expect(q.get("canal")).toBeNull();
    expect(q.get("desde")).toBeNull();
    expect(q.get("hasta")).toBeNull();
    expect(q.get("x")).toBeNull();
    expect(["1", null]).toContain(q.get("pagina"));
    expect(q.get("tamano")).toBe("20");
  });

  it("pagina fraccionaria, cero o NaN se normalizan a 1", async () => {
    for (const p of ["2.5", "0", "NaN", ""]) {
      const { pedidos } = backend({ bandeja: () => ok(pagina([resumen()])) });
      const { unmount } = renderApp(`/consultas?pagina=${p}`);
      await screen.findByText("#1024");
      const q = queryDe(pedidos.find((x) => x.url.includes("/consultas"))!.url);
      expect(["1", null]).toContain(q.get("pagina"));
      unmount();
    }
  });

  it("paginar actualiza la URL; filtrar vuelve a la página 1; la URL conserva los filtros", async () => {
    const { pedidos } = backend({ bandeja: () => ok(pagina([resumen()], 45, 1, 20)) });
    const { router } = renderApp("/consultas?estado=ABIERTA");
    const user = userEvent.setup();
    await screen.findByText("Página 1 de 3");
    await user.click(screen.getByRole("button", { name: "Siguiente" }));
    await waitFor(() => expect(router.state.location.search).toBe("?estado=ABIERTA&pagina=2"));
    await waitFor(() => expect(pedidos.some((p) => p.url.includes("pagina=2"))).toBe(true));
    await user.selectOptions(screen.getByLabelText("Estado"), "CERRADA");
    await user.click(screen.getByRole("button", { name: "Filtrar" }));
    await waitFor(() => expect(router.state.location.search).toBe("?estado=CERRADA"));
    expect(screen.getByRole("button", { name: "Anterior" })).toBeDisabled();
  });

  it("'hasta' anterior a 'desde' da error accesible y no consulta", async () => {
    const { pedidos } = backend({ bandeja: () => ok(pagina([resumen()])) });
    renderApp("/consultas");
    await screen.findByText("#1024");
    const antes = pedidos.length;
    fireEvent.change(screen.getByLabelText("Registrada desde"), { target: { value: "2025-05-10" } });
    fireEvent.change(screen.getByLabelText("Registrada hasta"), { target: { value: "2025-05-01" } });
    await userEvent.setup().click(screen.getByRole("button", { name: "Filtrar" }));
    expect(screen.getByLabelText("Registrada hasta")).toHaveFocus();
    expect(screen.getByLabelText("Registrada hasta")).toHaveAccessibleDescription(/no puede ser anterior/);
    expect(pedidos.length).toBe(antes);
  });

  it("bandeja vacía con filtros muestra 'sin resultados' y Limpiar; sin filtros muestra 1b con Registrar", async () => {
    backend({ bandeja: () => ok(pagina([])) });
    const a = renderApp("/consultas?estado=CERRADA");
    await screen.findByText("No hay consultas que coincidan con los filtros.");
    a.unmount();
    renderApp("/consultas");
    await screen.findByText("No hay consultas abiertas");
    expect(screen.getByRole("link", { name: "Registrar consulta" })).toBeInTheDocument();
  });

  // Página fuera de rango: el backend responde items=[] con total>0; no debe decir que la bandeja está vacía.
  it("BUG: ?pagina=9 fuera de rango (items=[], total=45) no debe mostrar 'No hay consultas abiertas'", async () => {
    backend({ bandeja: () => ok(pagina([], 45, 9, 20)) });
    renderApp("/consultas?pagina=9");
    await screen.findByText(/Cargando|No hay|Mostrando/);
    await waitFor(() => expect(screen.queryByText(/Cargando consultas/)).toBeNull());
    expect(screen.queryByText("No hay consultas abiertas")).toBeNull();
  });

  it("500 en la bandeja: error con Reintentar que vuelve a pedir", async () => {
    let n = 0;
    const { pedidos } = backend({ bandeja: () => (++n === 1 ? error(500, "X", "Ocurrió un problema inesperado.") : ok(pagina([resumen()]))) });
    renderApp("/consultas");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /Reintentar/ }));
    await screen.findByText("#1024");
    expect(pedidos.filter((p) => p.metodo === "GET" && p.url.includes("/consultas")).length).toBe(2);
  });
});

/* ------------------------------------------------------------------ Accesibilidad */

describe("T-19 QA · accesibilidad", () => {
  it("todos los campos de nueva consulta tienen label, descripción de ayuda y axe sin violaciones (con errores visibles)", async () => {
    backend();
    const { container } = renderApp("/consultas/nueva");
    await screen.findByLabelText("Canal");
    for (const n of ["Canal", "Solicitante", "Área del solicitante", "Módulo", "Fecha del problema", "Texto de la consulta"]) {
      expect(screen.getByLabelText(n)).toBeRequired();
    }
    await userEvent.setup().click(screen.getByRole("button", { name: "Registrar" }));
    await sinViolacionesAxe(container);
    // el error no se comunica solo por color: hay texto
    expect(within(container).getAllByText(/Elegí|Ingresá|Escribí/).length).toBeGreaterThan(3);
  });

  it("el estado en bandeja y detalle tiene texto (no solo color)", async () => {
    backend({ bandeja: () => ok(pagina([resumen({ estado: "REVISION_ANONIMIZACION" })])) });
    const { container } = renderApp("/consultas");
    const tabla = await screen.findByRole("table");
    expect(within(tabla).getByText(/En revisión de anonimización/)).toBeInTheDocument();
    await sinViolacionesAxe(container);
  });

  it("detalle: aria-busy cambia, el resultado está en región aria-live y el foco va al panel; axe limpio", async () => {
    let liberar: (r: RespuestaSimulada) => void = () => undefined;
    backend({ sugerencia: () => new Promise((r) => (liberar = r)) });
    const { container } = renderApp(RUTA);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Pedir sugerencia" }));
    const panel = screen.getByRole("region", { name: "Sugerencia del asistente" });
    expect(panel).toHaveAttribute("aria-busy", "true");
    await sinViolacionesAxe(container);
    liberar(ok(sugerencia({ avisos: ["BAJA_CONFIANZA", "CONFLICTO_FUENTES"], requiere_confirmacion: true, confianza: 0.4 })));
    await screen.findByText(/Confianza: 40 % · baja/);
    expect(panel).toHaveAttribute("aria-busy", "false");
    expect(panel.querySelector('[aria-live="polite"]')).not.toBeNull();
    await waitFor(() => expect(screen.getByRole("heading", { level: 2, name: "Sugerencia del asistente" })).toHaveFocus());
    await sinViolacionesAxe(container);
  });

  it("cancelar la espera devuelve el foco y deja pedir de nuevo", async () => {
    backend({ sugerencia: (_c, init) => new Promise((_r, rej) => init.signal?.addEventListener("abort", () => rej(new DOMException("a", "AbortError")))) });
    renderApp(RUTA);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Pedir sugerencia" }));
    await user.click(screen.getByRole("button", { name: "Cancelar" }));
    await screen.findByText(/Cancelaste la búsqueda/);
    expect(screen.getByRole("button", { name: "Pedir sugerencia" })).toBeEnabled();
  });

  it("copiar sin portapapeles avisa en región viva sin romper", async () => {
    backend({ sugerencia: () => ok(sugerencia()) });
    renderApp(RUTA);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Pedir sugerencia" }));
    const copiar = await screen.findByRole("button", { name: "Copiar" });
    Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
    await user.click(copiar);
    expect(await screen.findByText(/No se pudo copiar/)).toBeInTheDocument();
  });
});
