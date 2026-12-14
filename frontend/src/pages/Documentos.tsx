/**
 * Pantalla 7 · Documentos (Referente, HU-07). Lista paginada agrupada por sección con la última versión y su
 * estado; alta de documento, carga de versión, versiones y baja. Mientras haya versiones procesándose la lista
 * se actualiza sola cada 5 s (anuncio discreto en `aria-live` al terminar). El backend controla el perfil.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { mensajeDeError } from "../api/client";
import { listarDocumentos, reintentarVersion } from "../api/documentos";
import type { DocumentoCreado, DocumentoResumen, Pagina as PaginaApi, VersionCargada, VersionResumen } from "../api/tipos";
import { EstadoCargando, EstadoError, EstadoVacio } from "../components/Estado";
import { Pagina } from "../components/Pagina";
import { TextoPlano } from "../components/TextoPlano";
import { Toast } from "../components/Toast";
import { formatearVigencia } from "../consultas/formato";
import { useCatalogo, type EstadoCatalogo } from "../consultas/useCatalogo";
import { DialogoBaja } from "../documentos/DialogoBaja";
import { DialogoCargarVersion, type DocumentoDestino } from "../documentos/DialogoCargarVersion";
import { DialogoNuevoDocumento } from "../documentos/DialogoNuevoDocumento";
import { datosEstadoVersion, enProceso, textoMotivo } from "../documentos/estados";
import { EstadoVersionInsignia } from "../documentos/EstadoVersionInsignia";
import { INTERVALO_SONDEO_S, MSJ_DOC } from "../documentos/mensajes";
import { PanelVersiones } from "../documentos/PanelVersiones";
import { diaAnterior } from "../documentos/vigencia";
import { useSesion } from "../sesion/contexto";

export const TAMANO_DOCUMENTOS = 20;
export const INTERVALO_SONDEO_MS = INTERVALO_SONDEO_S * 1000;

type Carga =
  | { tipo: "cargando" }
  | { tipo: "error"; mensaje: string }
  | { tipo: "ok"; datos: PaginaApi<DocumentoResumen>; actualizado: Date };

function nombreDe(estado: EstadoCatalogo, id: number, respaldo: string): string {
  return (estado.tipo === "ok" ? estado.items.find((i) => i.id === id)?.nombre : undefined) ?? respaldo;
}

function horaArgentina(d: Date): string {
  return new Intl.DateTimeFormat("es-AR", {
    timeZone: "America/Argentina/Buenos_Aires",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(d);
}

function leerPagina(params: URLSearchParams): number {
  const n = Number(params.get("pagina"));
  return Number.isInteger(n) && n > 1 ? n : 1;
}

/** Versiones que terminaron de procesarse entre dos lecturas de la lista (para el anuncio `aria-live`). */
function terminadas(antes: DocumentoResumen[], ahora: DocumentoResumen[]): string[] {
  const previos = new Map(antes.map((d) => [d.id, d.ultima_version]));
  return ahora.flatMap((d) => {
    const prev = previos.get(d.id);
    const v = d.ultima_version;
    if (!prev || !v || prev.id !== v.id || !enProceso(prev.estado) || enProceso(v.estado)) return [];
    return [MSJ_DOC.terminada(v.numero, d.titulo, datosEstadoVersion(v.estado).etiqueta)];
  });
}

export function Documentos() {
  const sesion = useSesion();
  if (!sesion.menu.includes("documentos")) {
    return (
      <Pagina titulo="Documentos">
        <p className="aviso aviso--info">
          <span aria-hidden="true">ℹ </span>
          {MSJ_DOC.soloReferente}
        </p>
      </Pagina>
    );
  }
  return <PantallaDocumentos />;
}

function PantallaDocumentos() {
  const [params, setParams] = useSearchParams();
  const pagina = leerPagina(params);
  const secciones = useCatalogo("seccion");
  const tipos = useCatalogo("tipo_documento");
  const [carga, setCarga] = useState<Carga>({ tipo: "cargando" });
  const [recarga, setRecarga] = useState({ n: 0, silenciosa: false });
  const [actualizando, setActualizando] = useState(false);
  const [anuncio, setAnuncio] = useState("");
  const [toast, setToast] = useState<string | null>(null);
  const [abiertos, setAbiertos] = useState<Set<string>>(new Set());
  const [panelesProcesando, setPanelesProcesando] = useState<Set<string>>(new Set());
  const [enfocarPanel, setEnfocarPanel] = useState<{ id: string; n: number }>({ id: "", n: 0 });
  const previos = useRef<DocumentoResumen[] | null>(null);
  const enVuelo = useRef(false);
  const [reintentando, setReintentando] = useState(false);
  const [avisoCierre, setAvisoCierre] = useState<{ docId: string; texto: string } | null>(null);

  const [nuevo, setNuevo] = useState({ abierto: false, n: 0 });
  const [cargar, setCargar] = useState<{ abierto: boolean; n: number; doc: DocumentoDestino | null; recienCreado: boolean }>({
    abierto: false,
    n: 0,
    doc: null,
    recienCreado: false,
  });
  const [baja, setBaja] = useState<{ abierto: boolean; n: number; version: VersionResumen | null; titulo: string }>({
    abierto: false,
    n: 0,
    version: null,
    titulo: "",
  });

  useEffect(() => {
    const control = new AbortController();
    if (!recarga.silenciosa) {
      previos.current = null;
      setCarga({ tipo: "cargando" });
    }
    enVuelo.current = true;
    listarDocumentos(pagina, TAMANO_DOCUMENTOS, control.signal)
      .then(
        (datos) => {
          if (control.signal.aborted) return;
          if (previos.current) {
            const fin = terminadas(previos.current, datos.items);
            if (fin.length > 0) setAnuncio(fin.join(" "));
          }
          previos.current = datos.items;
          setCarga({ tipo: "ok", datos, actualizado: new Date() });
        },
        (e: unknown) => {
          if (control.signal.aborted) return;
          // Una actualización silenciosa que falla no borra la lista: avisa y conserva los datos.
          if (recarga.silenciosa && previos.current) setAnuncio(MSJ_DOC.noSePudoActualizar);
          else setCarga({ tipo: "error", mensaje: mensajeDeError(e) });
        },
      )
      .finally(() => {
        if (control.signal.aborted) return;
        enVuelo.current = false;
        setActualizando(false);
      });
    return () => control.abort();
  }, [pagina, recarga]);

  const actualizar = useCallback(() => setRecarga((r) => ({ n: r.n + 1, silenciosa: true })), []);

  const listaProcesando = carga.tipo === "ok" && carga.datos.items.some((d) => d.ultima_version && enProceso(d.ultima_version.estado));
  const hayProcesando = listaProcesando || panelesProcesando.size > 0;

  // Sondeo mientras haya versiones procesándose. No consulta con la pestaña oculta ni mientras el pedido anterior
  // sigue en vuelo (con la red lenta, un tick nuevo abortaría la respuesta pendiente y la lista no avanzaría).
  useEffect(() => {
    if (!hayProcesando) return;
    const t = setInterval(() => {
      if (document.visibilityState !== "hidden" && !enVuelo.current) actualizar();
    }, INTERVALO_SONDEO_MS);
    return () => clearInterval(t);
  }, [hayProcesando, actualizar]);

  const onProcesando = useCallback((id: string, procesando: boolean) => {
    setPanelesProcesando((prev) => {
      if (prev.has(id) === procesando) return prev;
      const n = new Set(prev);
      if (procesando) n.add(id);
      else n.delete(id);
      return n;
    });
  }, []);

  // El aviso de cierre automático vale para un documento: se descarta al pasar a otro.
  const cambiarDeDocumento = (id: string) => setAvisoCierre((a) => (a && a.docId !== id ? null : a));

  const alternar = (id: string) => {
    cambiarDeDocumento(id);
    setAbiertos((prev) => {
      const n = new Set(prev);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  };

  const irAPagina = (p: number) => setParams(p > 1 ? new URLSearchParams({ pagina: String(p) }) : new URLSearchParams());

  const abrirCargar = (doc: DocumentoDestino, recienCreado = false) => {
    cambiarDeDocumento(doc.id);
    setCargar((c) => ({ abierto: true, n: c.n + 1, doc, recienCreado }));
  };

  const alCrear = (doc: DocumentoCreado) => {
    setNuevo((s) => ({ ...s, abierto: false }));
    abrirCargar({ id: doc.id, titulo: doc.titulo }, true);
    actualizar();
  };

  const alCargar = (v: VersionCargada, previas: VersionResumen[]) => {
    const titulo = cargar.doc?.titulo ?? "";
    setCargar((c) => ({ ...c, abierto: false }));
    let mensaje = MSJ_DOC.versionCargada(v.numero, titulo);
    if (v.version_cerrada_id) {
      const cerrada = previas.find((p) => p.id === v.version_cerrada_id);
      const fecha = diaAnterior(v.vigencia_desde);
      mensaje += MSJ_DOC.versionCerrada(cerrada?.numero ?? null, fecha);
      // Además del toast, aviso persistente en el panel de versiones del documento (abierto para mostrarlo).
      setAvisoCierre({ docId: v.documento_id, texto: MSJ_DOC.avisoCierre(cerrada?.numero ?? null, fecha, v.numero) });
      setAbiertos((prev) => new Set(prev).add(v.documento_id));
    }
    setToast(mensaje);
    actualizar();
  };

  const alDarDeBaja = (v: VersionResumen) => {
    setBaja((b) => ({ ...b, abierto: false }));
    setToast(MSJ_DOC.bajaOk(v.numero, baja.titulo));
    setEnfocarPanel((f) => ({ id: v.documento_id, n: f.n + 1 }));
    actualizar();
  };

  const reintentar = async (versionId: string, numeroVersion: number, doc: DocumentoResumen) => {
    if (reintentando) return;
    setReintentando(true);
    cambiarDeDocumento(doc.id);
    try {
      await reintentarVersion(versionId);
      setToast(MSJ_DOC.reintentoOk(numeroVersion, doc.titulo));
      // El botón desaparece: se muestran las versiones y el foco va a su título.
      setAbiertos((prev) => new Set(prev).add(doc.id));
      setEnfocarPanel((f) => ({ id: doc.id, n: f.n + 1 }));
    } catch (e) {
      setToast(mensajeDeError(e));
    } finally {
      setReintentando(false);
      actualizar();
    }
  };

  const cerrarToast = useCallback(() => setToast(null), []);

  let contenido;
  if (carga.tipo === "cargando") {
    contenido = <EstadoCargando mensaje={MSJ_DOC.cargando} />;
  } else if (carga.tipo === "error") {
    contenido = <EstadoError titulo={MSJ_DOC.errorLista} mensaje={carga.mensaje} onReintentar={() => setRecarga((r) => ({ n: r.n + 1, silenciosa: false }))} />;
  } else if (carga.datos.items.length === 0 && carga.datos.total > 0) {
    contenido = (
      <EstadoVacio
        mensaje={MSJ_DOC.paginaFueraDeRango}
        accion={
          <button type="button" className="boton boton--primario" onClick={() => irAPagina(1)}>
            Ir a la página 1
          </button>
        }
      />
    );
  } else if (carga.datos.items.length === 0) {
    contenido = <EstadoVacio mensaje={MSJ_DOC.vacio} />;
  } else {
    const { items, total, tamano } = carga.datos;
    const porPagina = tamano > 0 ? tamano : TAMANO_DOCUMENTOS;
    const paginas = Math.max(1, Math.ceil(total / porPagina));
    const primero = (carga.datos.pagina - 1) * porPagina + 1;
    const ultimo = primero + items.length - 1;
    const grupos = new Map<string, DocumentoResumen[]>();
    for (const d of items) {
      const seccion = d.seccion_nombre || nombreDe(secciones.estado, d.seccion_id, `Sección ${d.seccion_id}`);
      grupos.set(seccion, [...(grupos.get(seccion) ?? []), d]);
    }
    const ordenados = [...grupos.entries()].sort(([a], [b]) => a.localeCompare(b, "es"));
    contenido = (
      <>
        <p className="nota">
          Mostrando {primero}–{ultimo} de {total} {total === 1 ? "documento" : "documentos"}, agrupados por sección · Actualizado a las{" "}
          {horaArgentina(carga.actualizado)}
        </p>
        {ordenados.map(([seccion, docs]) => (
          <section key={seccion} className="seccion-documentos" aria-labelledby={`sec-${docs[0]?.id}`}>
            <h2 id={`sec-${docs[0]?.id}`}>{seccion}</h2>
            <ul className="documentos">
              {docs.map((d) => {
                const v = d.ultima_version;
                const abierto = abiertos.has(d.id);
                const idPanel = `versiones-${d.id}`;
                return (
                  <li key={d.id} className="documento">
                    <article aria-labelledby={`doc-${d.id}`}>
                      <h3 id={`doc-${d.id}`} className="documento__titulo">
                        {d.titulo}
                      </h3>
                      <p className="nota">
                        {nombreDe(tipos.estado, d.tipo_documento_id, "Tipo sin nombre")} · {d.cantidad_versiones}{" "}
                        {d.cantidad_versiones === 1 ? "versión" : "versiones"}
                      </p>
                      {v ? (
                        <div className="documento__ultima">
                          <p>
                            Última versión: <strong>v{v.numero}</strong>, vigente {formatearVigencia(v.vigencia_desde, v.vigencia_hasta)}{" "}
                            <EstadoVersionInsignia estado={v.estado} />
                          </p>
                          {v.estado === "PARA_REVISION" ? (
                            <div className="aviso aviso--advertencia">
                              <TextoPlano className="motivo" texto={textoMotivo(v.motivo_revision)} />
                              <p className="nota">{MSJ_DOC.queHacerRevision}</p>
                              <button type="button" className="boton" disabled={reintentando} onClick={() => void reintentar(v.id, v.numero, d)}>
                                Continuar indexación<span className="visualmente-oculto"> de «{d.titulo}»</span>
                              </button>
                            </div>
                          ) : null}
                        </div>
                      ) : (
                        <p className="nota">{MSJ_DOC.sinVersiones}</p>
                      )}
                      <div className="acciones">
                        <button
                          type="button"
                          className={`boton${v ? "" : " boton--primario"}`}
                          onClick={() => abrirCargar({ id: d.id, titulo: d.titulo })}
                        >
                          {v ? "Cargar versión" : "Cargar primera versión"}
                          <span className="visualmente-oculto"> de «{d.titulo}»</span>
                        </button>
                        {d.cantidad_versiones > 0 ? (
                          <button
                            type="button"
                            className="boton"
                            aria-expanded={abierto}
                            aria-controls={abierto ? idPanel : undefined}
                            onClick={() => alternar(d.id)}
                          >
                            {abierto ? "Ocultar versiones" : `Ver versiones (${d.cantidad_versiones})`}
                            <span className="visualmente-oculto"> de «{d.titulo}»</span>
                          </button>
                        ) : null}
                      </div>
                      {abierto ? (
                        <PanelVersiones
                          id={idPanel}
                          documentoId={d.id}
                          titulo={d.titulo}
                          marca={recarga.n}
                          enfocar={enfocarPanel.id === d.id ? enfocarPanel.n : 0}
                          onProcesando={onProcesando}
                          avisoCierre={avisoCierre?.docId === d.id ? avisoCierre.texto : null}
                          onCerrarAvisoCierre={() => setAvisoCierre(null)}
                          onReintentar={(version) => void reintentar(version.id, version.numero, d)}
                          reintentando={reintentando}
                          onDarDeBaja={(version) => setBaja((b) => ({ abierto: true, n: b.n + 1, version, titulo: d.titulo }))}
                        />
                      ) : null}
                    </article>
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
        {paginas > 1 ? (
          <nav className="paginacion" aria-label="Paginación">
            <button type="button" className="boton" disabled={carga.datos.pagina <= 1} onClick={() => irAPagina(carga.datos.pagina - 1)}>
              Anterior
            </button>
            <span>
              Página {carga.datos.pagina} de {paginas}
            </span>
            <button type="button" className="boton" disabled={carga.datos.pagina >= paginas} onClick={() => irAPagina(carga.datos.pagina + 1)}>
              Siguiente
            </button>
          </nav>
        ) : null}
      </>
    );
  }

  return (
    <Pagina titulo="Documentos">
      <div className="barra-pagina">
        <p className="nota">Las versiones nuevas se procesan en segundo plano; el asistente solo usa las Indexadas.</p>
        <div className="acciones acciones--barra">
          <button
            type="button"
            className="boton"
            disabled={actualizando}
            aria-busy={actualizando}
            onClick={() => {
              setActualizando(true);
              actualizar();
            }}
          >
            Actualizar
          </button>
          <button type="button" className="boton boton--primario" onClick={() => setNuevo((s) => ({ abierto: true, n: s.n + 1 }))}>
            Nuevo documento
          </button>
        </div>
      </div>
      {hayProcesando ? (
        <p className="aviso aviso--info">
          <span className="spinner spinner--chico" aria-hidden="true" /> {MSJ_DOC.procesando}
        </p>
      ) : null}
      <p className="visualmente-oculto" role="status" aria-live="polite">
        {anuncio}
      </p>
      {contenido}
      <DialogoNuevoDocumento key={`nuevo-${nuevo.n}`} abierto={nuevo.abierto} onCerrar={() => setNuevo((s) => ({ ...s, abierto: false }))} onExito={alCrear} />
      <DialogoCargarVersion
        key={`cargar-${cargar.n}`}
        abierto={cargar.abierto}
        documento={cargar.doc}
        recienCreado={cargar.recienCreado}
        onCerrar={() => setCargar((c) => ({ ...c, abierto: false }))}
        onExito={alCargar}
      />
      <DialogoBaja
        key={`baja-${baja.n}`}
        abierto={baja.abierto}
        version={baja.version}
        titulo={baja.titulo}
        onCerrar={() => setBaja((b) => ({ ...b, abierto: false }))}
        onExito={alDarDeBaja}
        onDesactualizado={actualizar}
      />
      <Toast mensaje={toast} onCerrar={cerrarToast} />
    </Pagina>
  );
}
