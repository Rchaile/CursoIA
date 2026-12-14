import { forwardRef, useId, useState, type MouseEvent, type ReactNode } from "react";
import { EnlaceOriginal } from "../components/EnlaceOriginal";
import { EstadoCargando, EstadoVacio } from "../components/Estado";
import { TextoPlano } from "../components/TextoPlano";
import { formatearVigencia } from "./formato";
import { MSJ } from "./mensajes";
import { avisosDeSugerencia, nivelConfianza, type Situacion, type VistaFuente, type VistaSugerencia } from "./vista";

/* ---------------------------------------------------------------- Piezas */

interface PropsBanner {
  titulo: string;
  mensaje: string;
  icono?: string;
  variante?: "advertencia" | "info";
  children?: ReactNode;
}

/** Banner de las situaciones sin sugerencia (pantalla 3b): ícono + título + qué pasó y qué hacer. */
export function Banner({ titulo, mensaje, icono = "⚠", variante = "advertencia", children }: PropsBanner) {
  return (
    <div className={`estado estado--${variante}`}>
      <span className="estado__icono" aria-hidden="true">
        {icono}
      </span>
      <div>
        <p className="estado__titulo">{titulo}</p>
        <p className="estado__mensaje">{mensaje}</p>
        {children ? <div className="estado__acciones">{children}</div> : null}
      </div>
    </div>
  );
}

/** Confianza con número y palabra (no solo color ni solo barra). */
export function BarraConfianza({ confianza, requiereConfirmacion }: { confianza: number | null; requiereConfirmacion: boolean }) {
  if (confianza === null) return null;
  const porcentaje = Math.round(Math.min(1, Math.max(0, confianza)) * 100);
  const nivel = nivelConfianza(confianza, requiereConfirmacion);
  return (
    <div className={`confianza confianza--${nivel}`}>
      <p className="confianza__texto">
        <span aria-hidden="true">{nivel === "baja" ? "⚠ " : nivel === "alta" ? "✓ " : "◑ "}</span>
        Confianza: {porcentaje} % · {nivel}
      </p>
      <meter className="confianza__barra" min={0} max={100} low={50} high={75} optimum={100} value={porcentaje} aria-hidden="true" />
    </div>
  );
}

/**
 * Texto del modelo como texto plano (React escapa todo; nunca HTML). Las citas `[F1]`/`[C1]` que
 * corresponden a una fuente listada se vuelven enlaces internos que llevan el foco a esa fuente.
 */
export function TextoConCitas({ texto, refs, idFuente }: { texto: string; refs: Set<string>; idFuente: (ref: string) => string }) {
  if (refs.size === 0) return <TextoPlano texto={texto} className="sugerencia__texto" />;
  const partes = texto.split(/(\[[FC]\d+\])/g);
  const irAFuente = (ref: string) => (e: MouseEvent<HTMLAnchorElement>) => {
    e.preventDefault();
    const destino = document.getElementById(idFuente(ref));
    destino?.focus();
    destino?.scrollIntoView?.({ block: "nearest" });
  };
  return (
    <div className="texto-plano sugerencia__texto">
      {partes.map((parte, i) => {
        const ref = /^\[([FC]\d+)\]$/.exec(parte)?.[1];
        if (ref && refs.has(ref)) {
          return (
            <a key={i} href={`#${idFuente(ref)}`} onClick={irAFuente(ref)} className="cita">
              {parte}
            </a>
          );
        }
        return <span key={i}>{parte}</span>;
      })}
    </div>
  );
}

function describirFuente(f: VistaFuente): string {
  if (f.tipo === "CONOCIMIENTO") {
    return f.consultaOrigenNumero ? `Caso resuelto · consulta n.º ${f.consultaOrigenNumero}` : "Caso resuelto por la mesa";
  }
  return [
    f.documento ?? "Documento sin título",
    f.seccion,
    f.version !== null ? `v${f.version}` : null,
    `vigencia ${formatearVigencia(f.desde, f.hasta)}`,
  ]
    .filter(Boolean)
    .join(" · ");
}

export function ListaFuentes({ fuentes, idFuente }: { fuentes: VistaFuente[]; idFuente: (ref: string) => string }) {
  if (fuentes.length === 0) return <p className="nota">El asistente no citó fuentes.</p>;
  return (
    <ul className="fuentes">
      {fuentes.map((f, i) => (
        <li key={f.ref ?? i} id={f.ref ? idFuente(f.ref) : undefined} tabIndex={f.ref ? -1 : undefined} className="fuente">
          {f.ref ? <span className="fuente__ref">[{f.ref}]</span> : null}
          <span>{describirFuente(f)}</span>
          {f.versionId ? (
            <EnlaceOriginal
              versionId={f.versionId}
              descripcion={`${f.documento ?? "sin título"}${f.version !== null ? `, versión ${f.version}` : ""}`}
            />
          ) : null}
          {f.versionActual !== null && f.version !== null && f.versionActual !== f.version ? (
            <span className="fuente__nota">Versión actual: v{f.versionActual}</span>
          ) : null}
          {f.vigenteALaFecha === false ? (
            <span className="fuente__nota fuente__nota--advertencia">
              <span aria-hidden="true">⚠ </span>No vigente a la fecha del problema
            </span>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

function Sugerencia({ sugerencia }: { sugerencia: VistaSugerencia }) {
  const prefijo = useId();
  const idFuente = (ref: string) => `${prefijo}-fuente-${ref}`;
  const [copia, setCopia] = useState<string | null>(null);
  const refs = new Set(sugerencia.fuentes.map((f) => f.ref).filter((r): r is string => r !== null));
  const avisos = avisosDeSugerencia(sugerencia);

  const copiar = async () => {
    try {
      if (!navigator.clipboard) throw new Error("sin portapapeles");
      await navigator.clipboard.writeText(sugerencia.texto);
      setCopia(MSJ.copiado);
    } catch {
      setCopia(MSJ.noCopiado);
    }
  };

  return (
    <div className="sugerencia">
      <BarraConfianza confianza={sugerencia.confianza} requiereConfirmacion={sugerencia.requiereConfirmacion} />
      {avisos.length > 0 ? (
        <ul className="avisos" aria-label="Avisos de la sugerencia">
          {avisos.map((a) => (
            <li key={a.clave} className={`aviso aviso--${a.tipo}`}>
              <span aria-hidden="true">{a.tipo === "advertencia" ? "⚠ " : "ℹ "}</span>
              {a.texto}
            </li>
          ))}
        </ul>
      ) : null}
      <h3>Respuesta sugerida</h3>
      <TextoConCitas texto={sugerencia.texto} refs={refs} idFuente={idFuente} />
      <div className="acciones">
        <button type="button" className="boton" onClick={() => void copiar()}>
          Copiar
        </button>
        <p className="nota acciones__mensaje" aria-live="polite">
          {copia}
        </p>
      </div>
      <h3>Fuentes citadas</h3>
      <ListaFuentes fuentes={sugerencia.fuentes} idFuente={idFuente} />
    </div>
  );
}

/* ---------------------------------------------------------------- Panel */

export interface PropsPanel {
  situacion: Situacion;
  fechaProblema: string;
  nombreModulo: string;
  generando: boolean;
  /** Si es `null`, no se muestra el botón (perfil sin permiso o estado que no admite sugerencia). */
  onPedir: ((reintento: boolean) => void) | null;
  onCancelar: () => void;
  /** Aviso de la última acción (cancelación, 409, error), dentro de una región viva. */
  aviso: ReactNode;
  /** T-22: acciones sobre la sugerencia (Usar, Corregir, Descartar, Revisar datos resaltados). */
  acciones?: ReactNode;
}

/** Panel derecho de las pantallas 3 / 3b. `aria-busy` mientras se espera a la IA. */
export const PanelSugerencia = forwardRef<HTMLHeadingElement, PropsPanel>(function PanelSugerencia(
  { situacion, fechaProblema, nombreModulo, generando, onPedir, onCancelar, aviso, acciones },
  tituloRef,
) {
  const idTitulo = useId();
  const botonPedir = (etiqueta: string, reintento: boolean, conPedir: boolean) =>
    onPedir && conPedir ? (
      <button type="button" className="boton boton--primario" onClick={() => onPedir(reintento)} disabled={generando}>
        {etiqueta}
      </button>
    ) : null;

  // Ajuste 2026-12-05: en EN_ANALISIS se puede volver a pedir si la anterior no sirvió (EX-01, EX-10,
  // descartada o sin sugerencia). `onPedir` llega solo si `admiteSugerencia` lo permite.
  const contenidoDe = (sit: Situacion, conPedir = true): ReactNode => {
    const boton = (etiqueta: string, reintento: boolean) => botonPedir(etiqueta, reintento, conPedir);
    const repedir = boton("Pedir sugerencia de nuevo", true);
    switch (sit.tipo) {
      case "sin_pedir":
        return <EstadoVacio mensaje={MSJ.sinPedir} accion={boton("Pedir sugerencia", false)} />;
      case "ia_no_disponible":
        if (sit.anterior) {
          // EX-03 al re-pedir en EN_ANALISIS: la consulta no cambió; se avisa y se sigue viendo lo anterior.
          return (
            <>
              <Banner titulo="El asistente no está disponible" mensaje={MSJ.ex03EnAnalisis}>
                {boton("Reintentar", true)}
              </Banner>
              {contenidoDe(sit.anterior, false)}
            </>
          );
        }
        return (
          <Banner titulo="El asistente no está disponible" mensaje={MSJ.ex03}>
            {boton("Reintentar", true)}
          </Banner>
        );
      case "sin_documentacion":
        return (
          <Banner titulo="Sin documentación que respalde una respuesta" mensaje={MSJ.ex01} icono="○" variante="info">
            {repedir}
          </Banner>
        );
      case "fuera_de_alcance":
        return (
          <Banner titulo="Fuera del alcance del asistente" mensaje={MSJ.ex10(nombreModulo)} icono="ℹ" variante="info">
            {repedir}
          </Banner>
        );
      case "revision_anonimizacion":
        return (
          <Banner titulo="Sugerencia en revisión de datos personales" mensaje={MSJ.ex08SinTexto}>
            {boton("Pedir sugerencia de nuevo", true)}
            {acciones}
          </Banner>
        );
      case "entrada_incompleta":
        return (
          <Banner titulo="Consulta en revisión de anonimización" mensaje={MSJ.entradaIncompleta}>
            {acciones}
          </Banner>
        );
      case "sin_sugerencia":
        return <EstadoVacio mensaje={MSJ.sinSugerencia} accion={repedir} />;
      case "descartada":
        return (
          <Banner titulo="Sugerencia descartada" mensaje={MSJ.descartada} icono="✕" variante="info">
            {repedir}
          </Banner>
        );
      case "sugerencia":
        return (
          <>
            <Sugerencia sugerencia={sit.sugerencia} />
            {acciones ? <div className="acciones acciones--sugerencia">{acciones}</div> : null}
            {onPedir && conPedir ? <div className="acciones">{boton("Pedir otra sugerencia", true)}</div> : null}
          </>
        );
    }
  };
  const contenido = contenidoDe(situacion);

  return (
    <section className="panel panel--sugerencia" aria-labelledby={idTitulo} aria-busy={generando}>
      <h2 id={idTitulo} ref={tituloRef} tabIndex={-1}>
        Sugerencia del asistente
      </h2>
      <div aria-live="polite" aria-atomic="true">
        {aviso}
      </div>
      {generando ? (
        <EstadoCargando
          mensaje={MSJ.generando(fechaProblema)}
          accion={
            <button type="button" className="boton" onClick={onCancelar}>
              Cancelar
            </button>
          }
        />
      ) : (
        contenido
      )}
    </section>
  );
});
