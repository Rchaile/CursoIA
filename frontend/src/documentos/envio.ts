/**
 * Envío de los formularios de la pantalla 7: validación previa con foco al primer error (heurística 5), un solo
 * envío y traducción de los errores del backend a un campo del diálogo o al aviso general.
 */
import { useRef, useState } from "react";
import { mensajeDeError } from "../api/client";

export type Errores = Partial<Record<string, string>>;

/** Traduce un error del backend: a un campo del diálogo o al aviso general (`campo: null`). */
export type Traductor = (e: unknown) => { campo: string | null; mensaje: string };

export function useEnvio(campos: readonly string[]) {
  const [errores, setErrores] = useState<Errores>({});
  const [general, setGeneral] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const bloqueo = useRef(false);
  const formRef = useRef<HTMLFormElement>(null);

  const enfocarError = () =>
    setTimeout(() => formRef.current?.querySelector<HTMLElement>('[aria-invalid="true"], [role="alert"]')?.focus(), 0);

  const enviar = async (validacion: Errores, accion: () => Promise<void>, traducir: Traductor) => {
    if (bloqueo.current) return; // sin doble envío
    setGeneral(null);
    const conError = Object.fromEntries(Object.entries(validacion).filter(([, v]) => v));
    if (Object.keys(conError).length > 0) {
      setErrores(conError);
      enfocarError();
      return;
    }
    setErrores({});
    bloqueo.current = true;
    setEnviando(true);
    try {
      await accion();
    } catch (e) {
      const { campo, mensaje } = traducir(e);
      if (campo && campos.includes(campo)) setErrores({ [campo]: mensaje });
      else setGeneral(mensaje);
      enfocarError();
    } finally {
      bloqueo.current = false;
      setEnviando(false);
    }
  };

  return { errores, setErrores, general, enviando, formRef, enviar };
}

export type Envio = ReturnType<typeof useEnvio>;

/** Traductor por defecto: campo del backend (último segmento) y su mensaje en español. */
export const traductorBase: Traductor = (e) => {
  const err = e as { campo?: string | null };
  const campo = typeof err?.campo === "string" ? (err.campo.split(".").pop() ?? null) : null;
  return { campo, mensaje: mensajeDeError(e) };
};
