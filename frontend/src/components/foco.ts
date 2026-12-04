/**
 * Foco al navegar en la SPA (WCAG 2.4.3).
 * En la carga inicial del documento no se mueve el foco: así el primer Tab llega al skip-link.
 * En las navegaciones internas (incluido el paso del ingreso a la primera pantalla), `<Pagina>`
 * mueve el foco al `<h1>` para que el lector de pantalla anuncie la nueva página.
 */
let huboNavegacionInterna = false;

export function marcarNavegacionInterna(): void {
  huboNavegacionInterna = true;
}

/** Devuelve si corresponde mover el foco al título y marca que la próxima vez sí corresponde. */
export function debeMoverFocoAlTitulo(): boolean {
  const mover = huboNavegacionInterna;
  huboNavegacionInterna = true;
  return mover;
}

/** Solo para tests: vuelve al estado de "documento recién cargado". */
export function reiniciarFocoParaTests(): void {
  huboNavegacionInterna = false;
}
