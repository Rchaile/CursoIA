/**
 * Pantalla 6 · Detalle del caso seleccionado: pregunta anonimizada y respuesta como texto plano (nunca HTML),
 * datos de autoría y revisión, y las acciones Aprobar / Rechazar. En un caso propio los botones quedan
 * deshabilitados y la explicación es un texto visible vinculado con `aria-describedby` (no solo un tooltip).
 */
import { forwardRef, useId } from "react";
import type { CasoConocimiento } from "../api/tipos";
import { TextoPlano } from "../components/TextoPlano";
import { etiquetaMarca } from "../consultas/estados";
import { formatearFechaHora } from "../consultas/formato";
import { EstadoCasoInsignia, IndexacionCaso } from "./CasoInsignias";
import { origenCaso, pendienteDeIndexar, revisable } from "./estados";
import { MSJ_CONOC, nombrePersona, refConsulta } from "./mensajes";

interface Props {
  caso: CasoConocimiento;
  modulo: string;
  onAprobar: () => void;
  onRechazar: () => void;
  onCerrar: () => void;
}

export const PanelCaso = forwardRef<HTMLHeadingElement, Props>(function PanelCaso({ caso, modulo, onAprobar, onRechazar, onCerrar }, ref) {
  const id = useId();
  const idPropia = `${id}-propia`;
  const bloqueado = caso.es_propia;
  return (
    <section className="panel" aria-labelledby={`${id}-titulo`}>
      <h2 id={`${id}-titulo`} ref={ref} tabIndex={-1}>
        Caso de {refConsulta(caso.consulta_numero)}
      </h2>
      <dl className="datos datos--compactos">
        <Fila etiqueta="Estado">
          <EstadoCasoInsignia estado={caso.estado} /> <IndexacionCaso caso={caso} />
        </Fila>
        <Fila etiqueta="Módulo">{modulo}</Fila>
        <Fila etiqueta="Origen">
          {origenCaso(caso.origen)} · Marca: {etiquetaMarca(caso.marca_codigo)}
        </Fila>
        <Fila etiqueta="Autor">
          {nombrePersona(caso.autor)}
          {caso.es_propia ? " (vos)" : ""}
        </Fila>
        <Fila etiqueta="Propuesto el">{formatearFechaHora(caso.creado_en)}</Fila>
        {caso.revisor ? (
          <Fila etiqueta="Revisado por">
            {nombrePersona(caso.revisor)}
            {caso.fecha_revision ? ` · ${formatearFechaHora(caso.fecha_revision)}` : ""}
          </Fila>
        ) : null}
      </dl>
      {pendienteDeIndexar(caso) ? <p className="nota">{MSJ_CONOC.explicacionIndexar}</p> : null}
      {caso.motivo_rechazo ? (
        <>
          <h3>Motivo del rechazo</h3>
          <TextoPlano texto={caso.motivo_rechazo} className="caja-texto" />
        </>
      ) : null}
      <h3>Pregunta (anonimizada)</h3>
      <TextoPlano texto={caso.pregunta_anonimizada} className="caja-texto" />
      <h3>Respuesta propuesta</h3>
      <TextoPlano texto={caso.respuesta} className="caja-texto" />

      {revisable(caso) && bloqueado ? (
        <p id={idPropia} className="aviso aviso--info">
          <span aria-hidden="true">ℹ </span>
          {MSJ_CONOC.propia}
        </p>
      ) : null}
      <div className="acciones">
        {revisable(caso) ? (
          <>
            <button type="button" className="boton boton--primario" disabled={bloqueado} aria-describedby={bloqueado ? idPropia : undefined} onClick={onAprobar}>
              Aprobar
              <span className="visualmente-oculto"> el caso de {refConsulta(caso.consulta_numero)}</span>
            </button>
            <button type="button" className="boton boton--peligro" disabled={bloqueado} aria-describedby={bloqueado ? idPropia : undefined} onClick={onRechazar}>
              Rechazar
              <span className="visualmente-oculto"> el caso de {refConsulta(caso.consulta_numero)}</span>
            </button>
          </>
        ) : null}
        <button type="button" className="boton" onClick={onCerrar}>
          Cerrar detalle
        </button>
      </div>
    </section>
  );
});

function Fila({ etiqueta, children }: { etiqueta: string; children: React.ReactNode }) {
  return (
    <div className="datos__fila">
      <dt>{etiqueta}</dt>
      <dd>{children}</dd>
    </div>
  );
}
