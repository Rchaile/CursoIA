import { useEffect, useRef, type ReactNode } from "react";
import { debeMoverFocoAlTitulo } from "./foco";

interface Props {
  titulo: string;
  /** Migas visuales, p. ej. "Consultas › Consulta #1024". */
  migas?: ReactNode;
  children?: ReactNode;
}

/**
 * Contenedor estándar de pantalla: fija el <title> y, en las navegaciones internas, mueve el foco
 * al <h1> para que los lectores de pantalla anuncien el cambio de página (SPA). En la carga inicial
 * no lo mueve, para que el primer Tab llegue al skip-link (ver `foco.ts`).
 */
export function Pagina({ titulo, migas, children }: Props) {
  const h1 = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    document.title = `${titulo} · AIMA`;
    if (debeMoverFocoAlTitulo()) h1.current?.focus();
  }, [titulo]);

  return (
    <section className="pagina" aria-labelledby="titulo-pagina">
      {migas ? (
        <nav aria-label="Migas de pan" className="migas">
          {migas}
        </nav>
      ) : null}
      <h1 id="titulo-pagina" ref={h1} tabIndex={-1}>
        {titulo}
      </h1>
      {children}
    </section>
  );
}

/** Aviso de placeholder mientras la pantalla no está implementada. */
export function Pendiente({ pantalla, tarea }: { pantalla: string; tarea?: string }) {
  return (
    <p className="aviso aviso--info">
      <span aria-hidden="true">ℹ </span>
      Pantalla {pantalla} de docs/08 — en construcción{tarea ? ` (${tarea})` : ""}.
    </p>
  );
}
