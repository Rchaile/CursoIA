/**
 * Pantalla 7 · Confirmación "Dar de baja" (`POST /versiones/{id}/baja`). Explica ADR-009: la versión pasa a
 * Archivada, el asistente deja de usarla y su período de vigencia sigue ocupado. Botón destructivo sin foco
 * inicial (el foco va a Cancelar). Los 409 se muestran en el aviso del diálogo y la pantalla se actualiza.
 */
import { ErrorApi, mensajeDeError } from "../api/client";
import { CODIGO_DOCUMENTO, darDeBajaVersion } from "../api/documentos";
import type { VersionResumen } from "../api/tipos";
import { formatearVigencia } from "../consultas/formato";
import { useEnvio, type Traductor } from "./envio";
import { FormularioDialogo } from "./FormularioDialogo";
import { MSJ_DOC } from "./mensajes";

interface Props {
  abierto: boolean;
  version: VersionResumen | null;
  titulo: string;
  onCerrar: () => void;
  onExito: (version: VersionResumen) => void;
  /** Un 409 indica que la versión cambió: la pantalla vuelve a pedir los datos. */
  onDesactualizado: () => void;
}

export function DialogoBaja({ abierto, version, titulo, onCerrar, onExito, onDesactualizado }: Props) {
  const envio = useEnvio([]);
  if (!version) return null;

  const traducir: Traductor = (e) => {
    if (e instanceof ErrorApi && e.status === 409) {
      onDesactualizado();
      const extra = e.codigo === CODIGO_DOCUMENTO.CONFLICTO_CONCURRENTE ? "" : " Actualizamos la lista con los datos más recientes.";
      return { campo: null, mensaje: e.message + extra };
    }
    return { campo: null, mensaje: mensajeDeError(e) };
  };

  return (
    <FormularioDialogo
      abierto={abierto}
      titulo={MSJ_DOC.tituloBaja(version.numero)}
      etiquetaEnviar="Dar de baja la versión"
      destructivo
      envio={envio}
      onEnviar={() => void envio.enviar({}, async () => onExito(await darDeBajaVersion(version.id)), traducir)}
      onCerrar={onCerrar}
    >
      <p>
        Documento: <strong>{titulo}</strong> · versión {version.numero}, vigente {formatearVigencia(version.vigencia_desde, version.vigencia_hasta)}.
      </p>
      <ul className="lista-explicacion">
        <li>La versión pasa a <strong>Archivada</strong>: queda en el historial, pero el asistente deja de usarla para sugerir respuestas.</li>
        <li>
          Sus fechas no cambian: el período {formatearVigencia(version.vigencia_desde, version.vigencia_hasta)} sigue ocupado. Para cubrirlo con
          otro contenido vas a tener que cargar la nueva versión con otras fechas.
        </li>
        <li>Tampoco se podrá volver a subir el mismo archivo.</li>
        <li>No se puede deshacer.</li>
      </ul>
    </FormularioDialogo>
  );
}
