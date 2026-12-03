import { useCallback, useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router";
import { ErrorApi, mensajeDeError, pedir } from "../api/client";
import { usarMocks } from "../api/config";
import { obtenerSesion } from "../api/sesion";
import type { SesionYo } from "../api/tipos";
import { ContextoSesion } from "../sesion/contexto";
import { ENTRADAS_MENU } from "../sesion/menu";
import { EstadoCargando, EstadoError } from "./Estado";

type EstadoSesion =
  | { tipo: "cargando" }
  | { tipo: "error"; mensaje: string }
  | { tipo: "ok"; sesion: SesionYo };

/** Estructura común de las pantallas autenticadas: cabecera, menú lateral según perfil y <main>. */
export function Layout() {
  const navigate = useNavigate();
  const [estado, setEstado] = useState<EstadoSesion>({ tipo: "cargando" });
  const [intento, setIntento] = useState(0);

  useEffect(() => {
    const control = new AbortController();
    setEstado({ tipo: "cargando" });
    obtenerSesion(control.signal)
      .then((sesion) => setEstado({ tipo: "ok", sesion }))
      .catch((e: unknown) => {
        if (control.signal.aborted) return;
        if (e instanceof ErrorApi && e.status === 401) {
          navigate("/ingreso", { replace: true });
          return;
        }
        setEstado({ tipo: "error", mensaje: mensajeDeError(e) });
      });
    return () => control.abort();
  }, [intento, navigate]);

  const reintentar = useCallback(() => setIntento((n) => n + 1), []);

  const salir = useCallback(async () => {
    try {
      if (!usarMocks()) {
        await pedir<void>("/sesion", { method: "DELETE" });
      }
    } catch {
      // Aunque falle, se lleva al usuario al ingreso; el backend invalida la sesión al expirar.
    }
    navigate("/ingreso", { replace: true });
  }, [navigate]);

  if (estado.tipo !== "ok") {
    return (
      <div className="pantalla-centrada">
        <main id="contenido">
          {estado.tipo === "cargando" ? (
            <EstadoCargando mensaje="Cargando tu sesión…" />
          ) : (
            <EstadoError titulo="No pudimos cargar tu sesión" mensaje={estado.mensaje} onReintentar={reintentar} />
          )}
        </main>
      </div>
    );
  }

  const { sesion } = estado;
  const entradas = ENTRADAS_MENU.filter((e) => sesion.menu.includes(e.clave));

  return (
    <ContextoSesion.Provider value={sesion}>
      <a className="skip-link" href="#contenido">
        Saltar al contenido principal
      </a>
      <header className="cabecera">
        <div className="cabecera__marca">
          <span className="cabecera__app">AIMA</span>
          <span className="cabecera__modulo">Módulo SIA</span>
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
          <button type="button" className="boton boton--claro" onClick={() => void salir()}>
            Salir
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
                const pendientes = sesion.pendientes?.[e.clave];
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
          <Outlet />
        </main>
      </div>
    </ContextoSesion.Provider>
  );
}
