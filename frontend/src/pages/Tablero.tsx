/**
 * Pantalla 8 · Tablero (Supervisor, HU-11, RF-19/20). Indicadores del período (por defecto, los últimos
 * 30 días), las consultas por estado y las que no encontraron buena documentación. El período va en la URL.
 */
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { mensajeDeError } from "../api/client";
import { obtenerFaltantes, obtenerIndicadores, type Periodo } from "../api/reportes";
import type { Faltantes, Indicadores } from "../api/tipos";
import { EstadoCargando, EstadoError, EstadoVacio } from "../components/Estado";
import { Pagina } from "../components/Pagina";
import { EstadoInsignia } from "../consultas/EstadoInsignia";
import { ESTADOS } from "../consultas/estados";
import { esFechaValida, formatearFecha, formatearFechaHora, hoyArgentina } from "../consultas/formato";
import { useSesion } from "../sesion/contexto";

const DIAS_POR_DEFECTO = 30;

const MOTIVOS: Record<string, string> = {
  SIN_DOCUMENTACION: "No encontró documentación",
  BAJA_CONFIANZA: "Confianza baja",
};

type Carga = { tipo: "cargando" } | { tipo: "error"; mensaje: string } | { tipo: "ok"; datos: Indicadores; faltantes: Faltantes };

function restarDias(fecha: string, dias: number): string {
  const d = new Date(`${fecha}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - dias);
  return d.toISOString().slice(0, 10);
}

function leerPeriodo(params: URLSearchParams): Required<Periodo> {
  const hoy = hoyArgentina();
  const desde = params.get("desde") ?? "";
  const hasta = params.get("hasta") ?? "";
  return {
    desde: esFechaValida(desde) ? desde : restarDias(hoy, DIAS_POR_DEFECTO - 1),
    hasta: esFechaValida(hasta) ? hasta : hoy,
  };
}

const numero = (n: number) => n.toLocaleString("es-AR", { maximumFractionDigits: 1 });

/** 12,4 min · 3,5 h · 2,1 días. */
function formatearDuracion(minutos: number): string {
  if (minutos < 60) return `${numero(minutos)} min`;
  if (minutos < 48 * 60) return `${numero(minutos / 60)} h`;
  return `${numero(minutos / (24 * 60))} días`;
}

function Tarjeta({ titulo, valor, children }: { titulo: string; valor: string; children: ReactNode }) {
  return (
    <div className="indicador">
      <dt>{titulo}</dt>
      <dd>
        <span className="indicador__valor">{valor}</span>
        <span className="nota">{children}</span>
      </dd>
    </div>
  );
}

export function Tablero() {
  const sesion = useSesion();
  if (!sesion.menu.includes("tablero")) {
    return (
      <Pagina titulo="Tablero">
        <p className="aviso aviso--info">
          <span aria-hidden="true">ℹ </span>El tablero es para los supervisores.
        </p>
      </Pagina>
    );
  }
  return <PantallaTablero />;
}

function PantallaTablero() {
  const [params, setParams] = useSearchParams();
  const { desde, hasta } = leerPeriodo(params);
  const [carga, setCarga] = useState<Carga>({ tipo: "cargando" });
  const [intento, setIntento] = useState(0);
  const [errorHasta, setErrorHasta] = useState<string | null>(null);
  const hastaRef = useRef<HTMLInputElement>(null);
  const id = useId();

  useEffect(() => {
    const control = new AbortController();
    setCarga({ tipo: "cargando" });
    Promise.all([obtenerIndicadores({ desde, hasta }, control.signal), obtenerFaltantes({ desde, hasta }, control.signal)]).then(
      ([datos, faltantes]) => !control.signal.aborted && setCarga({ tipo: "ok", datos, faltantes }),
      (e: unknown) => !control.signal.aborted && setCarga({ tipo: "error", mensaje: mensajeDeError(e) }),
    );
    return () => control.abort();
  }, [desde, hasta, intento]);

  const enviar = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    const d = String(datos.get("desde") ?? "");
    const h = String(datos.get("hasta") ?? "");
    if (d && h && d > h) {
      setErrorHasta("La fecha «hasta» no puede ser anterior a «desde».");
      hastaRef.current?.focus();
      return;
    }
    setErrorHasta(null);
    const nuevos = new URLSearchParams();
    if (d) nuevos.set("desde", d);
    if (h) nuevos.set("hasta", h);
    setParams(nuevos);
    setIntento((n) => n + 1); // mismo período: igual trae los datos de ahora
  };

  let contenido;
  if (carga.tipo === "cargando") contenido = <EstadoCargando mensaje="Calculando los indicadores…" />;
  else if (carga.tipo === "error") {
    contenido = <EstadoError titulo="No pudimos cargar el tablero" mensaje={carga.mensaje} onReintentar={() => setIntento((n) => n + 1)} />;
  } else if (carga.datos.total === 0 && carga.faltantes.total === 0) {
    contenido = <EstadoVacio mensaje="No hay consultas registradas en este período. Probá con otras fechas." />;
  } else {
    contenido = <Resultados datos={carga.datos} faltantes={carga.faltantes} />;
  }

  return (
    <Pagina titulo="Tablero">
      {/* `key`: al volver atrás, los campos muestran el período de la URL. */}
      <form key={`${desde}-${hasta}`} className="filtros" onSubmit={enviar} aria-label="Período del tablero" noValidate>
        <div className="campo">
          <label htmlFor={`${id}-desde`}>Registradas desde</label>
          <input id={`${id}-desde`} name="desde" type="date" defaultValue={desde} />
        </div>
        <div className="campo">
          <label htmlFor={`${id}-hasta`}>Registradas hasta</label>
          <input
            ref={hastaRef}
            id={`${id}-hasta`}
            name="hasta"
            type="date"
            defaultValue={hasta}
            aria-invalid={errorHasta ? true : undefined}
            aria-describedby={errorHasta ? `${id}-error` : undefined}
          />
          {errorHasta ? (
            <span id={`${id}-error`} className="campo__error">
              {errorHasta}
            </span>
          ) : null}
        </div>
        <div className="filtros__acciones">
          <button type="submit" className="boton boton--primario">
            Ver período
          </button>
          <button type="button" className="boton" onClick={() => setParams(new URLSearchParams())}>
            Últimos {DIAS_POR_DEFECTO} días
          </button>
        </div>
      </form>
      <p className="nota" role="status">
        Del {formatearFecha(desde)} al {formatearFecha(hasta)}
      </p>
      {contenido}
    </Pagina>
  );
}

function Resultados({ datos, faltantes }: { datos: Indicadores; faltantes: Faltantes }) {
  const porcentaje = (p: number | null) => (p === null ? "—" : `${numero(p)} %`);
  const abiertas = datos.total - (datos.por_estado.RESPONDIDA ?? 0) - (datos.por_estado.CERRADA ?? 0);
  return (
    <>
      <dl className="indicadores">
        <Tarjeta titulo="Consultas registradas" valor={numero(datos.total)}>
          {numero(abiertas)} sin responder todavía
        </Tarjeta>
        <Tarjeta titulo="Tiempo medio de respuesta" valor={datos.minutos_medios_respuesta === null ? "—" : formatearDuracion(datos.minutos_medios_respuesta)}>
          {datos.respondidas > 0 ? `Desde el registro, sobre ${numero(datos.respondidas)} respondidas` : "Todavía no hay respondidas"}
        </Tarjeta>
        <Tarjeta titulo="Sugerencias usadas sin cambios" valor={porcentaje(datos.aceptadas.porcentaje)}>
          {numero(datos.aceptadas.cantidad)} de {numero(datos.respondidas)} respondidas; {numero(datos.por_origen.CORREGIDA ?? 0)} se usaron corregidas
        </Tarjeta>
        <Tarjeta titulo="Derivadas a Nivel 2" valor={porcentaje(datos.derivadas.porcentaje)}>
          {numero(datos.derivadas.cantidad)} de {numero(datos.total)} consultas
        </Tarjeta>
        <Tarjeta titulo="No se resolvieron a la primera" valor={porcentaje(datos.reabiertas.porcentaje)}>
          {numero(datos.reabiertas.cantidad)} de {numero(datos.total)} consultas necesitaron otra respuesta
        </Tarjeta>
      </dl>

      <section className="seccion-tablero" aria-labelledby="por-estado">
        <h2 id="por-estado">Consultas por estado</h2>
        <div className="tabla-contenedor">
          <table className="tabla">
            <caption className="visualmente-oculto">Cantidad de consultas del período en cada estado</caption>
            <thead>
              <tr>
                <th scope="col">Estado</th>
                <th scope="col">Consultas</th>
              </tr>
            </thead>
            <tbody>
              {ESTADOS.map((e) => (
                <tr key={e.codigo}>
                  <td>
                    <EstadoInsignia estado={e.codigo} />
                  </td>
                  <td>{numero(datos.por_estado[e.codigo] ?? 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="seccion-tablero" aria-labelledby="faltantes">
        <h2 id="faltantes">Documentación que falta o no alcanza</h2>
        <p className="nota">
          Consultas en las que el asistente no encontró documentación o respondió con confianza baja. Sirven para saber qué documento conviene cargar.
        </p>
        {faltantes.items.length === 0 ? (
          <EstadoVacio mensaje="Ninguna en este período." />
        ) : (
          <>
            <p className="nota">
              Mostrando {faltantes.items.length} de {faltantes.total}, de la más reciente a la más antigua
            </p>
            <div className="tabla-contenedor">
              <table className="tabla">
                <caption className="visualmente-oculto">Consultas sin documentación o con confianza baja</caption>
                <thead>
                  <tr>
                    <th scope="col">Nº</th>
                    <th scope="col">Asunto</th>
                    <th scope="col">Qué pasó</th>
                    <th scope="col">Estado</th>
                    <th scope="col">Sugerencia pedida</th>
                  </tr>
                </thead>
                <tbody>
                  {faltantes.items.map((f) => (
                    <tr key={f.consulta_id + f.fecha}>
                      <td>
                        <Link to={`/consultas/${f.consulta_id}`}>
                          <span className="visualmente-oculto">Consulta </span>#{f.numero}
                        </Link>
                      </td>
                      <td>{f.asunto ?? "—"}</td>
                      <td>{MOTIVOS[f.motivo] ?? "—"}</td>
                      <td>
                        <EstadoInsignia estado={f.estado} />
                      </td>
                      <td>{formatearFechaHora(f.fecha)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </>
  );
}
