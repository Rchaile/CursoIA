/**
 * Pantalla 6 · Confirmación "Aprobar" (`POST /conocimiento/{id}/aprobar`). Foco inicial en Cancelar. El 403
 * `SEGREGACION_FUNCIONES` se muestra en el aviso del diálogo; un 409 lo resuelve la pantalla (cierra y recarga).
 */
import { ErrorApi, mensajeDeError } from "../api/client";
import { aprobarCaso, CODIGO_CONOCIMIENTO } from "../api/conocimiento";
import type { CasoConocimiento } from "../api/tipos";
import { TextoPlano } from "../components/TextoPlano";
import { useEnvio, type Traductor } from "../documentos/envio";
import { FormularioDialogo } from "../documentos/FormularioDialogo";
import { MSJ_CONOC, refConsulta } from "./mensajes";

interface Props {
  abierto: boolean;
  caso: CasoConocimiento | null;
  onCerrar: () => void;
  onExito: (caso: CasoConocimiento) => void;
  onConflicto: () => void;
}

export function DialogoAprobar({ abierto, caso, onCerrar, onExito, onConflicto }: Props) {
  const envio = useEnvio([]);
  if (!caso) return null;

  const traducir: Traductor = (e) => {
    if (e instanceof ErrorApi && e.status === 403 && e.codigo === CODIGO_CONOCIMIENTO.SEGREGACION_FUNCIONES) {
      return { campo: null, mensaje: MSJ_CONOC.segregacion("aprobar") };
    }
    return { campo: null, mensaje: mensajeDeError(e) };
  };

  const enviar = () =>
    void envio.enviar(
      {},
      async () => {
        try {
          onExito(await aprobarCaso(caso.id));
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
      titulo={`¿Aprobar el caso de ${refConsulta(caso.consulta_numero)}?`}
      etiquetaEnviar="Aprobar caso"
      envio={envio}
      onEnviar={enviar}
      onCerrar={onCerrar}
    >
      <p>Al aprobarlo, el asistente va a poder citar esta respuesta como caso resuelto en consultas parecidas. Quedás registrado como quien lo aprobó.</p>
      <h3 className="revision__titulo">Respuesta</h3>
      <TextoPlano texto={caso.respuesta} className="caja-texto" />
    </FormularioDialogo>
  );
}
