import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import { mensajeDeError } from "../api/client";
import { listarConsultas, obtenerConsulta } from "../api/consultas";
import type { ConsultaDetalle, ConsultaResumen, FiltrosBandeja, Pagina as PaginaApi } from "../api/tipos";
import { EstadoCargando, EstadoError, EstadoVacio } from "../components/Estado";
import { Pagina } from "../components/Pagina";
import { Toast } from "../components/Toast";
import { accionesDisponibles, puedeActuarSobre } from "../consultas/acciones";
import { AccionesFila, type AccionFila } from "../consultas/AccionesFila";
import { ConsultaALaVista } from "../consultas/contextoDialogo";
import { DialogoAccion } from "../consultas/DialogoAccion";
import type { TipoDialogo } from "../consultas/DialogosResolucion";
import { EstadoInsignia } from "../consultas/EstadoInsignia";
import { ESTADOS, esEstadoConsulta, etiquetaMarca } from "../consultas/estados";
import { esFechaValida, formatearFecha, formatearFechaHora } from "../consultas/formato";
import { MSJ } from "../consultas/mensajes";
import { nombreEnCatalogo, useCatalogo, type EstadoCatalogo } from "../consultas/useCatalogo";
import { useSesion } from "../sesion/contexto";

export const TAMANO_BANDEJA = 20;

type Carga = { tipo: "cargando" } | { tipo: "error"; mensaje: string } | { tipo: "ok"; datos: PaginaApi<ConsultaResumen> };

/** Filtros desde la URL (así "Atrás" y recargar conservan la vista, heurística 3). Lo inválido se ignora. */
function leerFiltros(params: URLSearchParams): FiltrosBandeja {
  const estado = params.get("estado");
  const canal = Number(params.get("canal"));
  const pagina = Number(params.get("pagina"));
  const desde = params.get("desde") ?? "";
  const hasta = params.get("hasta") ?? "";
  return {
    estado: esEstadoConsulta(estado) ? estado : undefined,
    canal: Number.isInteger(canal) && canal > 0 ? canal : undefined,
    desde: esFechaValida(desde) ? desde : undefined,
    hasta: esFechaValida(hasta) ? hasta : undefined,
    pagina: Number.isInteger(pagina) && pagina > 1 ? pagina : 1,
  };
}

function hayFiltros(f: FiltrosBandeja): boolean {
  return Boolean(f.estado || f.canal || f.desde || f.hasta);
}

interface PropsFiltros {
  filtros: FiltrosBandeja;
  canales: EstadoCatalogo;
  onAplicar: (f: FiltrosBandeja) => void;
  onLimpiar: () => void;
}

function FormFiltros({ filtros, canales, onAplicar, onLimpiar }: PropsFiltros) {
  const id = useId();
  const [errorHasta, setErrorHasta] = useState<string | null>(null);
  const hastaRef = useRef<HTMLInputElement>(null);

  const enviar = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    const texto = (k: string) => String(datos.get(k) ?? "");
    const desde = texto("desde");
    const hasta = texto("hasta");
    if (desde && hasta && desde > hasta) {
      setErrorHasta("La fecha «hasta» no puede ser anterior a «desde».");
      hastaRef.current?.focus();
      return;
    }
    setErrorHasta(null);
    const estado = texto("estado");
    const canal = Number(texto("canal"));
    onAplicar({
      estado: esEstadoConsulta(estado) ? estado : undefined,
      canal: canal > 0 ? canal : undefined,
      desde: desde || undefined,
      hasta: hasta || undefined,
    });
  };

  return (
    <form className="filtros" onSubmit={enviar} aria-label="Filtros de la bandeja" noValidate>
      <div className="campo">
        <label htmlFor={`${id}-estado`}>Estado</label>
        <select id={`${id}-estado`} name="estado" defaultValue={filtros.estado ?? ""}>
          <option value="">Todos</option>
          {ESTADOS.map((e) => (
            <option key={e.codigo} value={e.codigo}>
              {e.etiqueta}
            </option>
          ))}
        </select>
      </div>
      <div className="campo">
        <label htmlFor={`${id}-canal`}>Canal</label>
        <select id={`${id}-canal`} name="canal" defaultValue={filtros.canal ? String(filtros.canal) : ""}>
          <option value="">Todos</option>
          {canales.tipo === "ok"
            ? canales.items.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.nombre}
                </option>
              ))
            : null}
        </select>
        {canales.tipo === "error" ? <span className="nota">No se pudo cargar la lista de canales.</span> : null}
      </div>
      <div className="campo">
        <label htmlFor={`${id}-desde`}>Registrada desde</label>
        <input id={`${id}-desde`} name="desde" type="date" defaultValue={filtros.desde ?? ""} />
      </div>
      <div className="campo">
        <label htmlFor={`${id}-hasta`}>Registrada hasta</label>
        <input
          ref={hastaRef}
          id={`${id}-hasta`}
          name="hasta"
          type="date"
          defaultValue={filtros.hasta ?? ""}
          aria-invalid={errorHasta ? true : undefined}
          aria-describedby={errorHasta ? `${id}-hasta-error` : undefined}
        />
        {errorHasta ? (
          <span id={`${id}-hasta-error`} className="campo__error">
            {errorHasta}
          </span>
        ) : null}
      </div>
      <div className="filtros__acciones">
        <button type="submit" className="boton boton--primario">
          Filtrar
        </button>
        <button type="button" className="boton" onClick={onLimpiar}>
          Limpiar filtros
        </button>
      </div>
    </form>
  );
}

/**
 * Pantallas 1 · Bandeja de consultas y 1b · Bandeja vacía (Operador, Supervisor).
 * Mesa compartida: se ven todas las consultas. El supervisor atiende solo las que registró.
 */
export function Bandeja() {
  const sesion = useSesion();
  const puedeRegistrar = sesion.menu.includes("nueva_consulta");
  const [params, setParams] = useSearchParams();
  const clave = params.toString();
  const filtros = leerFiltros(params);
  const canales = useCatalogo("canal");
  const [carga, setCarga] = useState<Carga>({ tipo: "cargando" });
  const [intento, setIntento] = useState(0);
  const [abierta, setAbierta] = useState<{ tipo: TipoDialogo; consulta: ConsultaDetalle } | null>(null);
  /** Evita el doble clic sin deshabilitar el botón: al cancelar, el foco tiene que poder volver a él. */
  const abriendo = useRef(false);
  const [toast, setToast] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  /** Tras una acción la lista se actualiza sin desaparecer y el foco vuelve a la fila. */
  const trasAccion = useRef<string | null>(null);
  const conteo = useRef<HTMLParagraphElement>(null);

  useEffect(() => {
    const control = new AbortController();
    if (!trasAccion.current) setCarga({ tipo: "cargando" });
    listarConsultas({ ...leerFiltros(new URLSearchParams(clave)), tamano: TAMANO_BANDEJA }, control.signal).then(
      (datos) => !control.signal.aborted && setCarga({ tipo: "ok", datos }),
      (e: unknown) => !control.signal.aborted && setCarga({ tipo: "error", mensaje: mensajeDeError(e) }),
    );
    return () => control.abort();
  }, [clave, intento]);

  useEffect(() => {
    if (carga.tipo === "cargando" || !trasAccion.current) return;
    // Con un filtro de estado, la fila puede haber salido de la lista.
    (document.getElementById(`consulta-${trasAccion.current}`) ?? conteo.current)?.focus();
    trasAccion.current = null;
  }, [carga]);

  const actualizarTras = useCallback((id: string) => {
    trasAccion.current = id;
    setAbierta(null);
    setIntento((n) => n + 1);
  }, []);
  const cerrarDialogo = useCallback(() => setAbierta(null), []);
  const cerrarToast = useCallback(() => setToast(null), []);

  /** La lista no trae todo lo que necesita la acción (versión, derivación…): se pide el detalle y se abre ahí. */
  const abrir = async (c: ConsultaResumen, accion: AccionFila) => {
    if (abriendo.current) return;
    abriendo.current = true;
    setAviso(null);
    setToast(null);
    try {
      const consulta = await obtenerConsulta(c.id);
      const a = accionesDisponibles(consulta, puedeActuarSobre(sesion, consulta));
      const tipo = accion === "revisar" ? (a.revisarSugerencia ? "revisarSugerencia" : "revisarEntrada") : accion;
      if (a[tipo]) setAbierta({ tipo, consulta });
      else {
        setAviso(MSJ.accionNoDisponible(c.numero));
        actualizarTras(c.id);
      }
    } catch (e) {
      setAviso(mensajeDeError(e));
    } finally {
      abriendo.current = false;
    }
  };

  const aplicar = (f: FiltrosBandeja) => {
    const nuevos = new URLSearchParams();
    if (f.estado) nuevos.set("estado", f.estado);
    if (f.canal) nuevos.set("canal", String(f.canal));
    if (f.desde) nuevos.set("desde", f.desde);
    if (f.hasta) nuevos.set("hasta", f.hasta);
    if (f.pagina && f.pagina > 1) nuevos.set("pagina", String(f.pagina));
    setParams(nuevos);
  };

  const botonRegistrar = puedeRegistrar ? (
    <Link to="/consultas/nueva" className="boton boton--primario">
      Registrar consulta
    </Link>
  ) : undefined;

  // Página fuera de rango: el backend devuelve items=[] con total>0. No es una bandeja vacía.
  const fueraDeRango = carga.tipo === "ok" && carga.datos.items.length === 0 && carga.datos.total > 0;
  const vacia1b = carga.tipo === "ok" && carga.datos.total === 0 && !hayFiltros(filtros);
  let contenido;
  if (carga.tipo === "cargando") {
    contenido = <EstadoCargando mensaje="Cargando consultas…" />;
  } else if (carga.tipo === "error") {
    contenido = (
      <EstadoError titulo="No pudimos cargar la bandeja" mensaje={carga.mensaje} onReintentar={() => setIntento((n) => n + 1)} />
    );
  } else if (fueraDeRango) {
    contenido = (
      <EstadoVacio
        mensaje={MSJ.paginaFueraDeRango}
        accion={
          <button type="button" className="boton boton--primario" onClick={() => aplicar({ ...filtros, pagina: 1 })}>
            Ir a la página 1
          </button>
        }
      />
    );
  } else if (carga.datos.items.length === 0) {
    // 1b · Bandeja vacía (mesa compartida: "No hay", no "No tenés").
    contenido = hayFiltros(filtros) ? (
      <EstadoVacio
        mensaje={MSJ.bandejaSinResultados}
        accion={
          <button type="button" className="boton" onClick={() => setParams(new URLSearchParams())}>
            Limpiar filtros
          </button>
        }
      />
    ) : (
      <EstadoVacio mensaje={MSJ.bandejaVacia} accion={botonRegistrar} />
    );
  } else {
    const { items, total, pagina, tamano } = carga.datos;
    const porPagina = tamano > 0 ? tamano : TAMANO_BANDEJA; // un tamano 0 daría Infinity
    const paginas = Math.max(1, Math.ceil(total / porPagina));
    const primero = (pagina - 1) * porPagina + 1;
    const ultimo = primero + items.length - 1;
    contenido = (
      <>
        <p className="nota" role="status" ref={conteo} tabIndex={-1}>
          Mostrando {primero}–{ultimo} de {total} {total === 1 ? "consulta" : "consultas"}
        </p>
        <div className="tabla-contenedor">
          <table className="tabla">
            <caption className="visualmente-oculto">
              Consultas de la mesa, página {pagina} de {paginas}
            </caption>
            <thead>
              <tr>
                <th scope="col">Nº</th>
                <th scope="col">Asunto</th>
                <th scope="col">Estado</th>
                <th scope="col">Fecha de registro</th>
                <th scope="col">Fecha del problema</th>
                <th scope="col">Canal</th>
                <th scope="col">Solicitante</th>
                <th scope="col">Marca</th>
                <th scope="col" className="celda-acciones">
                  Acciones
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((c) => (
                <tr key={c.id}>
                  <td>
                    <Link id={`consulta-${c.id}`} to={`/consultas/${c.id}`}>
                      <span className="visualmente-oculto">Consulta </span>#{c.numero}
                    </Link>
                  </td>
                  <td className="celda-asunto">
                    {c.asunto ? (
                      <span className="asunto-recortado" title={c.asunto}>
                        {c.asunto}
                      </span>
                    ) : (
                      <span className="atenuado">(sin asunto)</span>
                    )}
                  </td>
                  <td>
                    <EstadoInsignia estado={c.estado} />
                  </td>
                  <td>{formatearFechaHora(c.fecha_registro)}</td>
                  <td>{formatearFecha(c.fecha_problema)}</td>
                  <td>{nombreEnCatalogo(canales.estado, c.canal_id, c.canal_codigo)}</td>
                  <td>{c.solicitante}</td>
                  <td>{etiquetaMarca(c.marca_codigo)}</td>
                  <td className="celda-acciones">
                    <AccionesFila
                      consulta={c}
                      puedeActuar={puedeActuarSobre(sesion, c)}
                      onAccion={(x, accion) => void abrir(x, accion)}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {paginas > 1 ? (
          <nav className="paginacion" aria-label="Paginación">
            <button type="button" className="boton" disabled={pagina <= 1} onClick={() => aplicar({ ...filtros, pagina: pagina - 1 })}>
              Anterior
            </button>
            <span>
              Página {pagina} de {paginas}
            </span>
            <button
              type="button"
              className="boton"
              disabled={pagina >= paginas}
              onClick={() => aplicar({ ...filtros, pagina: pagina + 1 })}
            >
              Siguiente
            </button>
          </nav>
        ) : null}
      </>
    );
  }

  return (
    <Pagina titulo="Bandeja de consultas">
      <div className="barra-pagina">
        <p className="nota">Mesa compartida: se muestran las consultas de todos los operadores.</p>
        {vacia1b ? null : botonRegistrar}
      </div>
      <FormFiltros
        key={`${clave}-${canales.estado.tipo}`}
        filtros={filtros}
        canales={canales.estado}
        onAplicar={aplicar}
        onLimpiar={() => setParams(new URLSearchParams())}
      />
      <div aria-live="polite">
        {aviso ? (
          <p className="aviso aviso--error">
            <span aria-hidden="true">⚠ </span>
            {aviso}
          </p>
        ) : null}
      </div>
      {contenido}
      {abierta ? (
        <ConsultaALaVista.Provider value={abierta.consulta}>
          <DialogoAccion
            tipo={abierta.tipo}
            acciones={accionesDisponibles(abierta.consulta, puedeActuarSobre(sesion, abierta.consulta))}
            consulta={abierta.consulta}
            onCerrar={cerrarDialogo}
            onExito={(d, mensaje) => {
              setToast(mensaje);
              actualizarTras(d.id);
            }}
            onConflicto={(e) => {
              setAviso(`${e.message} Actualizamos la lista.`);
              actualizarTras(abierta.consulta.id);
            }}
          />
        </ConsultaALaVista.Provider>
      ) : null}
      <Toast mensaje={toast} onCerrar={cerrarToast} />
    </Pagina>
  );
}
