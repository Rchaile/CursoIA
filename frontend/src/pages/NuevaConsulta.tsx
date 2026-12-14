import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { ErrorApi, mensajeDeError } from "../api/client";
import { registrarConsulta } from "../api/consultas";
import type { ItemCatalogo } from "../api/tipos";
import { EstadoCargando, EstadoError } from "../components/Estado";
import { Pagina } from "../components/Pagina";
import { hoyArgentina } from "../consultas/formato";
import { CamposConsulta } from "../consultas/CamposConsulta";
import { campoDeError, CODIGOS_DE_CAMPO, ORDEN_CAMPOS as ORDEN, validarConsulta, type Campo, type Errores, type Valores } from "../consultas/validacion";
import { useCatalogo } from "../consultas/useCatalogo";
import { useSesion } from "../sesion/contexto";
import type { EstadoNavegacionDetalle } from "./DetalleConsulta";

/** Pantalla 2 · Nueva consulta (Operador, Supervisor). Un solo paso, con "Registrar y pedir sugerencia". */
export function NuevaConsulta() {
  const sesion = useSesion();
  const migas = (
    <>
      <Link to="/consultas">Consultas</Link> › Nueva consulta
    </>
  );
  if (!sesion.menu.includes("nueva_consulta")) {
    return (
      <Pagina titulo="Nueva consulta" migas={migas}>
        <p className="aviso">
          <span aria-hidden="true">ℹ </span>Solo los operadores y los supervisores pueden registrar consultas.
        </p>
        <p>
          <Link to="/consultas">Volver a la bandeja</Link>
        </p>
      </Pagina>
    );
  }
  return (
    <Pagina titulo="Nueva consulta" migas={migas}>
      <Formulario />
    </Pagina>
  );
}

function Formulario() {
  const canales = useCatalogo("canal");
  const areas = useCatalogo("area");
  const modulos = useCatalogo("modulo");
  const estados = [canales, areas, modulos];

  if (estados.some((c) => c.estado.tipo === "error")) {
    const primero = estados.find((c) => c.estado.tipo === "error")?.estado;
    return (
      <EstadoError
        titulo="No pudimos cargar las listas del formulario"
        mensaje={primero?.tipo === "error" ? primero.mensaje : ""}
        onReintentar={() => estados.forEach((c) => c.estado.tipo === "error" && c.recargar())}
      />
    );
  }
  if (canales.estado.tipo !== "ok" || areas.estado.tipo !== "ok" || modulos.estado.tipo !== "ok") {
    return <EstadoCargando mensaje="Cargando las listas del formulario…" />;
  }
  return <FormularioConsulta canales={canales.estado.items} areas={areas.estado.items} modulos={modulos.estado.items} />;
}

interface PropsFormulario {
  canales: ItemCatalogo[];
  areas: ItemCatalogo[];
  modulos: ItemCatalogo[];
}

function FormularioConsulta({ canales, areas, modulos }: PropsFormulario) {
  const navigate = useNavigate();
  const id = useId();
  const hoy = hoyArgentina();
  const [valores, setValores] = useState<Valores>({
    asunto: "",
    canal_id: "",
    solicitante: "",
    area_id: "",
    // Con un solo módulo activo, se preselecciona (reconocer antes que recordar).
    modulo_id: modulos.length === 1 && modulos[0] ? String(modulos[0].id) : "",
    fecha_problema: "",
    texto: "",
  });
  const [errores, setErrores] = useState<Errores>({});
  const [errorGeneral, setErrorGeneral] = useState<string | null>(null);
  const [enviando, setEnviando] = useState<null | "registrar" | "sugerir">(null);
  const [focoEn, setFocoEn] = useState<Campo | null>(null);
  const accion = useRef<"registrar" | "sugerir">("sugerir");
  const enCurso = useRef(false);
  const refs = useRef<Partial<Record<Campo, HTMLElement | null>>>({});

  useEffect(() => {
    if (focoEn) {
      refs.current[focoEn]?.focus();
      setFocoEn(null);
    }
  }, [focoEn]);

  const cambiar = (campo: Campo, valor: string) => {
    setValores((v) => ({ ...v, [campo]: valor }));
    if (errores[campo]) setErrores((er) => ({ ...er, [campo]: undefined }));
  };

  const enviar = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (enCurso.current) return; // sin doble envío
    const nuevos = validarConsulta(valores, hoy);
    setErrores(nuevos);
    setErrorGeneral(null);
    const primero = ORDEN.find((c) => nuevos[c]);
    if (primero) {
      setFocoEn(primero);
      return;
    }
    enCurso.current = true;
    const pedirSugerencia = accion.current === "sugerir";
    setEnviando(accion.current);
    try {
      const consulta = await registrarConsulta({
        asunto: valores.asunto.trim(),
        fecha_problema: valores.fecha_problema,
        canal_id: Number(valores.canal_id),
        area_id: Number(valores.area_id),
        modulo_id: Number(valores.modulo_id),
        solicitante: valores.solicitante.trim(),
        texto: valores.texto.trim(),
      });
      const estado: EstadoNavegacionDetalle = { registrada: consulta.numero, pedirSugerencia };
      navigate(`/consultas/${consulta.id}`, { state: estado });
    } catch (err) {
      enCurso.current = false;
      setEnviando(null);
      const campo = err instanceof ErrorApi ? campoDeError(err.campo) : null;
      if (err instanceof ErrorApi && campo) {
        const mensaje = CODIGOS_DE_CAMPO.includes(err.codigo) ? err.message : "Revisá este dato.";
        setErrores({ [campo]: mensaje });
        setFocoEn(campo);
      } else {
        setErrorGeneral(mensajeDeError(err));
      }
    }
  };

  const ref = (campo: Campo) => (el: HTMLElement | null) => {
    refs.current[campo] = el;
  };

  return (
    <form className="formulario" onSubmit={(e) => void enviar(e)} noValidate aria-busy={enviando !== null}>
      <p className="nota">Todos los campos son obligatorios.</p>
      <div aria-live="assertive" aria-atomic="true">
        {errorGeneral ? (
          <div className="aviso aviso--error banner">
            <span aria-hidden="true">⚠ </span>
            <span>{errorGeneral}</span>
          </div>
        ) : null}
      </div>

      <CamposConsulta
        idBase={id}
        valores={valores}
        errores={errores}
        onCambio={cambiar}
        canales={canales}
        areas={areas}
        modulos={modulos}
        hoy={hoy}
        refCampo={ref}
      />

      <div className="acciones">
        <button
          type="submit"
          className="boton boton--primario"
          disabled={enviando !== null}
          onClick={() => {
            accion.current = "sugerir";
          }}
        >
          {enviando === "sugerir" ? "Registrando…" : "Registrar y pedir sugerencia"}
        </button>
        <button
          type="submit"
          className="boton"
          disabled={enviando !== null}
          onClick={() => {
            accion.current = "registrar";
          }}
        >
          {enviando === "registrar" ? "Registrando…" : "Registrar"}
        </button>
        <Link to="/consultas" className="boton">
          Cancelar
        </Link>
      </div>
    </form>
  );
}
