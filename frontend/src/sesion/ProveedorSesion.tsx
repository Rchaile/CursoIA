import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { ErrorApi, mensajeDeError, suscribirErroresSesion } from "../api/client";
import { CODIGO, MENSAJE_EX04 } from "../api/mensajes";
import { cerrarSesion, iniciarSesion, obtenerSesion } from "../api/sesion";
import type { Credenciales } from "../api/tipos";
import { ContextoSesion, type EstadoSesion, type ValorSesion } from "./contexto";

/**
 * Maneja la sesión del front (HU-01):
 * - al montar, `GET /sesion/yo`: 200 → sesión; 401 → sin sesión (las rutas protegidas van a /ingreso);
 * - un 401 en cualquier pedido posterior → sesión terminada (mensaje en /ingreso);
 * - un 503 `LOGIN_NO_DISPONIBLE` durante el uso → banner EX-04;
 * - el frontend no decide permisos: dibuja `sesion.menu` y el backend controla cada endpoint.
 */
export function ProveedorSesion({ children }: { children: ReactNode }) {
  const [estado, setEstado] = useState<EstadoSesion>({ tipo: "cargando" });
  const [aviso, setAviso] = useState<string | null>(null);
  const [intento, setIntento] = useState(0);

  useEffect(() => {
    const control = new AbortController();
    setEstado({ tipo: "cargando" });
    obtenerSesion(control.signal)
      .then((sesion) => setEstado({ tipo: "ok", sesion }))
      .catch((e: unknown) => {
        if (control.signal.aborted) return;
        if (e instanceof ErrorApi && e.status === 401) {
          setEstado({ tipo: "anonimo", motivo: "sin_sesion" });
          return;
        }
        const codigo = e instanceof ErrorApi ? e.codigo : "DESCONOCIDO";
        const mensaje = codigo === CODIGO.LOGIN_NO_DISPONIBLE ? MENSAJE_EX04 : mensajeDeError(e);
        setEstado({ tipo: "error", mensaje, codigo });
      });
    return () => control.abort();
  }, [intento]);

  useEffect(
    () =>
      suscribirErroresSesion((error) => {
        if (error.status === 401) {
          setAviso(null);
          setEstado((previo) => (previo.tipo === "ok" ? { tipo: "anonimo", motivo: "vencida" } : previo));
        } else if (error.codigo === CODIGO.LOGIN_NO_DISPONIBLE) {
          setAviso(MENSAJE_EX04);
        }
      }),
    [],
  );

  const iniciar = useCallback(async (credenciales: Credenciales) => {
    const sesion = await iniciarSesion(credenciales);
    setAviso(null);
    setEstado({ tipo: "ok", sesion });
  }, []);

  const salir = useCallback(async () => {
    try {
      await cerrarSesion();
    } catch {
      // Aunque falle, se limpia el front; el backend invalida la sesión por inactividad.
    }
    setAviso(null);
    setEstado({ tipo: "anonimo", motivo: "salio" });
  }, []);

  const recargar = useCallback(() => setIntento((n) => n + 1), []);
  const descartarAviso = useCallback(() => setAviso(null), []);

  const valor = useMemo<ValorSesion>(
    () => ({ estado, aviso, descartarAviso, iniciar, salir, recargar }),
    [estado, aviso, descartarAviso, iniciar, salir, recargar],
  );

  return <ContextoSesion.Provider value={valor}>{children}</ContextoSesion.Provider>;
}
