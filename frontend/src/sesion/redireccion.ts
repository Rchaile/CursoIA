/**
 * Destino seguro tras el login (`/ingreso?volver=…`). Solo rutas internas de la SPA (OWASP A01,
 * open redirect). Se rechazan URLs absolutas (`https://…`), protocol-relative (`//otro.sitio`),
 * barras invertidas (`/\otro.sitio`, que los navegadores normalizan a `//`), esquemas
 * (`javascript:`) y caracteres de control.
 *
 * La validación se aplica a la ENTRADA y también al RESULTADO normalizado: `new URL()` resuelve
 * segmentos con puntos, así que `/.//evil.com`, `/a/..//evil.com` o `/%2e//evil.com` pasan las
 * guardas de entrada pero se normalizan a `//evil.com`. Además se revisan las versiones
 * decodificadas (`%2F%2F`, `%5C`…): si alguna no es segura, se rechaza (gana la más restrictiva).
 */
export const RUTA_INGRESO = "/ingreso";
const DESTINO_POR_DEFECTO = "/";
const LARGO_MAXIMO = 2000;
const MAX_DECODIFICACIONES = 3;

/** Reglas sobre un texto ya armado: ruta absoluta interna, sin `//` inicial, `\` ni control. */
function esRutaInterna(ruta: string): boolean {
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001f\u007f]/.test(ruta) || ruta.includes("\\")) return false;
  return ruta.startsWith("/") && !ruta.startsWith("//");
}

/** La ruta y todas sus versiones decodificadas tienen que ser internas. */
function esRutaInternaDecodificada(ruta: string): boolean {
  let actual = ruta;
  for (let i = 0; i <= MAX_DECODIFICACIONES; i++) {
    if (!esRutaInterna(actual)) return false;
    let siguiente: string;
    try {
      siguiente = decodeURIComponent(actual);
    } catch {
      return false; // secuencia % mal formada
    }
    if (siguiente === actual) return true;
    actual = siguiente;
  }
  // Sigue cambiando después de varias decodificaciones: sospechoso.
  return false;
}

export function rutaInternaSegura(valor: string | null | undefined): string {
  if (!valor || valor.length > LARGO_MAXIMO) return DESTINO_POR_DEFECTO;
  if (!esRutaInternaDecodificada(valor)) return DESTINO_POR_DEFECTO;
  let url: URL;
  const base = "http://aima.invalid";
  try {
    url = new URL(valor, base);
  } catch {
    return DESTINO_POR_DEFECTO;
  }
  if (url.origin !== base) return DESTINO_POR_DEFECTO;
  const resultado = `${url.pathname}${url.search}${url.hash}`;
  // Validación del resultado normalizado (segmentos con puntos ya resueltos).
  if (resultado.length > LARGO_MAXIMO || !esRutaInternaDecodificada(resultado)) return DESTINO_POR_DEFECTO;
  // No volver al propio ingreso (evita bucles).
  if (url.pathname === RUTA_INGRESO || url.pathname.startsWith(`${RUTA_INGRESO}/`)) return DESTINO_POR_DEFECTO;
  return resultado;
}

/** Arma `/ingreso?volver=<ruta>` para la ruta protegida que se pidió (misma regla que arriba). */
export function rutaIngresoConVuelta(rutaPedida: string): string {
  const destino = rutaInternaSegura(rutaPedida);
  if (destino === DESTINO_POR_DEFECTO || !esRutaInternaDecodificada(destino)) return RUTA_INGRESO;
  return `${RUTA_INGRESO}?${new URLSearchParams({ volver: destino }).toString()}`;
}
