/**
 * Diálogo con formulario de la pantalla 7: validación previa con foco al primer error (heurística 5), un solo
 * envío (`aria-busy` + botón deshabilitado; Cancelar y Esc bloqueados mientras guarda), errores del backend
 * junto al campo o, si el campo no está en el diálogo, en un aviso general (nunca un error invisible).
 */
import { useId, type ReactNode, type RefObject } from "react";
import { Dialogo } from "../components/Dialogo";
import type { Envio } from "./envio";

interface Props {
  abierto: boolean;
  titulo: string;
  etiquetaEnviar: string;
  envio: Envio;
  onEnviar: () => void;
  onCerrar: () => void;
  children: ReactNode;
  focoInicial?: RefObject<HTMLElement>;
  destructivo?: boolean;
  /** Texto de estado mientras envía (p. ej. "Subiendo «x»…"). */
  textoEnviando?: ReactNode;
}

export function FormularioDialogo({ abierto, titulo, etiquetaEnviar, envio, onEnviar, onCerrar, children, focoInicial, destructivo, textoEnviando }: Props) {
  const idForm = useId();
  const { enviando, general, formRef } = envio;
  return (
    <Dialogo
      abierto={abierto}
      titulo={titulo}
      onCerrar={onCerrar}
      ocupado={enviando}
      focoInicial={focoInicial}
      acciones={
        <button
          type="submit"
          form={idForm}
          className={`boton ${destructivo ? "boton--peligro" : "boton--primario"}`}
          disabled={enviando}
          aria-busy={enviando}
        >
          {enviando ? <span className="spinner spinner--chico" aria-hidden="true" /> : null}
          {etiquetaEnviar}
        </button>
      }
    >
      <form
        id={idForm}
        ref={formRef}
        noValidate
        aria-busy={enviando}
        onSubmit={(e) => {
          e.preventDefault();
          onEnviar();
        }}
      >
        {general ? (
          <div className="aviso aviso--error" role="alert" tabIndex={-1}>
            <span aria-hidden="true">⚠ </span>
            {general}
          </div>
        ) : null}
        {children}
        {enviando ? <div role="status">{textoEnviando ?? <p className="nota">Guardando…</p>}</div> : null}
      </form>
    </Dialogo>
  );
}
