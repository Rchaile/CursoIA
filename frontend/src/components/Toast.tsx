import { useEffect } from "react";

const DURACION_MS = 8000;

/**
 * Toast de éxito (pantalla 5). La región viva existe siempre (así el lector de pantalla anuncia el mensaje
 * al aparecer); el mensaje tiene texto + ícono, se puede cerrar y se va solo a los 8 s.
 */
export function Toast({ mensaje, onCerrar }: { mensaje: string | null; onCerrar: () => void }) {
  useEffect(() => {
    if (!mensaje) return;
    const t = setTimeout(onCerrar, DURACION_MS);
    return () => clearTimeout(t);
  }, [mensaje, onCerrar]);

  return (
    <div className="toast-region" role="status" aria-live="polite" aria-atomic="true">
      {mensaje ? (
        <div className="toast">
          <span aria-hidden="true">✓ </span>
          <span>{mensaje}</span>
          <button type="button" className="boton boton--claro" onClick={onCerrar}>
            Cerrar aviso
          </button>
        </div>
      ) : null}
    </div>
  );
}
