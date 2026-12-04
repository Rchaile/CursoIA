import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";
import { limpiarCacheCatalogos } from "../api/catalogos";
import { reiniciarFocoParaTests } from "../components/foco";

/**
 * SHIM TEMPORAL, solo de tests. Con jsdom en Node 18.15 (el entorno actual), el `new Request(url, { signal })`
 * de react-router falla porque el `Request` de Node (undici) no acepta el AbortSignal de jsdom. Las rutas no
 * usan loaders, así que se descarta la señal del Request interno del router.
 * SACARLO cuando el entorno pase a Node 20 (`engines` y `.nvmrc` ya lo piden): borrar este bloque y
 * confirmar que `npm test` sigue en verde.
 */
const RequestNativo = globalThis.Request;
class RequestSinSenal extends RequestNativo {
  constructor(entrada: RequestInfo | URL, init?: RequestInit) {
    super(entrada, { ...init, signal: undefined });
  }
}
globalThis.Request = RequestSinSenal as typeof Request;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
  sessionStorage.clear();
  reiniciarFocoParaTests();
  limpiarCacheCatalogos();
});
