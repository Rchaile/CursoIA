import { useCallback, useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { ErrorApi, mensajeDeError } from "../api/client";
import { CODIGO_CONSULTA, obtenerConsulta, pedirSugerencia } from "../api/consultas";
import type { ConsultaDetalle, SugerenciaRespuesta } from "../api/tipos";
import { EstadoCargando, EstadoError } from "../components/Estado";
import { Pagina } from "../components/Pagina";
import { TextoPlano } from "../components/TextoPlano";
import { Toast } from "../components/Toast";
import { accionesDisponibles, type AccionesDisponibles } from "../consultas/acciones";
import {
  DialogoCerrar,
  DialogoCorregir,
  DialogoDerivar,
  DialogoDescartar,
  DialogoManual,
  DialogoNivel2,
  DialogoRetorno,
  DialogoRevision,
  DialogoUsar,
  type PropsDialogo,
  type TipoDialogo,
} from "../consultas/DialogosResolucion";
import { EstadoInsignia } from "../consultas/EstadoInsignia";
import { DialogoEditar } from "../consultas/DialogoEditar";
import { admiteEdicion, admiteSugerencia } from "../consultas/estados";
import { formatearFecha, formatearFechaHora } from "../consultas/formato";
import { MSJ } from "../consultas/mensajes";
import { PanelSugerencia } from "../consultas/PanelSugerencia";
import { SeccionResolucion } from "../consultas/SeccionResolucion";
import { nombreEnCatalogo, useCatalogo } from "../consultas/useCatalogo";
import { situacionDeConsulta, situacionDeRespuesta } from "../consultas/vista";
import { useSesion } from "../sesion/contexto";
import { NoEncontrada } from "./NoEncontrada";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

/** Estado de navegación que deja la pantalla 2 al registrar. */
export interface EstadoNavegacionDetalle {
  registrada?: number;
  pedirSugerencia?: boolean;
}

type Carga = { tipo: "cargando" } | { tipo: "error"; mensaje: string; noEncontrada: boolean } | { tipo: "ok"; consulta: ConsultaDetalle };

interface Aviso {
  tipo: "info" | "error";
  texto: string;
}

function AvisoAccion({ aviso, onCerrar }: { aviso: Aviso; onCerrar: () => void }) {
  return (
    <div className={`aviso aviso--${aviso.tipo === "error" ? "error" : "info"} banner`}>
      <span aria-hidden="true">{aviso.tipo === "error" ? "⚠ " : "ℹ "}</span>
      <span>{aviso.texto}</span>
      <button type="button" className="boton" onClick={onCerrar}>
        Cerrar aviso
      </button>
    </div>
  );
}

/** El diálogo abierto, solo si la acción sigue disponible para el detalle actual. */
function dialogoAbierto(tipo: TipoDialogo | null, a: AccionesDisponibles, props: PropsDialogo) {
  const s = a.sugerencia;
  switch (tipo) {
    case "usar":
      return a.usar && s ? <DialogoUsar {...props} sugerencia={s} /> : null;
    case "corregir":
      return a.corregir && s ? <DialogoCorregir {...props} sugerencia={s} /> : null;
    case "descartar":
      return a.descartar && s ? <DialogoDescartar {...props} sugerencia={s} /> : null;
    case "manual":
      return a.manual ? <DialogoManual {...props} /> : null;
    case "derivar":
      return a.derivar ? <DialogoDerivar {...props} /> : null;
    case "retorno":
      return a.retorno ? <DialogoRetorno {...props} derivacion={a.retorno} /> : null;
    case "nivel2":
      return a.nivel2 ? <DialogoNivel2 {...props} derivacion={a.nivel2} /> : null;
    case "cerrar":
      return a.cerrar ? <DialogoCerrar {...props} /> : null;
    case "revisarSugerencia":
      return a.revisarSugerencia && s ? <DialogoRevision {...props} sugerencia={s} /> : null;
    case "revisarEntrada":
      return a.revisarEntrada ? <DialogoRevision {...props} sugerencia={null} /> : null;
    default:
      return null;
  }
}

/**
 * Pantallas 3 · Consulta con sugerencia, 3b · Consulta sin sugerencia, 4 · Diálogos de resolución y
 * 5 · Confirmaciones (misma ruta, distinto estado).
 */
/** "Consulta #1024 · Asunto"; sin asunto, solo el número. */
function tituloConsulta(numero: number, asunto?: string | null): string {
  return asunto ? `Consulta #${numero} · ${asunto}` : `Consulta #${numero}`;
}

export function DetalleConsulta() {
  const { id = "" } = useParams();
  if (!UUID.test(id)) return <NoEncontrada />;
  return <Detalle key={id} id={id} />;
}

function Detalle({ id }: { id: string }) {
  const sesion = useSesion();
  const perfil = sesion.perfil.codigo;
  // Mesa compartida: el operador actúa sobre cualquiera; el supervisor, solo sobre las que registró (docs/07).
  const puedeActuar = useCallback(
    (c: ConsultaDetalle) => perfil === "OPERADOR" || (perfil === "SUPERVISOR" && c.operador_id === sesion.usuario.id),
    [perfil, sesion.usuario.id],
  );
  const location = useLocation();
  const navigate = useNavigate();
  const navegacion = useRef<EstadoNavegacionDetalle>((location.state as EstadoNavegacionDetalle | null) ?? {});

  const [carga, setCarga] = useState<Carga>({ tipo: "cargando" });
  const [respuesta, setRespuesta] = useState<SugerenciaRespuesta | null>(null);
  const [generando, setGenerando] = useState(false);
  const [aviso, setAviso] = useState<Aviso | null>(
    navegacion.current.registrada ? { tipo: "info", texto: `Consulta #${navegacion.current.registrada} registrada.` } : null,
  );
  const enCurso = useRef<AbortController | null>(null);
  const autoPedido = useRef(false);
  const tituloPanel = useRef<HTMLHeadingElement>(null);
  const tituloResolucion = useRef<HTMLHeadingElement>(null);
  const tituloDatos = useRef<HTMLHeadingElement>(null);
  const [editando, setEditando] = useState(false);
  const consultaActual = useRef<ConsultaDetalle | null>(null);
  const [dialogo, setDialogo] = useState<TipoDialogo | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [avisoResolucion, setAvisoResolucion] = useState<Aviso | null>(null);
  const areasNivel2 = useCatalogo("area_nivel2");
  const canales = useCatalogo("canal");
  const areas = useCatalogo("area");
  const modulos = useCatalogo("modulo");

  const cargar = useCallback(
    async (silencioso = false) => {
      if (!silencioso) setCarga({ tipo: "cargando" });
      try {
        const consulta = await obtenerConsulta(id);
        consultaActual.current = consulta;
        setCarga({ tipo: "ok", consulta });
      } catch (e) {
        setCarga({ tipo: "error", mensaje: mensajeDeError(e), noEncontrada: e instanceof ErrorApi && e.status === 404 });
      }
    },
    [id],
  );

  useEffect(() => {
    void cargar();
    return () => enCurso.current?.abort();
  }, [cargar]);

  const pedir = useCallback(
    async (reintento: boolean) => {
      if (enCurso.current) return; // sin doble envío
      const control = new AbortController();
      enCurso.current = control;
      setAviso(null);
      setGenerando(true);
      try {
        const r = await pedirSugerencia(id, reintento, control.signal);
        setRespuesta(r);
        setCarga((c) => (c.tipo === "ok" ? { tipo: "ok", consulta: { ...c.consulta, estado: r.estado_consulta } } : c));
        // T-22: la sugerencia guardada y la nueva `version` llegan con el detalle (las acciones las necesitan).
        void cargar(true);
      } catch (e) {
        const codigo = e instanceof ErrorApi ? e.codigo : "";
        setRespuesta(null);
        if (codigo === CODIGO_CONSULTA.CANCELADO) {
          setAviso({ tipo: "info", texto: MSJ.cancelado });
          void cargar(true);
        } else if (codigo === CODIGO_CONSULTA.CONFLICTO_CONCURRENTE) {
          setAviso({ tipo: "error", texto: MSJ.conflictoConcurrente });
          void cargar(true);
        } else if (codigo === CODIGO_CONSULTA.ESTADO_NO_ADMITE_SUGERENCIA) {
          // Respaldo: `admiteSugerencia` ya oculta el botón (sugerencia utilizable o `revisada_manualmente`);
          // si igual llega el 409 (p. ej. otro operador actuó), se avisa y el detalle recargado decide.
          if (consultaActual.current?.estado === "EN_ANALISIS") {
            setAviso({ tipo: "error", texto: `${MSJ.noAdmiteRepedir} ${MSJ.recargado}` });
          } else {
            setAviso({ tipo: "error", texto: MSJ.estadoNoAdmite });
          }
          void cargar(true);
        } else {
          setAviso({ tipo: "error", texto: mensajeDeError(e) });
        }
      } finally {
        enCurso.current = null;
        setGenerando(false);
        // Foco al resultado (o al aviso) para que el lector de pantalla lo lea.
        setTimeout(() => tituloPanel.current?.focus(), 0);
      }
    },
    [id, cargar],
  );

  // "Registrar y pedir sugerencia" (pantalla 2): se pide una sola vez y se limpia el estado de navegación.
  useEffect(() => {
    if (autoPedido.current || carga.tipo !== "ok" || !navegacion.current.pedirSugerencia) return;
    autoPedido.current = true;
    navigate(location.pathname, { replace: true, state: null });
    if (puedeActuar(carga.consulta) && admiteSugerencia(carga.consulta)) void pedir(false);
  }, [carga, puedeActuar, pedir, navigate, location.pathname]);

  const cerrarDialogo = useCallback(() => setDialogo(null), []);
  const cerrarToast = useCallback(() => setToast(null), []);

  const alExito = useCallback((detalle: ConsultaDetalle, mensaje: string, foco?: RefObject<HTMLElement>) => {
    consultaActual.current = detalle;
    setCarga({ tipo: "ok", consulta: detalle });
    setRespuesta(null); // desde ahora manda el detalle devuelto por el backend
    setDialogo(null);
    setAvisoResolucion(null);
    setAviso(null);
    setToast(mensaje);
    // Los botones cambian con el estado: el foco va al título de la sección para no perderse.
    setTimeout(() => (foco ?? tituloResolucion).current?.focus(), 0);
  }, []);

  const cerrarEdicion = useCallback(() => setEditando(false), []);

  const alEditar = useCallback(
    (detalle: ConsultaDetalle, mensaje: string) => {
      setEditando(false);
      // En revisión de anonimización la acción ("Revisar texto anonimizado") está en el panel de la sugerencia.
      alExito(detalle, mensaje, detalle.estado === "REVISION_ANONIMIZACION" ? tituloPanel : tituloDatos);
    },
    [alExito],
  );

  const recargarTrasConflicto = useCallback(() => {
    setEditando(false);
    setRespuesta(null);
    setToast(MSJ.recargado);
    void cargar(true);
    setTimeout(() => tituloDatos.current?.focus(), 0);
  }, [cargar]);

  const alConflicto = useCallback(
    (e: ErrorApi) => {
      setDialogo(null);
      const generico = e.codigo === CODIGO_CONSULTA.TRANSICION_INVALIDA || e.codigo === CODIGO_CONSULTA.CONFLICTO_CONCURRENTE;
      setAvisoResolucion({ tipo: "error", texto: generico ? MSJ.otroOperador : `${e.message} ${MSJ.recargado}` });
      setRespuesta(null);
      void cargar(true);
      setTimeout(() => tituloResolucion.current?.focus(), 0);
    },
    [cargar],
  );

  const migas = (numero?: number, asunto?: string | null) => (
    <>
      <Link to="/consultas">Consultas</Link> › {numero ? tituloConsulta(numero, asunto) : "Consulta"}
    </>
  );

  if (carga.tipo === "cargando") {
    return (
      <Pagina titulo="Consulta" migas={migas()}>
        <EstadoCargando mensaje="Cargando la consulta…" />
      </Pagina>
    );
  }
  if (carga.tipo === "error") {
    if (carga.noEncontrada) return <NoEncontrada />;
    return (
      <Pagina titulo="Consulta" migas={migas()}>
        <EstadoError titulo="No pudimos cargar la consulta" mensaje={carga.mensaje} onReintentar={() => void cargar()} />
      </Pagina>
    );
  }

  const c = carga.consulta;
  const situacion = respuesta ? situacionDeRespuesta(respuesta, c) : situacionDeConsulta(c);
  const esOperador = puedeActuar(c);
  const puedePedir = esOperador && admiteSugerencia(c);
  const puedeEditar = esOperador && admiteEdicion(c.estado);
  const nombreModulo = nombreEnCatalogo(modulos.estado, c.modulo_id, c.modulo_codigo);
  const entidades = Object.entries(c.anonimizacion.cantidades);
  const acciones = accionesDisponibles(c, esOperador);
  const botonAccion = (tipo: TipoDialogo, etiqueta: string, clase = "boton") => (
    <button key={tipo} type="button" className={clase} onClick={() => setDialogo(tipo)}>
      {etiqueta}
    </button>
  );
  const accionesSugerencia = [
    acciones.revisarSugerencia ? botonAccion("revisarSugerencia", "Revisar datos resaltados", "boton boton--primario") : null,
    acciones.revisarEntrada ? botonAccion("revisarEntrada", "Revisar texto anonimizado", "boton boton--primario") : null,
    acciones.usar ? botonAccion("usar", "Usar", "boton boton--primario") : null,
    acciones.corregir ? botonAccion("corregir", "Corregir") : null,
    acciones.descartar ? botonAccion("descartar", "Descartar sugerencia") : null,
  ].filter(Boolean);

  const dato = (etiqueta: string, valor: ReactNode) => (
    <div className="datos__fila">
      <dt>{etiqueta}</dt>
      <dd>{valor}</dd>
    </div>
  );

  return (
    <Pagina titulo={tituloConsulta(c.numero, c.asunto)} migas={migas(c.numero, c.asunto)}>
      <div className="detalle">
        <section className="panel" aria-labelledby="titulo-datos">
          <div className="datos-cabecera">
            <h2 id="titulo-datos" ref={tituloDatos} tabIndex={-1}>
              Datos de la consulta
            </h2>
            {puedeEditar ? (
              <button type="button" className="boton" onClick={() => setEditando(true)}>
                Editar<span className="visualmente-oculto"> la consulta</span>
              </button>
            ) : null}
          </div>
          <dl className="datos">
            {dato("Estado", <EstadoInsignia estado={c.estado} />)}
            {dato("Fecha del problema", formatearFecha(c.fecha_problema))}
            {dato("Fecha de registro", formatearFechaHora(c.fecha_registro))}
            {dato("Canal", nombreEnCatalogo(canales.estado, c.canal_id, c.canal_codigo))}
            {dato("Solicitante", c.solicitante)}
            {dato("Área", nombreEnCatalogo(areas.estado, c.area_id, c.area_codigo))}
            {dato("Módulo", nombreModulo)}
            {c.fecha_cierre ? dato("Fecha de cierre", formatearFechaHora(c.fecha_cierre)) : null}
            {dato(
              "Anonimización",
              <>
                {c.anonimizacion.completa ? (
                  <span>
                    <span aria-hidden="true">✓ </span>Completa
                  </span>
                ) : (
                  <span>
                    <span aria-hidden="true">⚠ </span>Incompleta: requiere revisión
                  </span>
                )}
                {entidades.length > 0 ? (
                  <span className="nota"> · Datos ocultados: {entidades.map(([t, n]) => `${t} (${n})`).join(", ")}</span>
                ) : null}
              </>,
            )}
          </dl>
          <h3>Texto anonimizado</h3>
          <p className="nota">Es el único texto que recibe el asistente.</p>
          {c.texto_anonimizado ? <TextoPlano texto={c.texto_anonimizado} className="caja-texto" /> : <p>Sin texto anonimizado.</p>}
          <details className="texto-original">
            <summary>Ver texto original</summary>
            <TextoPlano texto={c.texto_original} className="caja-texto" />
          </details>
        </section>

        <PanelSugerencia
          ref={tituloPanel}
          situacion={situacion}
          fechaProblema={c.fecha_problema}
          nombreModulo={nombreModulo}
          generando={generando}
          onPedir={puedePedir ? (reintento) => void pedir(reintento) : null}
          onCancelar={() => enCurso.current?.abort()}
          aviso={aviso ? <AvisoAccion aviso={aviso} onCerrar={() => setAviso(null)} /> : null}
          acciones={accionesSugerencia.length > 0 ? accionesSugerencia : null}
        />

        <SeccionResolucion
          ref={tituloResolucion}
          consulta={c}
          acciones={acciones}
          esOperador={esOperador}
          usuario={{ id: sesion.usuario.id, nombre: sesion.usuario.nombre }}
          areasNivel2={areasNivel2.estado}
          onAbrir={setDialogo}
          aviso={avisoResolucion ? <AvisoAccion aviso={avisoResolucion} onCerrar={() => setAvisoResolucion(null)} /> : null}
        />
      </div>
      {dialogoAbierto(dialogo, acciones, { consulta: c, onCerrar: cerrarDialogo, onExito: alExito, onConflicto: alConflicto })}
      {editando && puedeEditar ? (
        <DialogoEditar
          consulta={c}
          canales={canales.estado}
          areas={areas.estado}
          modulos={modulos.estado}
          onReintentarCatalogos={() => [canales, areas, modulos].forEach((x) => x.estado.tipo === "error" && x.recargar())}
          onCerrar={cerrarEdicion}
          onExito={alEditar}
          onRecargar={recargarTrasConflicto}
        />
      ) : null}
      <Toast mensaje={toast} onCerrar={cerrarToast} />
    </Pagina>
  );
}
