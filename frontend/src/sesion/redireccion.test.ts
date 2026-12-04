import { describe, expect, it } from "vitest";
import { rutaIngresoConVuelta, rutaInternaSegura } from "./redireccion";

describe("rutaInternaSegura (anti open redirect)", () => {
  it.each([
    ["/consultas", "/consultas"],
    ["/consultas/0b9c6f1e-1111-4222-8333-444455556666", "/consultas/0b9c6f1e-1111-4222-8333-444455556666"],
    ["/consultas?estado=ABIERTA#x", "/consultas?estado=ABIERTA#x"],
  ])("acepta la ruta interna %s", (entrada, esperado) => {
    expect(rutaInternaSegura(entrada)).toBe(esperado);
  });

  it.each([
    null,
    undefined,
    "",
    "https://malicioso.example/robar",
    "http://malicioso.example",
    "//malicioso.example",
    "/\\malicioso.example",
    "\\\\malicioso.example",
    "javascript:alert(1)",
    "consultas",
    "/consultas\n//malicioso.example",
    "/\tmalicioso",
    "/ingreso",
    "/ingreso?volver=/consultas",
    `/${"a".repeat(2001)}`,
    // Revisión T-10: segmentos con puntos que new URL() normaliza a //evil.com, y codificados.
    "/.//evil.com",
    "/a/..//evil.com",
    "/%2e//evil.com",
    "/%2e%2e//evil.com",
    "/./\\evil.com",
    "/%5Cevil.com",
    "/%2F%2Fevil.com",
    "/%252F%252Fevil.com",
    "/%E0%A4%A",
  ])("rechaza %s y vuelve a /", (entrada) => {
    expect(rutaInternaSegura(entrada)).toBe("/");
  });

  it("arma /ingreso?volver= solo con rutas internas", () => {
    expect(rutaIngresoConVuelta("/consultas/nueva")).toBe("/ingreso?volver=%2Fconsultas%2Fnueva");
    expect(rutaIngresoConVuelta("/")).toBe("/ingreso");
    expect(rutaIngresoConVuelta("//malicioso.example")).toBe("/ingreso");
    expect(rutaIngresoConVuelta("/.//evil.com")).toBe("/ingreso");
    expect(rutaIngresoConVuelta("/a/..//evil.com")).toBe("/ingreso");
    expect(rutaIngresoConVuelta("/%2F%2Fevil.com")).toBe("/ingreso");
  });
});
