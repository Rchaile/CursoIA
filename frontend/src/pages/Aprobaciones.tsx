/**
 * Pantalla 6 · Bandeja de aprobación de conocimiento (Supervisor, Referente; HU-06). Lista paginada por estado
 * (`?estado=&pagina=` en la URL), detalle del caso en un panel, y Aprobar / Rechazar con confirmación.
 * El backend controla el perfil y la segregación de funciones; la pantalla solo la hace visible.
 */
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { mensajeDeError } from "../api/client";
import { listarCasos } from "../api/conocimiento";
import type { CasoConocimiento, EstadoConocimiento, Pagina as PaginaApi } from "../api/tipos";
import { EstadoCargando, EstadoError, EstadoVacio } from "../components/Estado";
import { Pagina } from "../components/Pagina";
import { Toast } from "../components/Toast";
import { etiquetaMarca } from "../consultas/estados";
import { formatearFechaHora } from "../consultas/formato";
import { nombreEnCatalogo, useCatalogo } from "../consultas/useCatalogo";
import { EstadoCasoInsignia, IndexacionCaso } from "../conocimiento/CasoInsignias";
import { DialogoAprobar } from "../conocimiento/DialogoAprobar";
import { DialogoRechazar } from "../conocimiento/DialogoRechazar";
import { esFiltroEstado, FILTROS_ESTADO, origenCaso } from "../conocimiento/estados";
import { MSJ_CONOC, nombrePersona, refConsulta, SIN_NUMERO } from "../conocimiento/mensajes";
import { PanelCaso } from "../conocimiento/PanelCaso";
import { useSesion } from "../sesion/contexto";

export const TAMANO_APROBACIONES = 20;

type Carga = { tipo: "cargando" } | { tipo: "error"; mensaje: string } | { tipo: "ok"; datos: PaginaApi<CasoConocimiento> };

export function Aprobaciones() {
  const sesion = useSesion();
  if (!sesion.menu.includes("aprobaciones")) {
    return (
      <Pagina titulo="Bandeja de aprobación">
        <p className="aviso aviso--info">
          <span aria-hidden="true">ℹ </span>
          {MSJ_CONOC.sinPermiso}
        </p>
      </Pagina>
    );
  }
  return <PantallaAprobaciones />;
}

function leerPagina(params: URLSearchParams): number {
  const n = Number(params.get("pagina"));
  return Number.isInteger(n) && n > 1 ? n : 1;
}

function PantallaAprobaciones() {
  const idFiltro = useId();
  const [params, setParams] = useSearchParams();
  const estadoParam = params.get("estado");
  const estado: EstadoConocimiento = esFiltroEstado(estadoParam) ? estadoParam : "PENDIENTE_APROBACION";
  const pagina = leerPagina(params);
  const modulos = useCatalogo("modulo");
  const [carga, setCarga] = useState<Carga>({ tipo: "cargando" });
  const [intento, setIntento] = useState(0);
  const [seleccion, setSeleccion] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [aprobar, setAprobar] = useState({ abierto: false, n: 0 });
  const [rechazar, setRechazar] = useState({ abierto: false, n: 0 });
  const tituloPanel = useRef<HTMLHeadingElement>(null);
  const tituloLista = useRef<HTMLHeadingElement>(null);
  const [enfocar, setEnfocar] = useState<"panel" | "lista" | null>(null);

  useEffect(() => {
    const control = new AbortController();
    setCarga({ tipo: "cargando" });
    listarCasos(estado, pagina, TAMANO_APROBACIONES, control.signal).then(
      (datos) => !control.signal.aborted && setCarga({ tipo: "ok", datos }),
      (e: unknown) => !control.signal.aborted && setCarga({ tipo: "error", mensaje: mensajeDeError(e) }),
    );
    return () => control.abort();
  }, [estado, pagina, intento]);

  // El foco se mueve cuando el elemento ya está en el DOM (al abrir el panel y al terminar una acción).
  useEffect(() => {
    if (enfocar === "panel" && tituloPanel.current) {
      tituloPanel.current.focus();
      setEnfocar(null);
    } else if (enfocar === "lista" && carga.tipo !== "cargando") {
      tituloLista.current?.focus();
      setEnfocar(null);
    }
  }, [enfocar, carga, seleccion]);

  const actual = carga.tipo === "ok" ? carga.datos.items.find((c) => c.id === seleccion) ?? null : null;
  const nombreModulo = (c: CasoConocimiento) => nombreEnCatalogo(modulos.estado, c.modulo_id, `Módulo ${c.modulo_id}`);

  const recargar = useCallback(() => setIntento((n) => n + 1), []);
  const cerrarToast = useCallback(() => setToast(null), []);
  const irA = (e: EstadoConocimiento, p: number) => {
    const nuevos = new URLSearchParams();
    if (e !== "PENDIENTE_APROBACION") nuevos.set("estado", e);
    if (p > 1) nuevos.set("pagina", String(p));
    setSeleccion(null);
    setParams(nuevos);
  };

  const terminar = (mensaje: string) => {
    setAprobar((s) => ({ ...s, abierto: false }));
    setRechazar((s) => ({ ...s, abierto: false }));
    setAviso(null);
    setToast(mensaje);
    setSeleccion(null);
    setEnfocar("lista");
    setCarga({ tipo: "cargando" });
    recargar();
  };

  const alConflicto = () => {
    setAprobar((s) => ({ ...s, abierto: false }));
    setRechazar((s) => ({ ...s, abierto: false }));
    setToast(null);
    setAviso(MSJ_CONOC.yaRevisado);
    setSeleccion(null);
    setEnfocar("lista");
    setCarga({ tipo: "cargando" });
    recargar();
  };

  const filtro = FILTROS_ESTADO.find((f) => f.codigo === estado) ?? FILTROS_ESTADO[0];
  let contenido;
  if (carga.tipo === "cargando") {
    contenido = <EstadoCargando mensaje={MSJ_CONOC.cargando} />;
  } else if (carga.tipo === "error") {
    contenido = <EstadoError titulo={MSJ_CONOC.errorLista} mensaje={carga.mensaje} onReintentar={recargar} />;
  } else if (carga.datos.items.length === 0 && carga.datos.total > 0) {
    contenido = (
      <EstadoVacio
        mensaje={MSJ_CONOC.paginaFueraDeRango}
        accion={
          <button type="button" className="boton boton--primario" onClick={() => irA(estado, 1)}>
            Ir a la página 1
          </button>
        }
      />
    );
  } else if (carga.datos.items.length === 0) {
    contenido = <EstadoVacio mensaje={estado === "PENDIENTE_APROBACION" ? MSJ_CONOC.vacioPendientes : MSJ_CONOC.vacioOtros(filtro?.plural ?? "")} />;
  } else {
    const { items, total, tamano } = carga.datos;
    const porPagina = tamano > 0 ? tamano : TAMANO_APROBACIONES;
    const paginas = Math.max(1, Math.ceil(total / porPagina));
    const primero = (carga.datos.pagina - 1) * porPagina + 1;
    const ultimo = primero + items.length - 1;
    contenido = (
      <>
        <p className="nota">
          Mostrando {primero}–{ultimo} de {total} {total === 1 ? "caso" : "casos"}
        </p>
        <div className="tabla-contenedor">
          <table className="tabla">
            <caption className="visualmente-oculto">
              Casos de conocimiento {filtro?.plural}, página {carga.datos.pagina} de {paginas}
            </caption>
            <thead>
              <tr>
                <th scope="col">Consulta n.º</th>
                <th scope="col">Módulo</th>
                <th scope="col">Marca y origen</th>
                <th scope="col">Autor</th>
                <th scope="col">Fecha</th>
                <th scope="col">Estado</th>
                <th scope="col">Indexación</th>
                <th scope="col">Detalle</th>
              </tr>
            </thead>
            <tbody>
              {items.map((c) => (
                <tr key={c.id}>
                  <td>{c.consulta_numero ?? SIN_NUMERO}</td>
                  <td>{nombreModulo(c)}</td>
                  <td>
                    {etiquetaMarca(c.marca_codigo)} · {origenCaso(c.origen)}
                  </td>
                  <td>
                    {nombrePersona(c.autor)}
                    {c.es_propia ? " (vos)" : ""}
                  </td>
                  <td>{formatearFechaHora(c.creado_en)}</td>
                  <td>
                    <EstadoCasoInsignia estado={c.estado} />
                  </td>
                  <td>
                    <IndexacionCaso caso={c} />
                  </td>
                  <td>
                    <button
                      type="button"
                      className="boton"
                      aria-pressed={seleccion === c.id}
                      onClick={() => {
                        setSeleccion(c.id);
                        setEnfocar("panel");
                      }}
                    >
                      {c.estado === "PENDIENTE_APROBACION" ? "Revisar" : "Ver"}
                      <span className="visualmente-oculto"> el caso de {refConsulta(c.consulta_numero)}</span>
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {paginas > 1 ? (
          <nav className="paginacion" aria-label="Paginación">
            <button type="button" className="boton" disabled={carga.datos.pagina <= 1} onClick={() => irA(estado, carga.datos.pagina - 1)}>
              Anterior
            </button>
            <span>
              Página {carga.datos.pagina} de {paginas}
            </span>
            <button type="button" className="boton" disabled={carga.datos.pagina >= paginas} onClick={() => irA(estado, carga.datos.pagina + 1)}>
              Siguiente
            </button>
          </nav>
        ) : null}
      </>
    );
  }

  return (
    <Pagina titulo="Bandeja de aprobación">
      <div className="barra-pagina">
        <p className="nota">Solo se aprueba lo que luego el asistente puede usar. Los textos son siempre los anonimizados.</p>
      </div>
      <form
        className="filtros"
        aria-label="Filtros de la bandeja de aprobación"
        onSubmit={(e) => {
          e.preventDefault();
          const valor = String(new FormData(e.currentTarget).get("estado") ?? "");
          irA(esFiltroEstado(valor) ? valor : "PENDIENTE_APROBACION", 1);
        }}
      >
        <div className="campo">
          <label htmlFor={`${idFiltro}-estado`}>Estado</label>
          <select key={estado} id={`${idFiltro}-estado`} name="estado" defaultValue={estado}>
            {FILTROS_ESTADO.map((f) => (
              <option key={f.codigo} value={f.codigo}>
                {f.etiqueta}
              </option>
            ))}
          </select>
        </div>
        <div className="filtros__acciones">
          <button type="submit" className="boton boton--primario">
            Filtrar
          </button>
          <button type="button" className="boton" onClick={recargar}>
            Actualizar
          </button>
        </div>
      </form>
      <div role="status" aria-live="polite">
        {aviso ? (
          <p className="aviso aviso--advertencia">
            <span aria-hidden="true">⚠ </span>
            {aviso}
          </p>
        ) : null}
      </div>
      {actual ? (
        <PanelCaso
          ref={tituloPanel}
          caso={actual}
          modulo={nombreModulo(actual)}
          onAprobar={() => setAprobar((s) => ({ abierto: true, n: s.n + 1 }))}
          onRechazar={() => setRechazar((s) => ({ abierto: true, n: s.n + 1 }))}
          onCerrar={() => setSeleccion(null)}
        />
      ) : null}
      {carga.tipo === "ok" ? (
        <h2 ref={tituloLista} tabIndex={-1} className="titulo-lista">
          Casos {filtro?.plural}
        </h2>
      ) : null}
      {contenido}
      <DialogoAprobar
        key={`aprobar-${aprobar.n}`}
        abierto={aprobar.abierto}
        caso={actual}
        onCerrar={() => setAprobar((s) => ({ ...s, abierto: false }))}
        onExito={(c) => terminar(MSJ_CONOC.aprobado(c.consulta_numero, c.indexado))}
        onConflicto={alConflicto}
      />
      <DialogoRechazar
        key={`rechazar-${rechazar.n}`}
        abierto={rechazar.abierto}
        caso={actual}
        onCerrar={() => setRechazar((s) => ({ ...s, abierto: false }))}
        onExito={(c) => terminar(MSJ_CONOC.rechazado(c.consulta_numero))}
        onConflicto={alConflicto}
      />
      <Toast mensaje={toast} onCerrar={cerrarToast} />
    </Pagina>
  );
}
