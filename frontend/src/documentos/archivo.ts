/**
 * Validación local del archivo de una versión (heurística 5). Lista blanca y tope de ADR-010 / docs/05: PDF,
 * JPG/JPEG, PNG, CSV o TXT, hasta 20 MB. El backend vuelve a validar extensión, firma del contenido y tamaño.
 */
export const EXTENSIONES_ADMITIDAS = ["pdf", "jpg", "jpeg", "png", "csv", "txt"] as const;
export const ACEPTA = EXTENSIONES_ADMITIDAS.map((e) => `.${e}`).join(",");
/** `TAMANO_MAX_BYTES` de `documentacion/service.py`. */
export const TAMANO_MAX_BYTES = 20 * 1024 * 1024;

export function extension(nombre: string): string {
  const i = nombre.lastIndexOf(".");
  return i > 0 ? nombre.slice(i + 1).toLowerCase() : "";
}

export function esExtensionAdmitida(nombre: string): boolean {
  return (EXTENSIONES_ADMITIDAS as readonly string[]).includes(extension(nombre));
}

/** Sin OCR en el MVP (ADR-011): una imagen siempre queda Para revisión. */
export function esImagen(nombre: string): boolean {
  return ["jpg", "jpeg", "png"].includes(extension(nombre));
}

/** "512 KB", "2,4 MB" (binarios, como el tope de 20 MB del backend). */
export function formatearTamano(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toLocaleString("es-AR", { maximumFractionDigits: 1 })} MB`;
}

/**
 * Tamaño redondeado HACIA ARRIBA a un decimal en MB: para avisar un exceso sin contradecirse
 * (20 MB + 1 byte se muestra "20,1 MB", nunca "20 MB").
 */
export function formatearTamanoExcedido(bytes: number): string {
  const mb = Math.ceil((bytes / (1024 * 1024)) * 10) / 10;
  return `${mb.toLocaleString("es-AR", { minimumFractionDigits: Number.isInteger(mb) ? 0 : 1, maximumFractionDigits: 1 })} MB`;
}

export const MSJ_ARCHIVO = {
  falta: "Elegí el archivo de la versión.",
  formato: "Ese tipo de archivo no se admite. Elegí un PDF, JPG, PNG, CSV o TXT.",
  vacio: "El archivo está vacío. Elegí otro.",
  grande: (bytes: number) => `El archivo pesa ${formatearTamanoExcedido(bytes)} y el máximo es 20 MB. Reducilo o dividilo y volvé a intentar.`,
};

export function validarArchivo(archivo: File | null): string | undefined {
  if (!archivo) return MSJ_ARCHIVO.falta;
  if (!esExtensionAdmitida(archivo.name)) return MSJ_ARCHIVO.formato;
  if (archivo.size === 0) return MSJ_ARCHIVO.vacio;
  if (archivo.size > TAMANO_MAX_BYTES) return MSJ_ARCHIVO.grande(archivo.size);
  return undefined;
}
