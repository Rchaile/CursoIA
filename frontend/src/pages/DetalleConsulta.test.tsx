import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { respuestaSugerenciaMock, type EscenarioSugerencia } from "../api/mocks/consultas";
import type { ConsultaDetalle, SugerenciaRespuesta } from "../api/tipos";
import { MSJ } from "../consultas/mensajes";
import { backend, consultaDetalle, ID_CONSULTA, respuestaOk, SESION_SUPERVISOR, sinViolacionesAxe, type OpcionesBackend } from "../test/consultas";
import { error, renderApp, type RespuestaSimulada } from "../test/utilidades";

const RUTA = `/consultas/${ID_CONSULTA}`;

function panel() {
  return screen.getByRole("region", { name: "Sugerencia del asistente" });
}

/** Renderiza el detalle de una consulta ABIERTA y pide la sugerencia con la respuesta dada. */
async function pedirCon(sugerencia: OpcionesBackend["sugerencia"], consulta: Partial<ConsultaDetalle> = {}) {
  const lecturas = { n: 0 };
  const sim = backend({
    consulta: () => {
      lecturas.n += 1;
      return { status: 200, body: consultaDetalle(consulta) };
    },
    sugerencia,
  });
  const utils = renderApp(RUTA);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Pedir sugerencia" }));
  return { ...sim, ...utils, user, lecturas };
}

const escenario = (e: EscenarioSugerencia, previo?: "ABIERTA" | "PENDIENTE_SUGERENCIA") => () =>
  respuestaOk(respuestaSugerenciaMock(e, previo));

const postsSugerencia = (pedidos: { metodo: string; url: string; init: RequestInit }[]) =>
  pedidos.filter((p) => p.metodo === "POST" && p.url.endsWith("/sugerencias"));

describe("Pantalla 3 · Consulta con sugerencia", () => {
  it("el asunto es el título y aparece en las migas; sin asunto, solo el número", async () => {
    backend({ consulta: () => ({ status: 200, body: consultaDetalle({ asunto: "Rechazo B-412 con <DNI>" }) }) });
    renderApp(`/consultas/${ID_CONSULTA}`);
    expect(await screen.findByRole("heading", { level: 1, name: "Consulta #1024 · Rechazo B-412 con <DNI>" })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: /migas|ruta/i })).toHaveTextContent("Consulta #1024 · Rechazo B-412 con <DNI>");
  });

  it("muestra los datos de la consulta, el texto anonimizado y el original plegado", async () => {
    backend();
    renderApp(RUTA);
    expect(await screen.findByRole("heading", { level: 1, name: "Consulta #1024" })).toBeInTheDocument();
    const datos = screen.getByRole("region", { name: "Datos de la consulta" });
    expect(within(datos).getByText("Abierta")).toBeInTheDocument();
    expect(within(datos).getByText("10/08/2025")).toBeInTheDocument();
    expect(within(datos).getByText("Teléfono")).toBeInTheDocument();
    expect(within(datos).getByText("Filiales")).toBeInTheDocument();
    expect(within(datos).getByText("SIA")).toBeInTheDocument();
    expect(within(datos).getByText(/Datos ocultados: DNI \(1\)/)).toBeInTheDocument();
    expect(within(datos).getByText("Rechazo B-412 para el afiliado <DNI>.")).toBeInTheDocument();
    expect(within(datos).getByText("Ver texto original")).toBeInTheDocument();
    expect(screen.getByText(MSJ.sinPedir)).toBeInTheDocument();
    // ABIERTA: las acciones de resolución (T-22) recién aparecen con una sugerencia o tras EX-03.
    for (const nombre of ["Usar", "Corregir", "Resolver a mano", "Derivar a Nivel 2"]) {
      expect(screen.queryByRole("button", { name: nombre })).not.toBeInTheDocument();
    }
  });

  it("pedir sugerencia: carga con aria-busy y texto, sin doble envío, y muestra el resultado con foco", async () => {
    let liberar: (r: RespuestaSimulada) => void = () => undefined;
    const { pedidos } = await pedirCon(() => new Promise((r) => (liberar = r)));
    expect(screen.getByText("Buscando en la documentación vigente al 10/08/2025…")).toBeInTheDocument();
    expect(panel()).toHaveAttribute("aria-busy", "true");
    expect(screen.queryByRole("button", { name: "Pedir sugerencia" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cancelar" })).toBeInTheDocument();
    liberar(respuestaOk(respuestaSugerenciaMock("OK")));

    expect(await screen.findByText("Confianza: 81 % · alta")).toBeInTheDocument();
    expect(panel()).toHaveAttribute("aria-busy", "false");
    expect(screen.getByText(/para subsanar el rechazo B-412/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("heading", { level: 2, name: "Sugerencia del asistente" })).toHaveFocus());
    const posts = postsSugerencia(pedidos);
    expect(posts).toHaveLength(1);
    expect(posts[0]?.init.body).toBe("{}");
    expect(new Headers(posts[0]?.init.headers).get("X-Requested-With")).toBe("XMLHttpRequest");
    // El estado de la consulta se actualiza con el que devuelve el backend.
    expect(within(screen.getByRole("region", { name: "Datos de la consulta" })).getByText("En análisis")).toBeInTheDocument();
  });

  it("fuentes con documento · sección · versión · vigencia, versión actual (RF-11) y citas enlazadas", async () => {
    const { user } = await pedirCon(escenario("OK"));
    await screen.findByText("Confianza: 81 % · alta");
    expect(screen.getByText(MSJ.rf11(1, 2))).toBeInTheDocument();
    expect(screen.getByText("Manual de Circuitos SIA · Autorizaciones · v1 · vigencia 01/01/2025 al 31/12/2025")).toBeInTheDocument();
    expect(screen.getByText("Versión actual: v2")).toBeInTheDocument();
    expect(screen.getByText("Guía de uso SIA · Errores del sistema · v3 · vigencia desde 01/06/2024")).toBeInTheDocument();
    const citas = screen.getAllByRole("link", { name: "[F1]" });
    expect(citas).toHaveLength(2);
    await user.click(citas[0] as HTMLElement);
    const fuente = screen.getByText(/^Manual de Circuitos SIA/).closest("li");
    expect(fuente).toHaveFocus();
  });

  it("el texto del modelo se muestra como texto plano (sin interpretar HTML) y respeta saltos de línea", async () => {
    const malicioso: SugerenciaRespuesta = {
      ...respuestaSugerenciaMock("OK"),
      texto_sugerido: 'Primera línea <img src=x onerror="alert(1)"> [F1]\nSegunda <b>línea</b>',
    };
    const { container } = await pedirCon(() => respuestaOk(malicioso));
    await screen.findByText("Confianza: 81 % · alta");
    expect(container.querySelector("img:not(.cabecera__logo)")).toBeNull();
    expect(container.querySelector(".sugerencia b")).toBeNull();
    const texto = container.querySelector(".sugerencia__texto");
    expect(texto?.textContent).toContain('<img src=x onerror="alert(1)">');
    expect(texto?.textContent).toContain("\nSegunda <b>línea</b>");
    expect(texto).toHaveClass("texto-plano");
  });

  it("BAJA_CONFIANZA y CONFLICTO_FUENTES: avisos EX-07 y EX-05 y confianza con texto", async () => {
    await pedirCon(escenario("BAJA"));
    expect(await screen.findByText("Confianza: 42 % · baja")).toBeInTheDocument();
    expect(screen.getByText(MSJ.ex07)).toBeInTheDocument();
    expect(screen.getByText(MSJ.ex05)).toBeInTheDocument();
  });

  it("VERSION_NO_VIGENTE_A_LA_FECHA: aviso EX-06 con la versión más cercana y marca en la fuente", async () => {
    await pedirCon(escenario("EX06"));
    expect(await screen.findByText(MSJ.ex06(1, "2025-01-01", "2025-12-31"))).toBeInTheDocument();
    expect(screen.getByText(/v1, vigente 01\/01\/2025 al 31\/12\/2025/)).toBeInTheDocument();
    expect(screen.getByText("No vigente a la fecha del problema")).toBeInTheDocument();
    expect(screen.queryByText(MSJ.rf11(1, 2))).not.toBeInTheDocument();
  });

  it("Copiar: copia el texto sugerido y lo confirma en una región viva", async () => {
    // userEvent.setup() instala un portapapeles simulado en navigator.clipboard.
    const { user } = await pedirCon(escenario("OK"));
    await user.click(await screen.findByRole("button", { name: "Copiar" }));
    expect(await screen.findByText(MSJ.copiado)).toBeInTheDocument();
    expect(await navigator.clipboard.readText()).toBe(respuestaSugerenciaMock("OK").texto_sugerido);
  });

  it("muestra la última sugerencia guardada al abrir la consulta (GET)", async () => {
    backend({
      consulta: () => ({
        status: 200,
        body: consultaDetalle({
          estado: "EN_ANALISIS",
          sugerencias: [
            {
              id: "5d7e7d5e-0000-4000-8000-000000000001",
              creado_en: "2026-12-03T13:10:00+00:00",
              texto: "Adjuntá el Formulario F-60 [F1].",
              sin_informacion: false,
              confianza: 0.8,
              requiere_confirmacion: false,
              anonimizacion_ok: true,
              avisos: [],
              estado: "GENERADA",
              version_modelo: "qwen2.5:3b-instruct",
              fuentes: [
                { ref: "F1", tipo: "FRAGMENTO", fragmento_id: "f1", conocimiento_id: null, relevancia: 0.9, citada_por_modelo: true, documento: "Manual de Circuitos SIA", seccion: "Autorizaciones", version: 1, version_id: "v1", vigencia_desde: "2025-01-01", vigencia_hasta: "2025-12-31", version_actual: 2, vigente_a_la_fecha: true },
                { tipo: "FRAGMENTO", fragmento_id: "f2", conocimiento_id: null, relevancia: 0.5, citada_por_modelo: false, documento: "No citado", version: 1, version_id: "v9", vigencia_desde: "2025-01-01", vigencia_hasta: null },
              ],
            },
          ],
        }),
      }),
    });
    renderApp(RUTA);
    expect(await screen.findByText("Confianza: 80 % · alta")).toBeInTheDocument();
    expect(screen.getByText(/Adjuntá el Formulario F-60/)).toBeInTheDocument();
    // Al reabrir: cita enlazada, sección y aviso RF-11 con los campos nuevos de FuenteCitadaDetalle.
    expect(screen.getByRole("link", { name: "[F1]" })).toBeInTheDocument();
    expect(screen.getByText("Manual de Circuitos SIA · Autorizaciones · v1 · vigencia 01/01/2025 al 31/12/2025")).toBeInTheDocument();
    expect(screen.getByText("Versión actual: v2")).toBeInTheDocument();
    // Abre la versión citada (no la actual), en otra pestaña.
    const original = screen.getByRole("link", { name: /^Ver documento ?: Manual de Circuitos SIA, versión 1/ });
    expect(original).toHaveAttribute("href", "/api/v1/versiones/v1/original");
    expect(original).toHaveAttribute("target", "_blank");
    expect(screen.getByText(MSJ.rf11(1, 2))).toBeInTheDocument();
    expect(screen.queryByText(/No citado/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Pedir/ })).not.toBeInTheDocument();
  });

  it("supervisor: lee la consulta pero no puede pedir sugerencias", async () => {
    backend({ sesion: SESION_SUPERVISOR });
    renderApp(RUTA);
    expect(await screen.findByText(MSJ.sinPedir)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Pedir sugerencia" })).not.toBeInTheDocument();
    expect(screen.getByText("Ver texto original")).toBeInTheDocument();
  });

  it("sin violaciones de axe con la sugerencia", async () => {
    const { container } = await pedirCon(escenario("BAJA"));
    await screen.findByText("Confianza: 42 % · baja");
    await sinViolacionesAxe(container);
  });
});

describe("Pantalla 3b · Consulta sin sugerencia", () => {
  it("EX-03: banner sin jerga y Reintentar con reintento=true", async () => {
    const { pedidos, user } = await pedirCon(escenario("EX03"));
    expect(await screen.findByText(MSJ.ex03)).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Datos de la consulta" })).getByText("Pendiente de sugerencia")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Reintentar" }));
    await waitFor(() => expect(postsSugerencia(pedidos)).toHaveLength(2));
    expect(postsSugerencia(pedidos)[1]?.init.body).toBe(JSON.stringify({ reintento: true }));
  });

  it("EX-03 al abrir una consulta Pendiente de sugerencia (GET)", async () => {
    backend({ consulta: () => ({ status: 200, body: consultaDetalle({ estado: "PENDIENTE_SUGERENCIA" }) }) });
    renderApp(RUTA);
    expect(await screen.findByText(MSJ.ex03)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });

  it("EX-01: sin documentación, con el mensaje de docs/08", async () => {
    await pedirCon(escenario("EX01"));
    expect(await screen.findByText(MSJ.ex01)).toBeInTheDocument();
    expect(screen.queryByText(/Confianza/)).not.toBeInTheDocument();
  });

  it("EX-10: fuera de alcance, con el nombre del módulo", async () => {
    await pedirCon(escenario("EX10"), { modulo_id: 2, modulo_codigo: "FAR" });
    expect(await screen.findByText(MSJ.ex10("Farmacia"))).toBeInTheDocument();
  });

  it("EX-08: en revisión de anonimización, sin mostrar el texto", async () => {
    const { container } = await pedirCon(escenario("EX08"));
    expect(await screen.findByText(MSJ.ex08SinTexto)).toBeInTheDocument();
    expect(container.textContent).not.toContain("Juan Pérez");
    expect(screen.queryByRole("button", { name: "Copiar" })).not.toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Datos de la consulta" })).getByText("En revisión de anonimización")).toBeInTheDocument();
  });

  it("EX-08 desde Pendiente de sugerencia: permite volver a pedir", async () => {
    await pedirCon(escenario("EX08", "PENDIENTE_SUGERENCIA"), { estado: "ABIERTA" });
    expect(await screen.findByText(MSJ.ex08SinTexto)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Pedir sugerencia de nuevo" })).toBeInTheDocument();
  });

  it("entrada con anonimización incompleta: no se envió al asistente", async () => {
    await pedirCon(escenario("INCOMPLETA"));
    expect(await screen.findByText(MSJ.entradaIncompleta)).toBeInTheDocument();
  });

  it("entrada incompleta al abrir la consulta (GET)", async () => {
    backend({
      consulta: () => ({
        status: 200,
        body: consultaDetalle({ estado: "REVISION_ANONIMIZACION", anonimizacion: { completa: false, entidades: [], cantidades: {}, motivos: ["X"] } }),
      }),
    });
    renderApp(RUTA);
    expect(await screen.findByText(MSJ.entradaIncompleta)).toBeInTheDocument();
    expect(screen.getByText("Incompleta: requiere revisión")).toBeInTheDocument();
  });

  it("409 CONFLICTO_CONCURRENTE: mensaje claro y recarga la consulta", async () => {
    const { lecturas } = await pedirCon(() => error(409, "CONFLICTO_CONCURRENTE", "Otro usuario modificó la consulta."));
    expect(await screen.findByText(MSJ.conflictoConcurrente)).toBeInTheDocument();
    await waitFor(() => expect(lecturas.n).toBe(2));
  });

  it("409 ESTADO_NO_ADMITE_SUGERENCIA: mensaje claro y recarga la consulta", async () => {
    const { lecturas } = await pedirCon(() => error(409, "ESTADO_NO_ADMITE_SUGERENCIA", "La consulta no admite pedir una sugerencia en su estado actual."));
    expect(await screen.findByText(MSJ.estadoNoAdmite)).toBeInTheDocument();
    await waitFor(() => expect(lecturas.n).toBe(2));
  });

  it("429 y otros errores: mensaje en español y se puede volver a pedir", async () => {
    await pedirCon(() => error(429, "RATE_LIMIT", "x"));
    expect(await screen.findByText("Hiciste muchas solicitudes seguidas. Esperá un minuto.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Pedir sugerencia" })).toBeEnabled();
  });

  it("Cancelar la espera: avisa que la consulta sigue guardada y recarga", async () => {
    const { user, lecturas } = await pedirCon(
      (_cuerpo, init) =>
        new Promise((_r, rechazar) => {
          init.signal?.addEventListener("abort", () => rechazar(new DOMException("Abortado", "AbortError")));
        }),
    );
    await user.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(await screen.findByText(MSJ.cancelado)).toBeInTheDocument();
    await waitFor(() => expect(lecturas.n).toBe(2));
  });

  it("consulta inexistente (404) o id que no es UUID: página no encontrada", async () => {
    backend({ consulta: () => error(404, "NO_ENCONTRADO", "La consulta no existe.") });
    renderApp(RUTA);
    expect(await screen.findByRole("heading", { level: 1, name: "Página no encontrada" })).toBeInTheDocument();
  });

  it("id que no es UUID: página no encontrada sin pedir nada", async () => {
    const { pedidos } = backend();
    renderApp("/consultas/1024");
    expect(await screen.findByRole("heading", { level: 1, name: "Página no encontrada" })).toBeInTheDocument();
    expect(pedidos.some((p) => p.url.includes("/consultas/1024"))).toBe(false);
  });

  it("sin violaciones de axe en EX-03", async () => {
    const { container } = await pedirCon(escenario("EX03"));
    await screen.findByText(MSJ.ex03);
    await sinViolacionesAxe(container);
  });
});
