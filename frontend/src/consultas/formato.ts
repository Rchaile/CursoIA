/** Formatos de fecha de las pantallas de consultas. Hora de la obra social: Argentina (docs/05). */

const ZONA = "America/Argentina/Buenos_Aires";

/** Hoy en Argentina como AAAA-MM-DD (tope de la fecha del problema, igual que el backend). */
export function hoyArgentina(ahora: Date = new Date()): string {
  // formatToParts: el formato de "en-CA" cambió entre versiones de ICU; las partes no.
  const partes = new Intl.DateTimeFormat("en-US", { timeZone: ZONA, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(ahora);
  const parte = (tipo: Intl.DateTimeFormatPartTypes) => partes.find((p) => p.type === tipo)?.value ?? "";
  return `${parte("year")}-${parte("month")}-${parte("day")}`;
}

/** "2025-08-10" → "10/08/2025". Sin `Date` para no correr el día por zona horaria. */
export function formatearFecha(fecha: string | null | undefined): string {
  if (!fecha) return "—";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(fecha);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : fecha;
}

/** ISO con zona → "10/08/2025 14:05" en hora de Argentina. */
export function formatearFechaHora(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("es-AR", {
    timeZone: ZONA,
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  })
    .format(d)
    .replace(",", "");
}

/** Vigencia legible: "01/01/2025 al 31/12/2025" o "desde 01/06/2024" si sigue abierta. */
export function formatearVigencia(desde: string | null | undefined, hasta: string | null | undefined): string {
  if (!desde && !hasta) return "sin vigencia informada";
  if (!hasta) return `desde ${formatearFecha(desde)}`;
  if (!desde) return `hasta ${formatearFecha(hasta)}`;
  return `${formatearFecha(desde)} al ${formatearFecha(hasta)}`;
}

/** Parte "AAAA-MM-DD/AAAA-MM-DD" (el hasta puede faltar) del contrato de sugerencias. */
export function partirVigencia(vigencia: string | null | undefined): { desde: string | null; hasta: string | null } {
  const [desde = "", hasta = ""] = (vigencia ?? "").split("/");
  return { desde: desde || null, hasta: hasta || null };
}

/** Fecha AAAA-MM-DD válida del calendario. */
export function esFechaValida(fecha: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(fecha)) return false;
  const d = new Date(`${fecha}T00:00:00Z`);
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === fecha;
}
