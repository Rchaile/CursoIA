import { useEffect, useId, useRef, type ReactNode } from "react";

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
 * - El foco inicial va a "Cancelar" (nunca a una acción destructiva).
 * - Al cerrar devuelve el foco al elemento que lo abrió.
 * - `useId` evita ids duplicados si hay más de un diálogo en la página.
 */
export function Dialogo({ abierto, titulo, onCerrar, children, acciones }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  const cancelar = useRef<HTMLButtonElement>(null);
  const previo = useRef<HTMLElement | null>(null);
  const idTitulo = useId();

  useEffect(() => {
    const dialogo = ref.current;
    if (!dialogo) return;
    if (abierto && !dialogo.open) {
      previo.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      dialogo.showModal();
      cancelar.current?.focus();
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
    <dialog ref={ref} className="dialogo" aria-labelledby={idTitulo}>
      <h2 id={idTitulo}>{titulo}</h2>
      <div className="dialogo__cuerpo">{children}</div>
      <div className="dialogo__acciones">
        {acciones}
        <button ref={cancelar} type="button" className="boton" onClick={() => ref.current?.close()}>
          Cancelar
        </button>
      </div>
    </dialog>
  );
}
