import { useEffect, useRef, type ReactNode } from "react";

interface Props {
  abierto: boolean;
  titulo: string;
  onCerrar: () => void;
  children: ReactNode;
  /** Botones del pie. El destructivo no debe recibir el foco inicial (heurística 5). */
  acciones?: ReactNode;
}

/**
 * Diálogo modal accesible sobre <dialog> nativo:
 * - `showModal()` vuelve inerte el resto de la página (atrapa el foco) y Escape lo cierra.
 * - Al cerrar devuelve el foco al elemento que lo abrió.
 */
export function Dialogo({ abierto, titulo, onCerrar, children, acciones }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  const previo = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const dialogo = ref.current;
    if (!dialogo) return;
    if (abierto && !dialogo.open) {
      previo.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      dialogo.showModal();
    } else if (!abierto && dialogo.open) {
      dialogo.close();
    }
  }, [abierto]);

  useEffect(() => {
    const dialogo = ref.current;
    if (!dialogo) return;
    const alCerrar = () => {
      previo.current?.focus();
      onCerrar();
    };
    dialogo.addEventListener("close", alCerrar);
    return () => dialogo.removeEventListener("close", alCerrar);
  }, [onCerrar]);

  return (
    <dialog ref={ref} className="dialogo" aria-labelledby="dialogo-titulo">
      <h2 id="dialogo-titulo">{titulo}</h2>
      <div className="dialogo__cuerpo">{children}</div>
      <div className="dialogo__acciones">
        {acciones}
        <button type="button" className="boton" onClick={() => ref.current?.close()}>
          Cancelar
        </button>
      </div>
    </dialog>
  );
}
