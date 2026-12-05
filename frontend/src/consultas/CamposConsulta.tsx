/**
 * Campos de la consulta, compartidos por la pantalla 2 (alta) y el diálogo "Editar consulta" (ajuste
 * 2026-12-05): label real, error junto al campo con `aria-invalid` + `aria-describedby`, ayuda y contador en
 * code points (como cuenta el backend). La validación previa vive en `validacion.ts`.
 */
import type { ReactNode } from "react";
import type { ItemCatalogo } from "../api/tipos";
import { MAX_ASUNTO, MAX_SOLICITANTE, MAX_TEXTO, largo, miles, type Campo, type Errores, type Valores } from "./validacion";

interface Props {
  /** Prefijo de ids (de `useId`), para que no se repitan si hay dos formularios en la página. */
  idBase: string;
  valores: Valores;
  errores: Errores;
  onCambio: (campo: Campo, valor: string) => void;
  canales: ItemCatalogo[];
  areas: ItemCatalogo[];
  modulos: ItemCatalogo[];
  /** Fecha máxima del problema (hoy en Argentina). */
  hoy: string;
  /** Registra el elemento de cada campo (para llevar el foco al primer error). */
  refCampo: (campo: Campo) => (el: HTMLElement | null) => void;
  /** Ayuda adicional del texto de la consulta (p. ej. en la edición). */
  ayudaTexto?: ReactNode;
}

export function CamposConsulta({ idBase, valores, errores, onCambio, canales, areas, modulos, hoy, refCampo, ayudaTexto }: Props) {
  const ids = (campo: Campo) => ({ campo: `${idBase}-${campo}`, error: `${idBase}-${campo}-error`, ayuda: `${idBase}-${campo}-ayuda` });
  const describe = (campo: Campo, ...extra: string[]) =>
    [...extra, errores[campo] ? ids(campo).error : null].filter(Boolean).join(" ") || undefined;
  const cambiar = (campo: Campo) => (e: { target: { value: string } }) => onCambio(campo, e.target.value);
  const mensajeError = (campo: Campo) =>
    errores[campo] ? (
      <span id={ids(campo).error} className="campo__error">
        <span aria-hidden="true">⚠ </span>
        {errores[campo]}
      </span>
    ) : null;

  const selector = (campo: Campo, etiqueta: string, vacio: string, items: ItemCatalogo[]) => (
    <div className="campo">
      <label htmlFor={ids(campo).campo}>{etiqueta}</label>
      <select
        id={ids(campo).campo}
        ref={refCampo(campo)}
        value={valores[campo]}
        onChange={cambiar(campo)}
        required
        aria-invalid={errores[campo] ? true : undefined}
        aria-describedby={describe(campo)}
      >
        <option value="">{vacio}</option>
        {items.map((i) => (
          <option key={i.id} value={i.id}>
            {i.nombre}
          </option>
        ))}
      </select>
      {mensajeError(campo)}
    </div>
  );

  const largoAsunto = largo(valores.asunto.trim());
  const largoSolicitante = largo(valores.solicitante.trim());
  const largoTexto = largo(valores.texto.trim());

  return (
    <>
      <div className="campo">
        <label htmlFor={ids("asunto").campo}>Asunto</label>
        <input
          id={ids("asunto").campo}
          ref={refCampo("asunto")}
          type="text"
          value={valores.asunto}
          onChange={cambiar("asunto")}
          autoComplete="off"
          required
          aria-invalid={errores.asunto ? true : undefined}
          aria-describedby={describe("asunto", ids("asunto").ayuda)}
        />
        <span id={ids("asunto").ayuda} className={`nota${largoAsunto > MAX_ASUNTO ? " campo__error" : ""}`}>
          Describí el problema en pocas palabras, sin datos del afiliado. {largoAsunto} / {MAX_ASUNTO} caracteres
        </span>
        {mensajeError("asunto")}
      </div>

      <div className="formulario__grilla">
        {selector("canal_id", "Canal", "Elegí un canal", canales)}
        <div className="campo">
          <label htmlFor={ids("solicitante").campo}>Solicitante</label>
          <input
            id={ids("solicitante").campo}
            ref={refCampo("solicitante")}
            type="text"
            value={valores.solicitante}
            onChange={cambiar("solicitante")}
            autoComplete="off"
            required
            aria-invalid={errores.solicitante ? true : undefined}
            aria-describedby={describe("solicitante", ids("solicitante").ayuda)}
          />
          <span id={ids("solicitante").ayuda} className={`nota${largoSolicitante > MAX_SOLICITANTE ? " campo__error" : ""}`}>
            {largoSolicitante} / {MAX_SOLICITANTE} caracteres
          </span>
          {mensajeError("solicitante")}
        </div>
        {selector("area_id", "Área del solicitante", "Elegí un área", areas)}
        {selector("modulo_id", "Módulo", "Elegí un módulo", modulos)}
        <div className="campo">
          <label htmlFor={ids("fecha_problema").campo}>Fecha del problema</label>
          <input
            id={ids("fecha_problema").campo}
            ref={refCampo("fecha_problema")}
            type="date"
            max={hoy}
            value={valores.fecha_problema}
            onChange={cambiar("fecha_problema")}
            required
            aria-invalid={errores.fecha_problema ? true : undefined}
            aria-describedby={describe("fecha_problema", ids("fecha_problema").ayuda)}
          />
          <span id={ids("fecha_problema").ayuda} className="nota">
            Día en que ocurrió el problema (no puede ser posterior a hoy). Define qué versión de la documentación se usa.
          </span>
          {mensajeError("fecha_problema")}
        </div>
      </div>

      <div className="campo">
        <label htmlFor={ids("texto").campo}>Texto de la consulta</label>
        <textarea
          id={ids("texto").campo}
          ref={refCampo("texto")}
          rows={8}
          value={valores.texto}
          onChange={cambiar("texto")}
          required
          aria-invalid={errores.texto ? true : undefined}
          aria-describedby={describe("texto", ids("texto").ayuda)}
        />
        <span id={ids("texto").ayuda} className={`nota${largoTexto > MAX_TEXTO ? " campo__error" : ""}`}>
          {miles(largoTexto)} / {miles(MAX_TEXTO)} caracteres. Los datos personales se ocultan antes de
          enviarse al asistente.{ayudaTexto ? <> {ayudaTexto}</> : null}
        </span>
        {mensajeError("texto")}
      </div>
    </>
  );
}
