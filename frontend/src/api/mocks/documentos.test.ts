/** T-14 · El mock de documentación reproduce los casos de la demo sin backend. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ErrorApi } from "../client";
import {
  cargarVersionMock,
  crearDocumentoMock,
  darDeBajaVersionMock,
  listarDocumentosMock,
  listarVersionesMock,
  MOCK_PROCESO_MS,
  MOTIVO_REQUIERE_OCR,
  reiniciarDocumentosMock,
} from "./documentos";

async function correr<T>(p: Promise<T>): Promise<T | ErrorApi> {
  const r = p.catch((e: unknown) => e as ErrorApi);
  await vi.advanceTimersByTimeAsync(400);
  return r;
}

function archivo(nombre: string, contenido = "contenido sintético"): File {
  return new File([contenido], nombre);
}

async function documento(titulo: string): Promise<string> {
  const d = await correr(crearDocumentoMock({ seccion_id: 1, tipo_documento_id: 40, titulo }));
  if (d instanceof ErrorApi) throw d;
  return d.id;
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-04T12:00:00Z"));
  reiniciarDocumentosMock();
});
afterEach(() => {
  vi.useRealTimers();
});

describe("mock de documentos", () => {
  it("lista paginada con sección, última versión y una versión que se indexa sola", async () => {
    const p = await correr(listarDocumentosMock(1, 20));
    if (p instanceof ErrorApi) throw p;
    expect(p.total).toBe(5);
    const errores = p.items.find((d) => d.titulo === "Errores frecuentes del SIA");
    expect(errores?.seccion_nombre).toBe("Errores del sistema");
    expect(errores?.ultima_version?.estado).toBe("PROCESANDO");
    vi.advanceTimersByTime(MOCK_PROCESO_MS);
    const luego = await correr(listarDocumentosMock(1, 20));
    if (luego instanceof ErrorApi) throw luego;
    expect(luego.items.find((d) => d.titulo === "Errores frecuentes del SIA")?.ultima_version?.estado).toBe("INDEXADA");
  });

  it("alta y carga: Procesando → Indexada y cierre automático de la versión abierta", async () => {
    const id = await documento("Doc de prueba");
    const v1 = await correr(cargarVersionMock(id, { archivo: archivo("v1.pdf"), vigencia_desde: "2025-01-01" }));
    if (v1 instanceof ErrorApi) throw v1;
    expect(v1).toMatchObject({ numero: 1, estado: "CARGADA", version_cerrada_id: null });
    vi.advanceTimersByTime(MOCK_PROCESO_MS);
    const v2 = await correr(cargarVersionMock(id, { archivo: archivo("v2.pdf", "otro"), vigencia_desde: "2026-01-01" }));
    if (v2 instanceof ErrorApi) throw v2;
    expect(v2.version_cerrada_id).toBe(v1.id);
    const versiones = await correr(listarVersionesMock(id));
    if (versiones instanceof ErrorApi) throw versiones;
    expect(versiones.map((v) => [v.numero, v.vigencia_hasta])).toEqual([
      [2, null],
      [1, "2025-12-31"],
    ]);
  });

  it("errores: solapada, duplicado, 413, formato y título/sección inválidos", async () => {
    const id = await documento("Doc");
    await correr(cargarVersionMock(id, { archivo: archivo("a.pdf"), vigencia_desde: "2026-01-01", vigencia_hasta: "2026-06-30" }));
    const solapada = await correr(cargarVersionMock(id, { archivo: archivo("b.pdf", "b"), vigencia_desde: "2026-03-01" }));
    expect(solapada).toMatchObject({ status: 409, codigo: "VIGENCIA_SOLAPADA", campo: "vigencia_desde" });
    const dup = await correr(cargarVersionMock(id, { archivo: archivo("a.pdf"), vigencia_desde: "2027-01-01" }));
    expect(dup).toMatchObject({ status: 409, codigo: "ARCHIVO_DUPLICADO" });
    const grande = await correr(cargarVersionMock(id, { archivo: archivo("muy-grande.pdf"), vigencia_desde: "2027-01-01" }));
    expect(grande).toMatchObject({ status: 413, codigo: "ARCHIVO_DEMASIADO_GRANDE" });
    const formato = await correr(cargarVersionMock(id, { archivo: archivo("a.docx"), vigencia_desde: "2027-01-01" }));
    expect(formato).toMatchObject({ status: 422, codigo: "FORMATO_NO_PERMITIDO" });
    const seccion = await correr(crearDocumentoMock({ seccion_id: 99, tipo_documento_id: 40, titulo: "x" }));
    expect(seccion).toMatchObject({ status: 422, codigo: "SECCION_INVALIDA", campo: "seccion_id" });
  });

  it("una imagen queda Para revisión con el motivo del worker (sin OCR)", async () => {
    const id = await documento("Escaneo");
    const v = await correr(cargarVersionMock(id, { archivo: archivo("foto.png"), vigencia_desde: "2026-01-01" }));
    if (v instanceof ErrorApi) throw v;
    vi.advanceTimersByTime(MOCK_PROCESO_MS);
    const [r] = (await correr(listarVersionesMock(id))) as Awaited<ReturnType<typeof listarVersionesMock>>;
    expect(r).toMatchObject({ estado: "PARA_REVISION", motivo_revision: MOTIVO_REQUIERE_OCR });
  });

  it("baja: pasa a Archivada sin tocar fechas; no se admite en proceso ni dos veces", async () => {
    const id = await documento("Baja");
    const v = await correr(cargarVersionMock(id, { archivo: archivo("x.pdf"), vigencia_desde: "2026-01-01" }));
    if (v instanceof ErrorApi) throw v;
    vi.advanceTimersByTime(2000);
    expect(await correr(darDeBajaVersionMock(v.id))).toMatchObject({ status: 409, codigo: "VERSION_EN_PROCESO" });
    vi.advanceTimersByTime(MOCK_PROCESO_MS);
    const baja = await correr(darDeBajaVersionMock(v.id));
    expect(baja).toMatchObject({ estado: "ARCHIVADA", vigencia_desde: "2026-01-01", vigencia_hasta: null });
    expect(await correr(darDeBajaVersionMock(v.id))).toMatchObject({ status: 409, codigo: "VERSION_YA_DADA_DE_BAJA" });
  });
});
