import type { ReactNode } from "react";

/**
 * Estados reutilizables de pantalla (docs/08): cargando, vacío y error.
 * Siempre texto + ícono (el ícono es decorativo, `aria-hidden`), y región viva para lectores de pantalla.
 */

interface PropsCargando {
  /** Texto visible, p. ej. "Buscando en la documentación vigente al 20/03/2026…". */
  mensaje?: string;
  /** Acción opcional (p. ej. botón Cancelar, heurística 3). */
  accion?: ReactNode;
}

export function EstadoCargando({ mensaje = "Cargando…", accion }: PropsCargando) {
  return (
    <div className="estado estado--cargando" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      <p className="estado__mensaje">{mensaje}</p>
      {accion ? <div className="estado__acciones">{accion}</div> : null}
    </div>
  );
}

interface PropsError {
  titulo?: string;
  /** Mensaje en español, sin jerga técnica (docs/08). */
  mensaje: string;
  /** Si se pasa, se muestra el botón "Reintentar". */
  onReintentar?: () => void;
  accion?: ReactNode;
}

export function EstadoError({ titulo = "No pudimos completar la operación", mensaje, onReintentar, accion }: PropsError) {
  return (
    <div className="estado estado--error" role="alert">
      <span className="estado__icono" aria-hidden="true">
        ⚠
      </span>
      <div>
        <p className="estado__titulo">{titulo}</p>
        <p className="estado__mensaje">{mensaje}</p>
        {onReintentar || accion ? (
          <div className="estado__acciones">
            {onReintentar ? (
              <button type="button" className="boton boton--primario" onClick={onReintentar}>
                Reintentar
              </button>
            ) : null}
            {accion}
          </div>
        ) : null}
      </div>
    </div>
  );
}

interface PropsVacio {
  mensaje: string;
  accion?: ReactNode;
}

export function EstadoVacio({ mensaje, accion }: PropsVacio) {
  return (
    <div className="estado estado--vacio" role="status">
      <span className="estado__icono" aria-hidden="true">
        ○
      </span>
      <div>
        <p className="estado__mensaje">{mensaje}</p>
        {accion ? <div className="estado__acciones">{accion}</div> : null}
      </div>
    </div>
  );
}
