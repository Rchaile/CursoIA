/** T-14 · Reglas locales de la pantalla 7: archivo (ADR-010), vigencias (ADR-009) y estados/motivos. */
import { describe, expect, it } from "vitest";
import type { VersionResumen } from "../api/tipos";
import { formatearTamano, TAMANO_MAX_BYTES, validarArchivo, MSJ_ARCHIVO, esImagen } from "./archivo";
import { admiteBaja, datosEstadoVersion, enProceso, textoMotivo } from "./estados";
import { diaAnterior, numeroVersionSolapada, planificarVigencia } from "./vigencia";

function archivo(nombre: string, bytes: number): File {
  const f = new File(["x"], nombre);
  Object.defineProperty(f, "size", { value: bytes });
  return f;
}

function version(numero: number, desde: string, hasta: string | null, estado: VersionResumen["estado"] = "INDEXADA"): VersionResumen {
  return {
    id: `v${numero}`,
    documento_id: "d",
    numero,
    vigencia_desde: desde,
    vigencia_hasta: hasta,
    formato: "pdf",
    hash_sha256: "0".repeat(64),
    estado,
    motivo_revision: null,
    creado_en: "2026-12-01T12:00:00+00:00",
  };
}

describe("validarArchivo", () => {
  it("acepta los cinco formatos de ADR-010 sin importar mayúsculas", () => {
    for (const n of ["a.pdf", "b.JPG", "c.jpeg", "d.png", "e.csv", "f.TXT"]) expect(validarArchivo(archivo(n, 10))).toBeUndefined();
  });
  it("rechaza otra extensión, sin extensión, vacío y más de 20 MB", () => {
    expect(validarArchivo(archivo("a.docx", 10))).toBe(MSJ_ARCHIVO.formato);
    expect(validarArchivo(archivo("pdf", 10))).toBe(MSJ_ARCHIVO.formato);
    expect(validarArchivo(archivo("a.pdf", 0))).toBe(MSJ_ARCHIVO.vacio);
    expect(validarArchivo(archivo("a.pdf", TAMANO_MAX_BYTES))).toBeUndefined();
    expect(validarArchivo(archivo("a.pdf", TAMANO_MAX_BYTES + 1))).toMatch(/pesa 20,1 MB y el máximo es 20 MB/);
    expect(validarArchivo(archivo("a.pdf", 21 * 1024 * 1024))).toMatch(/pesa 21 MB y el máximo/);
    expect(validarArchivo(null)).toBe(MSJ_ARCHIVO.falta);
  });
  it("formatea tamaños y detecta imágenes", () => {
    expect(formatearTamano(512)).toBe("512 B");
    expect(formatearTamano(2048)).toBe("2 KB");
    expect(formatearTamano(Math.round(2.4 * 1024 * 1024))).toBe("2,4 MB");
    expect(esImagen("x.PNG")).toBe(true);
    expect(esImagen("x.pdf")).toBe(false);
  });
});

describe("planificarVigencia (misma regla que el backend)", () => {
  const existentes = [version(1, "2025-01-01", "2025-12-31"), version(2, "2026-01-01", null)];

  it("cierra la versión abierta el día anterior si la nueva empieza después y no trae fin", () => {
    const p = planificarVigencia(existentes, "2026-06-01", null);
    expect(p.solapada).toBeNull();
    expect(p.aCerrar?.numero).toBe(2);
    expect(p.nuevoHasta).toBe("2026-05-31");
  });
  it("detecta el solapamiento con una versión cerrada, incluso archivada (ADR-009)", () => {
    const archivada = [version(1, "2025-01-01", "2025-12-31", "ARCHIVADA"), version(2, "2026-01-01", null)];
    const p = planificarVigencia(archivada, "2025-06-01", "2025-07-01");
    expect(p.solapada?.version.numero).toBe(1);
  });
  it("una nueva con fin explícito no cierra la abierta y choca con ella", () => {
    const p = planificarVigencia(existentes, "2026-06-01", "2026-12-31");
    expect(p.aCerrar).toBeNull();
    expect(p.solapada?.version.numero).toBe(2);
  });
  it("una nueva que empieza el mismo día que la abierta se solapa", () => {
    expect(planificarVigencia(existentes, "2026-01-01", null).solapada?.version.numero).toBe(2);
  });
  it("sin versiones no hay nada que cerrar ni solapar", () => {
    expect(planificarVigencia([], "2026-01-01", null)).toEqual({ aCerrar: null, nuevoHasta: null, solapada: null });
  });
  it("diaAnterior cruza meses y años bisiestos", () => {
    expect(diaAnterior("2024-03-01")).toBe("2024-02-29");
    expect(diaAnterior("2026-01-01")).toBe("2025-12-31");
  });
});

describe("estados y motivos", () => {
  it("mapea los estados acordados con texto e ícono", () => {
    expect(datosEstadoVersion("CARGADA").etiqueta).toBe("Procesando");
    expect(datosEstadoVersion("PROCESANDO").etiqueta).toBe("Procesando");
    expect(datosEstadoVersion("INDEXADA").etiqueta).toBe("Indexada");
    expect(datosEstadoVersion("PARA_REVISION").etiqueta).toBe("Para revisión");
    expect(datosEstadoVersion("ARCHIVADA").etiqueta).toBe("Archivada");
    expect(enProceso("CARGADA") && enProceso("PROCESANDO") && !enProceso("INDEXADA")).toBe(true);
    expect(admiteBaja("PROCESANDO") || admiteBaja("ARCHIVADA")).toBe(false);
    expect(admiteBaja("INDEXADA") && admiteBaja("PARA_REVISION") && admiteBaja("CARGADA")).toBe(true);
  });
  it("muestra el texto del worker tal cual y solo traduce un código crudo (nunca lo muestra)", () => {
    expect(textoMotivo("No se encontró el archivo de la versión.")).toBe("No se encontró el archivo de la versión.");
    expect(textoMotivo("REQUIERE_OCR")).toBe("El archivo es una imagen o un PDF escaneado: no se puede leer el texto.");
    expect(textoMotivo("CODIGO_NUEVO")).toBe("El documento necesita revisión.");
    expect(textoMotivo(null)).toBe("El documento necesita revisión.");
    // Ajuste 2026-12-05: el worker antepone la página del problema; se muestra tal cual.
    expect(textoMotivo("Página 3: el documento no tiene texto para indexar.")).toBe("Página 3: el documento no tiene texto para indexar.");
  });
});

describe("mensaje de VIGENCIA_SOLAPADA del backend", () => {
  it("el backend sigue redactándolo como espera numeroVersionSolapada", async () => {
    // Lee el código del backend (los tests corren en Node). Si falla, cambió la redacción en
    // documentacion/service.py: ajustar `numeroVersionSolapada`. Sin @types/node: import por variable.
    const modulo = "node:fs";
    const fs = (await import(/* @vite-ignore */ modulo)) as { readFileSync: (ruta: string, codificacion: "utf-8") => string };
    // Vitest corre con cwd = frontend/ (también con `npm --prefix frontend test`).
    const cwd = (globalThis as unknown as { process: { cwd: () => string } }).process.cwd();
    const servicioDocumentacion = fs.readFileSync(`${cwd}/../backend/app/modules/documentacion/service.py`, "utf-8");
    expect(servicioDocumentacion).toContain('f"La vigencia indicada se superpone con la versión {v.numero}{baja} del documento "');
    expect(servicioDocumentacion).toContain('baja = " (dada de baja)" if');
  });
  it("extrae el número del mensaje real (con y sin «dada de baja») y no inventa otro", () => {
    expect(numeroVersionSolapada("La vigencia indicada se superpone con la versión 3 del documento (desde 2025-01-01 hasta sin fecha de fin).")).toBe(3);
    expect(numeroVersionSolapada("La vigencia indicada se superpone con la versión 12 (dada de baja) del documento (desde 2024-03-01 hasta 2024-12-31).")).toBe(12);
    expect(numeroVersionSolapada("La vigencia indicada se superpone con otra versión.")).toBeNull();
  });
});
