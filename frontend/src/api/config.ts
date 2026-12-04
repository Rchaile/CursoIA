/**
 * Mocks activos solo en `npm run dev` y salvo que se desactiven con VITE_USAR_MOCKS=false.
 * Nunca en el build de producción ni en los tests (que simulan `fetch` para probar el cliente real).
 */
export function usarMocks(): boolean {
  return import.meta.env.DEV && import.meta.env.MODE !== "test" && import.meta.env.VITE_USAR_MOCKS !== "false";
}
