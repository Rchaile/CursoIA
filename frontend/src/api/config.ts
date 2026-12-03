/** Mocks activos solo en `npm run dev` y salvo que se desactiven con VITE_USAR_MOCKS=false. */
export function usarMocks(): boolean {
  return import.meta.env.DEV && import.meta.env.VITE_USAR_MOCKS !== "false";
}
