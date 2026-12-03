/**
 * Renderiza texto (p. ej. salida del modelo) como texto plano respetando saltos de línea.
 * React escapa el contenido: nunca se interpreta HTML. Ver CLAUDE.md y docs/07 (OWASP LLM05).
 */
export function TextoPlano({ texto, className }: { texto: string; className?: string }) {
  return <div className={["texto-plano", className].filter(Boolean).join(" ")}>{texto}</div>;
}
