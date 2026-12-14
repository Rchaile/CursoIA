/**
 * "Ver documento": abre el original de una versión en otra pestaña (`GET /versiones/{id}/original`).
 * Es un enlace y no un botón para que funcione con teclado, clic del medio y sin bloqueo de ventanas.
 * Las planillas CSV las descarga el navegador.
 */
import { urlOriginal } from "../api/documentos";

interface Props {
  versionId: string;
  /** Qué documento es, para quien usa lector de pantalla (hay varios enlaces iguales en la pantalla). */
  descripcion: string;
  className?: string;
}

export function EnlaceOriginal({ versionId, descripcion, className }: Props) {
  return (
    <a href={urlOriginal(versionId)} target="_blank" rel="noopener noreferrer" className={className}>
      Ver documento<span className="visualmente-oculto">: {descripcion} (se abre en otra pestaña)</span>
    </a>
  );
}
