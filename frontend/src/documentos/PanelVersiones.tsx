/** Pantalla 7 · Versiones de un documento (`GET /documentos/{id}/versiones`), con su estado y "Dar de baja". */
import { useEffect, useRef, useState } from "react";
import { mensajeDeError } from "../api/client";
import { listarVersiones } from "../api/documentos";
import type { VersionResumen } from "../api/tipos";
import { EnlaceOriginal } from "../components/EnlaceOriginal";
import { EstadoCargando, EstadoError } from "../components/Estado";
import { TextoPlano } from "../components/TextoPlano";
import { formatearFechaHora, formatearVigencia } from "../consultas/formato";
import { admiteBaja, enProceso, textoMotivo } from "./estados";
import { EstadoVersionInsignia } from "./EstadoVersionInsignia";
import { MSJ_DOC } from "./mensajes";

type Carga = { tipo: "cargando" } | { tipo: "error"; mensaje: string } | { tipo: "ok"; versiones: VersionResumen[] };

interface Props {
  id: string;
  documentoId: string;
  titulo: string;
  /** Cambia en cada actualización de la pantalla (sondeo, "Actualizar", alta o baja): vuelve a pedir. */
  marca: number;
  /** Cambia cuando hay que llevar el foco al título del panel (p. ej. tras una baja). */
  enfocar: number;
  onProcesando: (documentoId: string, procesando: boolean) => void;
  onDarDeBaja: (version: VersionResumen) => void;
  onReintentar: (version: VersionResumen) => void;
  /** Hay un reintento en vuelo: se evita el doble clic. */
  reintentando: boolean;
  /** Aviso persistente del cierre automático de una versión (hasta que se cierre o se cambie de documento). */
  avisoCierre?: string | null;
  onCerrarAvisoCierre?: () => void;
}

export function PanelVersiones({ id, documentoId, titulo, marca, enfocar, onProcesando, onDarDeBaja, onReintentar, reintentando, avisoCierre, onCerrarAvisoCierre }: Props) {
  const [carga, setCarga] = useState<Carga>({ tipo: "cargando" });
  const [intento, setIntento] = useState(0);
  const titulo3 = useRef<HTMLHeadingElement>(null);
  const hayDatos = useRef(false);
  // Foco al título pedido (p. ej. tras una baja): se aplica cuando llega la lista actualizada, porque el botón
  // que abrió el diálogo puede desaparecer con ella (la versión archivada ya no tiene "Dar de baja").
  const focoPendiente = useRef(false);
  const [respuestas, setRespuestas] = useState(0);

  useEffect(() => {
    const control = new AbortController();
    // Las actualizaciones posteriores son silenciosas: no se borra la tabla mientras llega la nueva.
    if (!hayDatos.current) setCarga({ tipo: "cargando" });
    listarVersiones(documentoId, control.signal).then(
      (versiones) => {
        if (control.signal.aborted) return;
        hayDatos.current = true;
        setCarga({ tipo: "ok", versiones });
        setRespuestas((n) => n + 1);
      },
      (e: unknown) => {
        if (control.signal.aborted) return;
        setRespuestas((n) => n + 1);
        if (hayDatos.current) return;
        setCarga({ tipo: "error", mensaje: mensajeDeError(e) });
      },
    );
    return () => control.abort();
  }, [documentoId, marca, intento]);

  const procesando = carga.tipo === "ok" && carga.versiones.some((v) => enProceso(v.estado));
  useEffect(() => {
    onProcesando(documentoId, procesando);
  }, [documentoId, procesando, onProcesando]);
  useEffect(() => () => onProcesando(documentoId, false), [documentoId, onProcesando]);

  useEffect(() => {
    if (enfocar > 0) focoPendiente.current = true;
  }, [enfocar]);
  useEffect(() => {
    if (!focoPendiente.current || respuestas === 0) return;
    focoPendiente.current = false;
    titulo3.current?.focus();
  }, [respuestas]);

  return (
    <div id={id} className="versiones">
      <h4 ref={titulo3} tabIndex={-1} className="versiones__titulo">
        Versiones de «{titulo}»
      </h4>
      {avisoCierre ? (
        <div className="aviso aviso--info aviso--cerrable">
          <p>
            <span aria-hidden="true">ℹ </span>
            {avisoCierre}
          </p>
          {onCerrarAvisoCierre ? (
            <button type="button" className="boton boton--claro" onClick={onCerrarAvisoCierre}>
              Cerrar aviso
            </button>
          ) : null}
        </div>
      ) : null}
      {carga.tipo === "cargando" ? <EstadoCargando mensaje="Cargando versiones…" /> : null}
      {carga.tipo === "error" ? (
        <EstadoError titulo="No pudimos cargar las versiones" mensaje={carga.mensaje} onReintentar={() => setIntento((n) => n + 1)} />
      ) : null}
      {carga.tipo === "ok" && carga.versiones.length === 0 ? <p className="nota">{MSJ_DOC.sinVersiones}</p> : null}
      {carga.tipo === "ok" && carga.versiones.length > 0 ? (
        <div className="tabla-contenedor">
          <table className="tabla">
            <caption className="visualmente-oculto">Versiones de «{titulo}», de la más nueva a la más vieja</caption>
            <thead>
              <tr>
                <th scope="col">Versión</th>
                <th scope="col">Vigencia</th>
                <th scope="col">Formato</th>
                <th scope="col">Cargada</th>
                <th scope="col">Estado</th>
                <th scope="col">Acción</th>
              </tr>
            </thead>
            <tbody>
              {carga.versiones.map((v) => (
                <tr key={v.id}>
                  <th scope="row">v{v.numero}</th>
                  <td>{formatearVigencia(v.vigencia_desde, v.vigencia_hasta)}</td>
                  <td>{v.formato.toUpperCase()}</td>
                  <td>{formatearFechaHora(v.creado_en)}</td>
                  <td>
                    <EstadoVersionInsignia estado={v.estado} />
                    {v.estado === "PARA_REVISION" ? <TextoPlano className="motivo" texto={textoMotivo(v.motivo_revision)} /> : null}
                  </td>
                  <td>
                    <div className="acciones">
                      <EnlaceOriginal versionId={v.id} descripcion={`${titulo}, versión ${v.numero}`} className="boton" />
                      {v.estado === "PARA_REVISION" ? (
                        <button type="button" className="boton" disabled={reintentando} onClick={() => onReintentar(v)}>
                          Continuar indexación<span className="visualmente-oculto"> de la versión {v.numero}</span>
                        </button>
                      ) : null}
                      {admiteBaja(v.estado) ? (
                        <button type="button" className="boton" onClick={() => onDarDeBaja(v)}>
                          Dar de baja<span className="visualmente-oculto"> la versión {v.numero}</span>
                        </button>
                      ) : v.estado === "PROCESANDO" ? (
                        <span className="nota">{MSJ_DOC.bajaEnProceso}</span>
                      ) : null}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}
