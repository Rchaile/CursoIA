import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Navigate, useSearchParams } from "react-router";
import { ErrorApi, mensajeDeError } from "../api/client";
import {
  CODIGO,
  MENSAJE_CREDENCIALES_INVALIDAS,
  MENSAJE_EX04,
  MENSAJE_INACTIVO,
  MENSAJE_NO_HABILITADO,
  MENSAJE_SESION_TERMINADA,
} from "../api/mensajes";
import logo from "../assets/aima-logo.png";
import { marcarNavegacionInterna } from "../components/foco";
import { useContextoSesion } from "../sesion/contexto";
import { rutaInternaSegura } from "../sesion/redireccion";

const MAX_USUARIO = 100;
const MAX_PASSWORD = 256;

interface ErroresCampos {
  usuario?: string;
  password?: string;
}

interface ErrorServidor {
  mensaje: string;
  /** EX-04: se muestra como banner (docs/08, pantalla 0). */
  ex04: boolean;
  /** Credenciales inválidas: el error se asocia a los campos. */
  credenciales: boolean;
}

function errorDeLogin(e: unknown): ErrorServidor {
  const codigo = e instanceof ErrorApi ? e.codigo : "";
  switch (codigo) {
    case CODIGO.CREDENCIALES_INVALIDAS:
      return {
        mensaje: MENSAJE_CREDENCIALES_INVALIDAS,
        ex04: false,
        credenciales: true,
      };
    case CODIGO.NO_HABILITADO:
      return {
        mensaje: MENSAJE_NO_HABILITADO,
        ex04: false,
        credenciales: false,
      };
    case CODIGO.USUARIO_INACTIVO:
      return { mensaje: MENSAJE_INACTIVO, ex04: false, credenciales: false };
    case CODIGO.LOGIN_NO_DISPONIBLE:
      return { mensaje: MENSAJE_EX04, ex04: true, credenciales: false };
    default:
      return { mensaje: mensajeDeError(e), ex04: false, credenciales: false };
  }
}

/**
 * Pantalla 0 · Ingreso (docs/08, HU-01). Usuario y contraseña institucionales → `POST /sesion`.
 * La contraseña solo vive en el estado del formulario y en el cuerpo del POST: nunca en la URL,
 * logs, consola ni storage; se borra del campo ante un error.
 */
export function Ingreso() {
  const { estado, iniciar } = useContextoSesion();
  const [params] = useSearchParams();
  const destino = rutaInternaSegura(params.get("volver"));

  const [usuario, setUsuario] = useState("");
  const [password, setPassword] = useState("");
  const [mostrarPassword, setMostrarPassword] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [errores, setErrores] = useState<ErroresCampos>({});
  const [errorServidor, setErrorServidor] = useState<ErrorServidor | null>(
    null,
  );
  const [focoEn, setFocoEn] = useState<"usuario" | "password" | null>(
    "usuario",
  );

  const refUsuario = useRef<HTMLInputElement>(null);
  const refPassword = useRef<HTMLInputElement>(null);
  const id = useId();
  const idUsuario = `${id}-usuario`;
  const idPassword = `${id}-password`;
  const idErrorUsuario = `${id}-usuario-error`;
  const idErrorPassword = `${id}-password-error`;
  const idErrorServidor = `${id}-error`;

  useEffect(() => {
    document.title = "Ingreso · AIMA";
  }, []);

  // Foco inicial en "Usuario" y, tras un error, en el campo a corregir.
  useEffect(() => {
    if (focoEn === "usuario") refUsuario.current?.focus();
    if (focoEn === "password") refPassword.current?.focus();
    if (focoEn) setFocoEn(null);
  }, [focoEn]);

  if (estado.tipo === "ok") {
    return <Navigate to={destino} replace />;
  }

  const enviar = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (enviando) return;
    // Validación previa (Nielsen 5): campos obligatorios.
    const nuevos: ErroresCampos = {};
    const usuarioLimpio = usuario.trim();
    if (!usuarioLimpio) nuevos.usuario = "Ingresá tu usuario institucional.";
    if (!password) nuevos.password = "Ingresá tu contraseña.";
    setErrores(nuevos);
    setErrorServidor(null);
    if (nuevos.usuario || nuevos.password) {
      setFocoEn(nuevos.usuario ? "usuario" : "password");
      return;
    }

    setEnviando(true);
    try {
      marcarNavegacionInterna();
      await iniciar({ usuario: usuarioLimpio, password });
      // Éxito: el contexto pasa a "ok" y este componente redirige a `destino`.
    } catch (error) {
      const err = errorDeLogin(error);
      setErrorServidor(err);
      setPassword("");
      setMostrarPassword(false);
      setFocoEn(err.credenciales ? "password" : "usuario");
      setEnviando(false);
    }
  };

  const describeUsuario = [
    errores.usuario ? idErrorUsuario : null,
    errorServidor?.credenciales ? idErrorServidor : null,
  ]
    .filter(Boolean)
    .join(" ");
  const describePassword = [
    errores.password ? idErrorPassword : null,
    errorServidor?.credenciales ? idErrorServidor : null,
  ]
    .filter(Boolean)
    .join(" ");

  const sesionTerminada =
    estado.tipo === "anonimo" && estado.motivo === "vencida";
  const ex04Inicial =
    estado.tipo === "error" && estado.codigo === CODIGO.LOGIN_NO_DISPONIBLE;
  const mostrarBannerEx04 = errorServidor ? errorServidor.ex04 : ex04Inicial;

  return (
    <div className="pantalla-centrada">
      <div className="ingreso">
        <img
          className="ingreso__logo"
          src={logo}
          alt="AIMA – Asistente Inteligente para Mesa de Ayuda"
          width={600}
          height={257}
        />
        <main id="contenido" className="tarjeta-ingreso">
          {/* El logo ya dice "AIMA": el título no lo repite, pero se mantiene un h1 para lectores de pantalla. */}
          <h1>Ingresar</h1>

          {/* Regiones vivas siempre presentes: lo que aparece adentro se anuncia. */}
          <div aria-live="polite" aria-atomic="true">
            {sesionTerminada && !errorServidor ? (
              <p className="aviso">
                <span aria-hidden="true">ℹ </span>
                {MENSAJE_SESION_TERMINADA}
              </p>
            ) : null}
          </div>
          <div aria-live="assertive" aria-atomic="true">
            {mostrarBannerEx04 ? (
              <p className="aviso aviso--error banner">
                <span aria-hidden="true">⚠ </span>
                {MENSAJE_EX04}
              </p>
            ) : null}
            {errorServidor && !errorServidor.ex04 ? (
              <p id={idErrorServidor} className="aviso aviso--error">
                <span aria-hidden="true">⚠ </span>
                {errorServidor.mensaje}
              </p>
            ) : null}
          </div>

          <form
            method="post"
            onSubmit={(e) => void enviar(e)}
            noValidate
            aria-busy={enviando}
          >
            <div className="campo">
              <label htmlFor={idUsuario}>Usuario institucional</label>
              <input
                ref={refUsuario}
                id={idUsuario}
                name="usuario"
                type="text"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                required
                maxLength={MAX_USUARIO}
                value={usuario}
                onChange={(e) => setUsuario(e.target.value)}
                aria-invalid={
                  Boolean(errores.usuario) ||
                  Boolean(errorServidor?.credenciales)
                }
                aria-describedby={describeUsuario || undefined}
              />
              {errores.usuario ? (
                <span id={idErrorUsuario} className="campo__error">
                  <span aria-hidden="true">⚠ </span>
                  {errores.usuario}
                </span>
              ) : null}
            </div>
            <div className="campo">
              <label htmlFor={idPassword}>Contraseña</label>
              <input
                ref={refPassword}
                id={idPassword}
                name="password"
                type={mostrarPassword ? "text" : "password"}
                autoComplete="current-password"
                autoCapitalize="none"
                autoCorrect="off"
                spellCheck={false}
                required
                maxLength={MAX_PASSWORD}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                aria-invalid={
                  Boolean(errores.password) ||
                  Boolean(errorServidor?.credenciales)
                }
                aria-describedby={describePassword || undefined}
              />
              {errores.password ? (
                <span id={idErrorPassword} className="campo__error">
                  <span aria-hidden="true">⚠ </span>
                  {errores.password}
                </span>
              ) : null}
            </div>
            <div className="campo campo--casilla">
              <input
                id={`${id}-mostrar`}
                type="checkbox"
                checked={mostrarPassword}
                onChange={(e) => setMostrarPassword(e.target.checked)}
                aria-controls={idPassword}
              />
              <label htmlFor={`${id}-mostrar`}>Mostrar contraseña</label>
            </div>
            <button
              type="submit"
              className="boton boton--primario boton--ancho"
              disabled={enviando}
            >
              {enviando ? (
                <>
                  <span className="spinner spinner--chico" aria-hidden="true" />
                  Ingresando…
                </>
              ) : (
                "Ingresar"
              )}
            </button>
          </form>
        </main>
      </div>
    </div>
  );
}
