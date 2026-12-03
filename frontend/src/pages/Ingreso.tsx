import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { usarMocks } from "../api/config";

/** Pantalla 0 · Ingreso. Placeholder: el login real (POST /sesion, banner EX-04) se implementa en T-10. */
export function Ingreso() {
  const navigate = useNavigate();
  const [aviso, setAviso] = useState("");

  useEffect(() => {
    document.title = "Ingreso · AIMA";
  }, []);

  const enviar = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (usarMocks()) {
      navigate("/consultas");
      return;
    }
    setAviso("El ingreso todavía no está disponible en esta versión.");
  };

  return (
    <div className="pantalla-centrada">
      <main id="contenido" className="tarjeta-ingreso">
        <h1>
          AIMA <span className="tarjeta-ingreso__sub">Mesa de Ayuda · Módulo SIA</span>
        </h1>
        <form onSubmit={enviar} noValidate>
          <div className="campo">
            <label htmlFor="usuario">Usuario institucional</label>
            <input id="usuario" name="usuario" type="text" autoComplete="username" required />
          </div>
          <div className="campo">
            <label htmlFor="password">Contraseña</label>
            <input id="password" name="password" type="password" autoComplete="current-password" required />
          </div>
          <button type="submit" className="boton boton--primario boton--ancho">
            Ingresar
          </button>
        </form>
        <p className="aviso-vivo" aria-live="polite">
          {aviso}
        </p>
        <p className="nota">Pantalla 0 de docs/08 — login real pendiente (T-10).</p>
      </main>
    </div>
  );
}
