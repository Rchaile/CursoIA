/** Pantalla 7 · Diálogo "Nuevo documento": sección, tipo y título → `POST /documentos`. */
import { useRef, useState } from "react";
import { ErrorApi, mensajeDeError } from "../api/client";
import { CODIGO_DOCUMENTO, crearDocumento } from "../api/documentos";
import type { DocumentoCreado } from "../api/tipos";
import { CampoLinea, CampoSelect } from "../consultas/Campos";
import { useCatalogo } from "../consultas/useCatalogo";
import { largo } from "../consultas/validacion";
import { traductorBase, useEnvio, type Traductor } from "./envio";
import { FormularioDialogo } from "./FormularioDialogo";
import { MSJ_DOC } from "./mensajes";

/** `LARGO_MAX_TITULO` de `documentacion/schemas.py`. */
export const MAX_TITULO = 200;
const CAMPOS = ["seccion_id", "tipo_documento_id", "titulo"] as const;

const traducir: Traductor = (e) => {
  if (e instanceof ErrorApi && e.codigo === CODIGO_DOCUMENTO.SECCION_INVALIDA) return { campo: "seccion_id", mensaje: e.message };
  if (e instanceof ErrorApi && e.codigo === CODIGO_DOCUMENTO.TIPO_DOCUMENTO_INVALIDO) return { campo: "tipo_documento_id", mensaje: e.message };
  if (e instanceof ErrorApi && e.status === 422) return traductorBase(e);
  return { campo: null, mensaje: mensajeDeError(e) };
};

interface Props {
  abierto: boolean;
  onCerrar: () => void;
  onExito: (documento: DocumentoCreado) => void;
}

export function DialogoNuevoDocumento({ abierto, onCerrar, onExito }: Props) {
  const secciones = useCatalogo("seccion");
  const tipos = useCatalogo("tipo_documento");
  const [seccion, setSeccion] = useState("");
  const [tipo, setTipo] = useState("");
  const [titulo, setTitulo] = useState("");
  const envio = useEnvio(CAMPOS);
  const primero = useRef<HTMLSelectElement>(null);

  const enviar = () => {
    const t = titulo.trim();
    void envio.enviar(
      {
        seccion_id: seccion ? undefined : MSJ_DOC.seccionFalta,
        tipo_documento_id: tipo ? undefined : MSJ_DOC.tipoFalta,
        titulo: !t ? MSJ_DOC.tituloFalta : largo(t) > MAX_TITULO ? MSJ_DOC.tituloLargo(MAX_TITULO, largo(t)) : undefined,
      },
      async () => {
        const doc = await crearDocumento({ seccion_id: Number(seccion), tipo_documento_id: Number(tipo), titulo: t });
        onExito(doc);
      },
      traducir,
    );
  };

  return (
    <FormularioDialogo
      abierto={abierto}
      titulo="Nuevo documento"
      etiquetaEnviar="Crear documento"
      envio={envio}
      onEnviar={enviar}
      onCerrar={onCerrar}
      focoInicial={primero}
    >
      <p className="nota">Después de crearlo vas a poder cargar su primera versión.</p>
      <CampoSelect
        id="doc-seccion"
        etiqueta="Sección"
        valor={seccion}
        onCambio={setSeccion}
        catalogo={secciones.estado}
        onReintentar={secciones.recargar}
        error={envio.errores.seccion_id}
        campoRef={primero}
      />
      <CampoSelect
        id="doc-tipo"
        etiqueta="Tipo de documento"
        valor={tipo}
        onCambio={setTipo}
        catalogo={tipos.estado}
        onReintentar={tipos.recargar}
        error={envio.errores.tipo_documento_id}
      />
      <CampoLinea
        id="doc-titulo"
        etiqueta="Título"
        valor={titulo}
        onCambio={setTitulo}
        max={MAX_TITULO}
        error={envio.errores.titulo}
      />
    </FormularioDialogo>
  );
}
