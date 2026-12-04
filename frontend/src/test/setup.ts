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

/**
 * jsdom no implementa `<dialog>.showModal()`/`close()`. Polyfill mínimo, solo de tests: abre/cierra con el
 * atributo `open`, emite `close`, y Escape emite `cancel` (cancelable) y cierra, como el navegador.
 * El "foco atrapado" real (inert del resto de la página) lo da el navegador; acá se prueba foco inicial y retorno.
 */
if (typeof HTMLDialogElement !== "undefined" && !HTMLDialogElement.prototype.showModal) {
  HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
    if (!this.hasAttribute("open")) return;
    this.removeAttribute("open");
    this.dispatchEvent(new Event("close"));
  };
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    const abierto = [...document.querySelectorAll("dialog[open]")].pop() as HTMLDialogElement | undefined;
    if (!abierto) return;
    const cancel = new Event("cancel", { cancelable: true });
    if (abierto.dispatchEvent(cancel)) abierto.close();
  });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
  sessionStorage.clear();
  reiniciarFocoParaTests();
  limpiarCacheCatalogos();
});
