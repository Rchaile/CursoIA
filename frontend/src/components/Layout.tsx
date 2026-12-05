import { useCallback, useState } from "react";
import { Navigate, NavLink, Outlet, useLocation } from "react-router";
import logo from "../assets/aima-logo.png";
import { useContextoSesion } from "../sesion/contexto";
import { ENTRADAS_MENU } from "../sesion/menu";
import { RUTA_INGRESO, rutaIngresoConVuelta } from "../sesion/redireccion";
import { EstadoCargando, EstadoError } from "./Estado";
import { marcarNavegacionInterna } from "./foco";

/**
 * Estructura común de las pantallas autenticadas (ruta protegida): cabecera, menú lateral según
 * `sesion.menu` y <main>. Sin sesión redirige a /ingreso con la ruta pedida en `?volver=`.
 * Ocultar entradas del menú no reemplaza el control de permisos del backend.
 */
export function Layout() {
  const { estado, aviso, descartarAviso, salir, recargar } = useContextoSesion();
  const location = useLocation();
  const [saliendo, setSaliendo] = useState(false);

  const alSalir = useCallback(async () => {
    setSaliendo(true);
    marcarNavegacionInterna();
    await salir();
    setSaliendo(false);
  }, [salir]);

  if (estado.tipo === "anonimo") {
    const destino =
      estado.motivo === "salio"
        ? RUTA_INGRESO
        : rutaIngresoConVuelta(`${location.pathname}${location.search}${location.hash}`);
    return <Navigate to={destino} replace />;
  }

  if (estado.tipo !== "ok") {
    return (
      <div className="pantalla-centrada">
        <main id="contenido">
          {estado.tipo === "cargando" ? (
            <EstadoCargando mensaje="Cargando tu sesión…" />
          ) : (
            <EstadoError titulo="No pudimos cargar tu sesión" mensaje={estado.mensaje} onReintentar={recargar} />
          )}
        </main>
      </div>
    );
  }

  const { sesion } = estado;
  const entradas = ENTRADAS_MENU.filter((e) => sesion.menu.includes(e.clave));

  return (
    <>
      <a className="skip-link" href="#contenido">
        Saltar al contenido principal
      </a>
      <header className="cabecera">
        <div className="cabecera__marca">
          <img
            className="cabecera__logo"
            src={logo}
            alt="AIMA – Asistente Inteligente para Mesa de Ayuda"
            width={600}
            height={257}
          />
        </div>
        <div className="cabecera__usuario">
          <span>
            <span className="visualmente-oculto">Usuario: </span>
            {sesion.usuario.nombre}
            <span className="cabecera__perfil">
              <span className="visualmente-oculto">, perfil </span>
              {sesion.perfil.nombre}
            </span>
          </span>
          <button
            type="button"
            className="boton boton--claro"
            onClick={() => void alSalir()}
            disabled={saliendo}
            aria-busy={saliendo}
          >
            {saliendo ? "Saliendo…" : "Salir"}
          </button>
        </div>
      </header>
      <div className="cuerpo">
        <nav className="menu-lateral" aria-label="Menú principal">
          {entradas.length === 0 ? (
            <p className="menu-lateral__vacio">Tu perfil no tiene pantallas asignadas en esta versión.</p>
          ) : (
            <ul>
              {entradas.map((e) => {
                const pendientes = sesion.pendientes[e.clave];
                return (
                  <li key={e.clave}>
                    <NavLink to={e.ruta} end className="menu-lateral__enlace">
                      <span>{e.etiqueta}</span>
                      {pendientes ? (
                        <span className="contador">
                          {pendientes}
                          <span className="visualmente-oculto"> pendientes</span>
                        </span>
                      ) : null}
                    </NavLink>
                  </li>
                );
              })}
            </ul>
          )}
        </nav>
        <main id="contenido" className="contenido" tabIndex={-1}>
          {/* Región viva siempre presente: el banner EX-04 se anuncia al aparecer. */}
          <div aria-live="assertive" aria-atomic="true">
            {aviso ? (
              <div className="aviso aviso--error banner">
                <span aria-hidden="true">⚠ </span>
                <span>{aviso}</span>
                <button type="button" className="boton" onClick={descartarAviso}>
                  Cerrar aviso
                </button>
              </div>
            ) : null}
          </div>
          <Outlet />
        </main>
      </div>
    </>
  );
}
