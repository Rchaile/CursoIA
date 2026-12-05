/**
 * Campos de los diálogos de resolución (pantalla 4): label real, error junto al campo con `aria-invalid` +
 * `aria-describedby`, y contador en code points (como cuenta el backend).
 */
import type { ChangeEvent, ReactNode, Ref } from "react";
import type { ItemCatalogo } from "../api/tipos";
import type { EstadoCatalogo } from "./useCatalogo";
import { largo, miles } from "./validacion";

export function ErrorCampo({ id, texto }: { id: string; texto?: string }) {
  if (!texto) return null;
  return (
    <span id={id} className="campo__error">
      <span aria-hidden="true">⚠ </span>
      {texto}
    </span>
  );
}

interface PropsTexto {
  id: string;
  etiqueta: string;
  valor: string;
  onCambio: (valor: string) => void;
  max: number;
  error?: string;
  ayuda?: ReactNode;
  filas?: number;
  obligatorio?: boolean;
  campoRef?: Ref<HTMLTextAreaElement>;
}

export function CampoTexto({ id, etiqueta, valor, onCambio, max, error, ayuda, filas = 4, obligatorio = false, campoRef }: PropsTexto) {
  const actual = largo(valor);
  const idAyuda = `${id}-ayuda`;
  const idError = `${id}-error`;
  return (
    <div className="campo">
      <label htmlFor={id}>
        {etiqueta}
        {obligatorio ? null : <span className="nota"> (opcional)</span>}
      </label>
      <textarea
        ref={campoRef}
        id={id}
        rows={filas}
        value={valor}
        onChange={(e: ChangeEvent<HTMLTextAreaElement>) => onCambio(e.target.value)}
        required={obligatorio}
        aria-invalid={error ? true : undefined}
        aria-describedby={[idAyuda, error ? idError : null].filter(Boolean).join(" ")}
      />
      <span id={idAyuda} className={`nota${actual > max ? " campo__error" : ""}`}>
        {miles(actual)} / {miles(max)} caracteres{ayuda ? <>. {ayuda}</> : null}
      </span>
      <ErrorCampo id={idError} texto={error} />
    </div>
  );
}

interface PropsLinea {
  id: string;
  etiqueta: string;
  valor: string;
  onCambio: (valor: string) => void;
  max: number;
  error?: string;
  ayuda?: ReactNode;
  campoRef?: Ref<HTMLInputElement>;
}

/** Campo de una línea obligatorio (p. ej. el título de un documento) con contador en code points. */
export function CampoLinea({ id, etiqueta, valor, onCambio, max, error, ayuda, campoRef }: PropsLinea) {
  const actual = largo(valor.trim());
  const idAyuda = `${id}-ayuda`;
  const idError = `${id}-error`;
  return (
    <div className="campo">
      <label htmlFor={id}>{etiqueta}</label>
      <input
        ref={campoRef}
        id={id}
        type="text"
        value={valor}
        onChange={(e) => onCambio(e.target.value)}
        required
        aria-invalid={error ? true : undefined}
        aria-describedby={[idAyuda, error ? idError : null].filter(Boolean).join(" ")}
      />
      <span id={idAyuda} className={`nota${actual > max ? " campo__error" : ""}`}>
        {miles(actual)} / {miles(max)} caracteres{ayuda ? <>. {ayuda}</> : null}
      </span>
      <ErrorCampo id={idError} texto={error} />
    </div>
  );
}

interface PropsSelect {
  id: string;
  etiqueta: string;
  valor: string;
  onCambio: (valor: string) => void;
  catalogo: EstadoCatalogo;
  /** Filtra los ítems del catálogo (p. ej. solo las marcas manuales). */
  filtro?: (item: ItemCatalogo) => boolean;
  onReintentar: () => void;
  error?: string;
  campoRef?: Ref<HTMLSelectElement>;
}

export function CampoSelect({ id, etiqueta, valor, onCambio, catalogo, filtro, onReintentar, error, campoRef }: PropsSelect) {
  const idError = `${id}-error`;
  const idEstado = `${id}-estado`;
  const items = catalogo.tipo === "ok" ? catalogo.items.filter(filtro ?? (() => true)) : [];
  return (
    <div className="campo">
      <label htmlFor={id}>{etiqueta}</label>
      <select
        ref={campoRef}
        id={id}
        value={valor}
        onChange={(e) => onCambio(e.target.value)}
        required
        disabled={catalogo.tipo !== "ok"}
        aria-invalid={error ? true : undefined}
        aria-describedby={[catalogo.tipo !== "ok" ? idEstado : null, error ? idError : null].filter(Boolean).join(" ") || undefined}
      >
        <option value="">Elegí una opción</option>
        {items.map((i) => (
          <option key={i.id} value={String(i.id)}>
            {i.nombre}
          </option>
        ))}
      </select>
      {catalogo.tipo === "cargando" ? (
        <span id={idEstado} className="nota">
          Cargando opciones…
        </span>
      ) : null}
      {catalogo.tipo === "error" ? (
        <span id={idEstado} className="campo__error">
          No pudimos cargar las opciones. {catalogo.mensaje}{" "}
          <button type="button" className="boton" onClick={onReintentar}>
            Reintentar
          </button>
        </span>
      ) : null}
      <ErrorCampo id={idError} texto={error} />
    </div>
  );
}

interface PropsCasilla {
  id: string;
  etiqueta: string;
  marcado: boolean;
  onCambio: (marcado: boolean) => void;
  error?: string;
}

export function Casilla({ id, etiqueta, marcado, onCambio, error }: PropsCasilla) {
  const idError = `${id}-error`;
  return (
    <div>
      <div className="campo campo--casilla">
        <input
          id={id}
          type="checkbox"
          checked={marcado}
          onChange={(e) => onCambio(e.target.checked)}
          required
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? idError : undefined}
        />
        <label htmlFor={id}>{etiqueta}</label>
      </div>
      <ErrorCampo id={idError} texto={error} />
    </div>
  );
}
