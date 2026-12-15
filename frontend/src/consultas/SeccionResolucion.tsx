/**
 * Sección "Resolución" del detalle (pantallas 3/4/5, T-22): acciones generales según el estado (Resolver a
 * mano, Derivar, retorno de Nivel 2, Responder con lo de Nivel 2, Cerrar), la respuesta final (origen,
 * marca, operador, copiar) y las derivaciones con su retorno (la fecha de cierre va en "Datos"). Texto plano.
 */
import { forwardRef, useState, type ReactNode } from "react";
import type { ConsultaDetalle, DerivacionDetalle } from "../api/tipos";
import { TextoPlano } from "../components/TextoPlano";
import { ESTADOS_CONOCIMIENTO, ORIGENES, type AccionesDisponibles } from "./acciones";
import type { TipoDialogo } from "./DialogosResolucion";
import { etiquetaMarca } from "./estados";
import { formatearFechaHora } from "./formato";
import { MSJ } from "./mensajes";
import { nombreEnCatalogo, type EstadoCatalogo } from "./useCatalogo";

interface Props {
  consulta: ConsultaDetalle;
  acciones: AccionesDisponibles;
  esOperador: boolean;
  /** Id y nombre del usuario de la sesión, para "Registrada por". */
  usuario: { id: string; nombre: string };
  areasNivel2: EstadoCatalogo;
  onAbrir: (tipo: TipoDialogo) => void;
  /** Aviso de la última acción (409, error) dentro de una región viva. */
  aviso: ReactNode;
}

function Fila({ etiqueta, children }: { etiqueta: string; children: ReactNode }) {
  return (
    <div className="datos__fila">
      <dt>{etiqueta}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function Derivacion({ d, areas }: { d: DerivacionDetalle; areas: EstadoCatalogo }) {
  return (
    <li className="derivacion">
      <dl className="datos">
        <Fila etiqueta="Área">{nombreEnCatalogo(areas, d.area_destino_id, d.area_destino_codigo ?? null)}</Fila>
        <Fila etiqueta="Derivada el">{formatearFechaHora(d.fecha_envio)}</Fila>
        <Fila etiqueta="Motivo">
          <TextoPlano texto={d.motivo} />
        </Fila>
        {d.fecha_retorno ? (
          <>
            <Fila etiqueta="Retorno el">{formatearFechaHora(d.fecha_retorno)}</Fila>
            <Fila etiqueta="Respuesta de Nivel 2">
              <TextoPlano texto={d.respuesta_nivel_2 ?? "—"} />
            </Fila>
            {d.observacion ? (
              <Fila etiqueta="Observación">
                <TextoPlano texto={d.observacion} />
              </Fila>
            ) : null}
          </>
        ) : (
          <Fila etiqueta="Retorno">
            <span>
              <span aria-hidden="true">◔ </span>Esperando la respuesta de Nivel 2
            </span>
          </Fila>
        )}
      </dl>
    </li>
  );
}

export const SeccionResolucion = forwardRef<HTMLHeadingElement, Props>(function SeccionResolucion(
  { consulta: c, acciones: a, esOperador, usuario, areasNivel2, onAbrir, aviso },
  tituloRef,
) {
  const [copia, setCopia] = useState<string | null>(null);
  const r = c.respuesta;
  const derivaciones = [...c.derivaciones].sort((x, y) => x.fecha_envio.localeCompare(y.fecha_envio));

  const copiar = async () => {
    if (!r) return;
    try {
      if (!navigator.clipboard) throw new Error("sin portapapeles");
      await navigator.clipboard.writeText(r.texto);
      setCopia(MSJ.respuestaCopiada);
    } catch {
      setCopia(MSJ.noCopiado);
    }
  };

  const boton = (tipo: TipoDialogo, etiqueta: string, primario = false) => (
    <button key={tipo} type="button" className={`boton${primario ? " boton--primario" : ""}`} onClick={() => onAbrir(tipo)}>
      {etiqueta}
    </button>
  );

  const botones = [
    a.retorno ? boton("retorno", "Registrar retorno de Nivel 2", true) : null,
    a.nivel2 ? boton("nivel2", "Responder con lo de Nivel 2", true) : null,
    a.cerrar ? boton("cerrar", "Cerrar consulta", true) : null,
    a.reabrir ? boton("reabrir", "No se resolvió") : null,
    a.manual ? boton("manual", "Resolver a mano") : null,
    a.derivar ? boton("derivar", "Derivar a Nivel 2") : null,
  ].filter(Boolean);

  const sinAcciones = esOperador ? MSJ.sinAcciones[c.estado] : MSJ.soloLectura;

  return (
    <section className="panel panel--resolucion" aria-labelledby="titulo-resolucion">
      <h2 id="titulo-resolucion" ref={tituloRef} tabIndex={-1}>
        Resolución
      </h2>
      <div aria-live="polite" aria-atomic="true">
        {aviso}
      </div>
      {botones.length > 0 ? (
        <div className="acciones" role="group" aria-label="Acciones de resolución">
          {botones}
        </div>
      ) : sinAcciones ? (
        <p className="nota">{sinAcciones}</p>
      ) : null}

      {r ? (
        <>
          <h3>Respuesta enviada</h3>
          <dl className="datos">
            <Fila etiqueta="Origen">{ORIGENES[r.origen] ?? r.origen}</Fila>
            {r.marca_codigo ? <Fila etiqueta="Marca">{etiquetaMarca(r.marca_codigo)}</Fila> : null}
            <Fila etiqueta="Registrada por">{r.operador_id === usuario.id ? `Vos (${usuario.nombre})` : "Otro operador de la mesa"}</Fila>
            <Fila etiqueta="Fecha">{formatearFechaHora(r.fecha_envio)}</Fila>
            {r.motivo ? (
              <Fila etiqueta="Motivo">
                <TextoPlano texto={r.motivo} />
              </Fila>
            ) : null}
            {r.conocimiento_estado ? (
              <Fila etiqueta="Conocimiento">{`Respuesta ${ESTADOS_CONOCIMIENTO[r.conocimiento_estado] ?? r.conocimiento_estado}`}</Fila>
            ) : null}
          </dl>
          <TextoPlano texto={r.texto} className="caja-texto" />
          <div className="acciones">
            <button type="button" className="boton" onClick={() => void copiar()}>
              Copiar respuesta
            </button>
            <p className="nota acciones__mensaje" aria-live="polite">
              {copia}
            </p>
          </div>
        </>
      ) : null}

      {c.respuestas_descartadas?.length ? (
        <>
          <h3>Respuestas que no resolvieron</h3>
          <ul className="derivaciones">
            {c.respuestas_descartadas.map((d) => (
              <li key={d.id} className="derivacion">
                <dl className="datos">
                  <Fila etiqueta="Enviada el">{formatearFechaHora(d.fecha_envio)}</Fila>
                  <Fila etiqueta="Origen">{ORIGENES[d.origen] ?? d.origen}</Fila>
                  <Fila etiqueta="Respuesta">
                    <TextoPlano texto={d.texto} />
                  </Fila>
                  <Fila etiqueta="No resolvió porque">
                    <TextoPlano texto={d.motivo_descarte} />
                  </Fila>
                  <Fila etiqueta="Marcada el">{formatearFechaHora(d.descartada_en)}</Fila>
                </dl>
              </li>
            ))}
          </ul>
        </>
      ) : null}

      {derivaciones.length > 0 ? (
        <>
          <h3>Derivaciones a Nivel 2</h3>
          <ul className="derivaciones">
            {derivaciones.map((d) => (
              <Derivacion key={d.id} d={d} areas={areasNivel2} />
            ))}
          </ul>
        </>
      ) : null}
    </section>
  );
});
