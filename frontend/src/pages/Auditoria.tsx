/**
 * Pantalla 9 · Auditoría (Auditor, HU-14). Registro de solo lectura, del más reciente al más antiguo, con filtros
 * por usuario, acción y fechas (en la URL) y paginación. Ningún dato personal: solo códigos y cantidades.
 */
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router";
import { listarAuditoria, listarUsuariosAuditoria } from "../api/auditoria";
import { mensajeDeError } from "../api/client";
import type { Pagina as PaginaApi, RegistroAuditoria, UsuarioAuditoria } from "../api/tipos";
import { ACCIONES, etiquetaAccion, etiquetaEntidad, lineasDetalle } from "../auditoria/etiquetas";
import { EstadoCargando, EstadoError, EstadoVacio } from "../components/Estado";
import { Pagina } from "../components/Pagina";
import { esFechaValida, formatearFechaHora } from "../consultas/formato";
import { useSesion } from "../sesion/contexto";

const TAMANO_AUDITORIA = 50;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

type Carga = { tipo: "cargando" } | { tipo: "error"; mensaje: string } | { tipo: "ok"; datos: PaginaApi<RegistroAuditoria> };

interface Filtros {
  usuario?: string;
  accion?: string;
  desde?: string;
  hasta?: string;
  pagina: number;
}

/** Lo inválido de la URL se ignora. */
function leerFiltros(params: URLSearchParams): Filtros {
  const usuario = params.get("usuario") ?? "";
  const accion = params.get("accion") ?? "";
  const desde = params.get("desde") ?? "";
  const hasta = params.get("hasta") ?? "";
  const pagina = Number(params.get("pagina"));
  return {
    usuario: UUID.test(usuario) ? usuario : undefined,
    accion: Object.keys(ACCIONES).includes(accion) ? accion : undefined,
    desde: esFechaValida(desde) ? desde : undefined,
    hasta: esFechaValida(hasta) ? hasta : undefined,
    pagina: Number.isInteger(pagina) && pagina > 1 ? pagina : 1,
  };
}

export function Auditoria() {
  const sesion = useSesion();
  if (!sesion.menu.includes("auditoria")) {
    return (
      <Pagina titulo="Auditoría">
        <p className="aviso aviso--info">
          <span aria-hidden="true">ℹ </span>La auditoría es para los auditores.
        </p>
      </Pagina>
    );
  }
  return <PantallaAuditoria />;
}

function PantallaAuditoria() {
  const [params, setParams] = useSearchParams();
  const clave = params.toString();
  const filtros = leerFiltros(params);
  const [carga, setCarga] = useState<Carga>({ tipo: "cargando" });
  const [usuarios, setUsuarios] = useState<UsuarioAuditoria[]>([]);
  const [intento, setIntento] = useState(0);
  const [errorHasta, setErrorHasta] = useState<string | null>(null);
  const hastaRef = useRef<HTMLInputElement>(null);
  const id = useId();

  useEffect(() => {
    const control = new AbortController();
    setCarga({ tipo: "cargando" });
    listarAuditoria({ ...leerFiltros(new URLSearchParams(clave)), tamano: TAMANO_AUDITORIA }, control.signal).then(
      (datos) => !control.signal.aborted && setCarga({ tipo: "ok", datos }),
      (e: unknown) => !control.signal.aborted && setCarga({ tipo: "error", mensaje: mensajeDeError(e) }),
    );
    return () => control.abort();
  }, [clave, intento]);

  useEffect(() => {
    const control = new AbortController();
    listarUsuariosAuditoria(control.signal).then(
      (u) => !control.signal.aborted && setUsuarios(u),
      () => undefined, // sin la lista, el resto de los filtros sigue sirviendo
    );
    return () => control.abort();
  }, []);

  const aplicar = (f: Filtros) => {
    const nuevos = new URLSearchParams();
    for (const k of ["usuario", "accion", "desde", "hasta"] as const) if (f[k]) nuevos.set(k, f[k]);
    if (f.pagina > 1) nuevos.set("pagina", String(f.pagina));
    setParams(nuevos);
  };

  const enviar = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    const texto = (k: string) => String(datos.get(k) ?? "") || undefined;
    const desde = texto("desde");
    const hasta = texto("hasta");
    if (desde && hasta && desde > hasta) {
      setErrorHasta("La fecha «hasta» no puede ser anterior a «desde».");
      hastaRef.current?.focus();
      return;
    }
    setErrorHasta(null);
    aplicar({ usuario: texto("usuario"), accion: texto("accion"), desde, hasta, pagina: 1 });
    setIntento((n) => n + 1);
  };

  let contenido;
  if (carga.tipo === "cargando") contenido = <EstadoCargando mensaje="Cargando la auditoría…" />;
  else if (carga.tipo === "error") {
    contenido = <EstadoError titulo="No pudimos cargar la auditoría" mensaje={carga.mensaje} onReintentar={() => setIntento((n) => n + 1)} />;
  } else if (carga.datos.items.length === 0) {
    const fuera = carga.datos.total > 0;
    contenido = (
      <EstadoVacio
        mensaje={fuera ? "Esta página ya no tiene registros." : "No hay registros con esos filtros."}
        accion={
          <button type="button" className="boton" onClick={() => (fuera ? aplicar({ ...filtros, pagina: 1 }) : setParams(new URLSearchParams()))}>
            {fuera ? "Ir a la página 1" : "Limpiar filtros"}
          </button>
        }
      />
    );
  } else {
    const { items, total, pagina, tamano } = carga.datos;
    const paginas = Math.max(1, Math.ceil(total / (tamano || TAMANO_AUDITORIA)));
    const primero = (pagina - 1) * (tamano || TAMANO_AUDITORIA) + 1;
    contenido = (
      <>
        <p className="nota" role="status">
          Mostrando {primero}–{primero + items.length - 1} de {total} {total === 1 ? "registro" : "registros"}
        </p>
        <div className="tabla-contenedor">
          <table className="tabla">
            <caption className="visualmente-oculto">
              Registros de auditoría, página {pagina} de {paginas}
            </caption>
            <thead>
              <tr>
                <th scope="col">Fecha y hora</th>
                <th scope="col">Usuario</th>
                <th scope="col">Acción</th>
                <th scope="col">Sobre qué</th>
                <th scope="col">Detalle</th>
                <th scope="col">Dirección IP</th>
              </tr>
            </thead>
            <tbody>
              {items.map((r) => (
                <tr key={r.id}>
                  <td>{formatearFechaHora(r.fecha_hora)}</td>
                  <td>{r.usuario_nombre ?? (r.usuario_id ? "Usuario sin nombre" : "Sistema")}</td>
                  <td>{etiquetaAccion(r.accion)}</td>
                  <td>
                    {etiquetaEntidad(r.entidad)}
                    {r.entidad_id ? <span className="nota auditoria__id">{r.entidad_id}</span> : null}
                  </td>
                  <td>
                    <Detalle registro={r} />
                  </td>
                  <td>{r.ip ?? "—"}</td>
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
            <button type="button" className="boton" disabled={pagina >= paginas} onClick={() => aplicar({ ...filtros, pagina: pagina + 1 })}>
              Siguiente
            </button>
          </nav>
        ) : null}
      </>
    );
  }

  return (
    <Pagina titulo="Auditoría">
      {/* `key`: los campos siguen a la URL (Atrás, Limpiar) y a la lista de usuarios cuando llega. */}
      <form key={`${clave}-${usuarios.length}`} className="filtros" onSubmit={enviar} aria-label="Filtros de la auditoría" noValidate>
        <div className="campo">
          <label htmlFor={`${id}-usuario`}>Usuario</label>
          <select id={`${id}-usuario`} name="usuario" defaultValue={filtros.usuario ?? ""}>
            <option value="">Todos</option>
            {usuarios.map((u) => (
              <option key={u.id} value={u.id}>
                {u.nombre}
              </option>
            ))}
          </select>
        </div>
        <div className="campo">
          <label htmlFor={`${id}-accion`}>Acción</label>
          <select id={`${id}-accion`} name="accion" defaultValue={filtros.accion ?? ""}>
            <option value="">Todas</option>
            {Object.entries(ACCIONES).map(([codigo, etiqueta]) => (
              <option key={codigo} value={codigo}>
                {etiqueta}
              </option>
            ))}
          </select>
        </div>
        <div className="campo">
          <label htmlFor={`${id}-desde`}>Desde</label>
          <input id={`${id}-desde`} name="desde" type="date" defaultValue={filtros.desde ?? ""} />
        </div>
        <div className="campo">
          <label htmlFor={`${id}-hasta`}>Hasta</label>
          <input
            ref={hastaRef}
            id={`${id}-hasta`}
            name="hasta"
            type="date"
            defaultValue={filtros.hasta ?? ""}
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
            Filtrar
          </button>
          <button type="button" className="boton" onClick={() => setParams(new URLSearchParams())}>
            Limpiar filtros
          </button>
        </div>
      </form>
      {contenido}
    </Pagina>
  );
}

function Detalle({ registro: r }: { registro: RegistroAuditoria }) {
  const antes = lineasDetalle(r.valor_anterior).map(([k, v]): [string, string] => [`Antes · ${k}`, v]);
  const lineas = [...antes, ...lineasDetalle(r.valor_nuevo)];
  if (lineas.length === 0) return <>—</>;
  return (
    <ul className="auditoria__detalle">
      {lineas.map(([k, v]) => (
        <li key={k}>
          <strong>{k}:</strong> {v}
        </li>
      ))}
    </ul>
  );
}
