import { useEffect, useId, useRef, type ReactNode, type RefObject } from "react";

interface Props {
  abierto: boolean;
  titulo: string;
  onCerrar: () => void;
  children: ReactNode;
  /** Botones del pie. El destructivo no debe recibir el foco inicial (heurística 5). */
  acciones?: ReactNode;
  /**
   * Mientras se envía: `aria-busy`, "Cancelar" deshabilitado y Escape bloqueado (no se cierra a mitad de un
   * pedido que puede terminar igual en el backend).
   */
  ocupado?: boolean;
  /**
   * Elemento que recibe el foco al abrir (p. ej. el primer campo de un formulario). Default, o si está
   * deshabilitado: "Cancelar".
   */
  focoInicial?: RefObject<HTMLElement>;
  /** Diálogo ancho (editores de texto). */
  ancho?: boolean;
}

/**
 * Diálogo modal accesible sobre <dialog> nativo:
 * - `showModal()` vuelve inerte el resto de la página (atrapa el foco) y Escape lo cierra.
 * - El foco inicial va a "Cancelar" o a `focoInicial` (nunca a una acción destructiva).
 * - Al cerrar devuelve el foco al elemento que lo abrió (si sigue en la página).
 * - `useId` evita ids duplicados si hay más de un diálogo en la página.
 * - El contenido solo existe mientras está abierto: al cerrarlo se descarta (no queda texto oculto en el DOM).
 */
export function Dialogo({ abierto, titulo, onCerrar, children, acciones, ocupado = false, focoInicial, ancho = false }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  const cancelar = useRef<HTMLButtonElement>(null);
  const previo = useRef<HTMLElement | null>(null);
  const ocupadoRef = useRef(ocupado);
  ocupadoRef.current = ocupado;
  const idTitulo = useId();

  useEffect(() => {
    const dialogo = ref.current;
    if (!dialogo) return;
    if (abierto && !dialogo.open) {
      previo.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      dialogo.showModal();
      // Si el foco inicial está deshabilitado (p. ej. un select cuyo catálogo carga), va a "Cancelar".
      const destino = focoInicial?.current;
      (destino && !destino.matches(":disabled") ? destino : cancelar.current)?.focus();
    } else if (!abierto && dialogo.open) {
      dialogo.close();
    }
  }, [abierto, focoInicial]);

  useEffect(() => {
    const dialogo = ref.current;
    if (!dialogo) return;
    const alCerrar = () => {
      if (previo.current?.isConnected) previo.current.focus();
      onCerrar();
    };
    const alCancelar = (e: Event) => {
      if (ocupadoRef.current) e.preventDefault();
    };
    dialogo.addEventListener("close", alCerrar);
    dialogo.addEventListener("cancel", alCancelar);
    return () => {
      dialogo.removeEventListener("close", alCerrar);
      dialogo.removeEventListener("cancel", alCancelar);
    };
  }, [onCerrar]);

  return (
    <dialog ref={ref} className={`dialogo${ancho ? " dialogo--ancho" : ""}`} aria-labelledby={idTitulo} aria-busy={ocupado}>
      <h2 id={idTitulo}>{titulo}</h2>
      {abierto ? (
        <>
          <div className="dialogo__cuerpo">{children}</div>
          <div className="dialogo__acciones">
            {acciones}
            <button ref={cancelar} type="button" className="boton" onClick={() => ref.current?.close()} disabled={ocupado}>
              Cancelar
            </button>
          </div>
        </>
      ) : null}
    </dialog>
  );
}
