/**
 * Pantalla 6 · Diálogo "Rechazar" (`POST /conocimiento/{id}/rechazar`). Motivo obligatorio (1 a 2.000 caracteres,
 * al menos uno visible) con contador y el aviso de no escribir datos personales (el backend anonimiza el motivo).
 * El 422 `MOTIVO_CON_DATOS_PERSONALES` y `DATOS_INVALIDOS` se muestran junto al campo.
 */
import { useId, useRef, useState } from "react";
import { ErrorApi, mensajeDeError } from "../api/client";
import { CODIGO_CONOCIMIENTO, MAX_MOTIVO_RECHAZO, rechazarCaso } from "../api/conocimiento";
import type { CasoConocimiento } from "../api/tipos";
import { CampoTexto } from "../consultas/Campos";
import { useEnvio, type Traductor } from "../documentos/envio";
import { FormularioDialogo } from "../documentos/FormularioDialogo";
import { MSJ_CONOC, refConsulta } from "./mensajes";
import { validarMotivo } from "./validacion";

interface Props {
  abierto: boolean;
  caso: CasoConocimiento | null;
  onCerrar: () => void;
  onExito: (caso: CasoConocimiento) => void;
  onConflicto: () => void;
}

export function DialogoRechazar({ abierto, caso, onCerrar, onExito, onConflicto }: Props) {
  const id = useId();
  const [motivo, setMotivo] = useState("");
  const foco = useRef<HTMLTextAreaElement>(null);
  const envio = useEnvio(["motivo"]);
  if (!caso) return null;

  const traducir: Traductor = (e) => {
    if (e instanceof ErrorApi) {
      if (e.status === 403 && e.codigo === CODIGO_CONOCIMIENTO.SEGREGACION_FUNCIONES) {
        return { campo: null, mensaje: MSJ_CONOC.segregacion("rechazar") };
      }
      if (e.status === 422) {
        const mensaje = e.codigo === CODIGO_CONOCIMIENTO.MOTIVO_CON_DATOS_PERSONALES ? MSJ_CONOC.motivoConDatos : e.message;
        return { campo: "motivo", mensaje };
      }
    }
    return { campo: null, mensaje: mensajeDeError(e) };
  };

  const enviar = () =>
    void envio.enviar(
      { motivo: validarMotivo(motivo) },
      async () => {
        try {
          onExito(await rechazarCaso(caso.id, motivo.trim()));
        } catch (e) {
          if (e instanceof ErrorApi && e.status === 409) {
            onConflicto();
            return;
          }
          throw e;
        }
      },
      traducir,
    );

  return (
    <FormularioDialogo
      abierto={abierto}
      titulo={`Rechazar el caso de ${refConsulta(caso.consulta_numero)}`}
      etiquetaEnviar="Rechazar caso"
      destructivo
      envio={envio}
      onEnviar={enviar}
      onCerrar={onCerrar}
      focoInicial={foco}
    >
      <p className="aviso aviso--advertencia">
        <span aria-hidden="true">⚠ </span>
        {MSJ_CONOC.avisoDatos}
      </p>
      <CampoTexto
        id={`${id}-motivo`}
        etiqueta="Motivo del rechazo"
        valor={motivo}
        onCambio={setMotivo}
        max={MAX_MOTIVO_RECHAZO}
        filas={5}
        obligatorio
        campoRef={foco}
        error={envio.errores.motivo}
        ayuda="Queda registrado en el caso, anonimizado"
      />
    </FormularioDialogo>
  );
}
