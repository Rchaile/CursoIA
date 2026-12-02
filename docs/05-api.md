# 05 · API

REST sobre HTTPS, JSON, prefijo `/api/v1`. Sesión en cookie `aima_session` (HttpOnly, Secure, SameSite=Strict, firmada). Todos los IDs en URL son UUID. Errores con formato único:

```json
{ "error": { "codigo": "FECHA_PROBLEMA_FUTURA", "mensaje": "La fecha del problema no puede ser posterior a hoy.", "campo": "fecha_problema" } }
```

## Endpoints
| Método y ruta | Perfil | Descripción | MVP |
|---|---|---|---|
| `POST /sesion` | Público | `{usuario, password}` → delega en API login → cookie | ✅ |
| `GET /sesion/yo` | Todos | Usuario, perfil, menú permitido | ✅ |
| `DELETE /sesion` | Todos | Logout | ✅ |
| `GET /catalogos/{tipo}` | Todos | Catálogos activos (canal, área, marca, área Nivel 2…) | ✅ |
| `POST /consultas` | Operador | Registrar consulta | ✅ |
| `GET /consultas?estado=&canal=&desde=&hasta=&page=` | Operador (propias), Supervisor | Bandeja | ✅ |
| `GET /consultas/{id}` | Operador dueño, Supervisor | Detalle con sugerencias, derivaciones y respuesta | ✅ |
| `POST /consultas/{id}/sugerencias` | Operador dueño | Generar sugerencia (RAG). Rate limit 10/min | ✅ |
| `PATCH /consultas/{id}/sugerencias/{sid}` | Operador dueño | `{accion: ACEPTAR\|DESCARTAR, motivo?}` | ✅ |
| `PATCH /consultas/{id}/sugerencias/{sid}/anonimizacion` | Operador dueño | Revisión manual EX-08: `{texto_revisado}` | ✅ |
| `POST /consultas/{id}/derivaciones` | Operador dueño | `{area_destino_id, motivo}` → `DERIVADA` | ✅ |
| `PATCH /consultas/{id}/derivaciones/{did}` | Operador dueño | `{respuesta_nivel_2, observacion?}` → `EN_ANALISIS` | ✅ |
| `POST /consultas/{id}/respuesta` | Operador dueño | `{texto, origen, sugerencia_id?, marca_codigo?, motivo?, confirmo_baja_confianza?}` → `RESPONDIDA` | ✅ |
| `POST /consultas/{id}/cierre` | Operador dueño | → `CERRADA` | ✅ |
| `PATCH /consultas/{id}/clasificacion` | Supervisor | `{tipo_id, categoria_id}` | ◐ |
| `POST /documentos` | Referente | `{seccion_id, tipo_documento_id, titulo}` | ✅ |
| `POST /documentos/{id}/versiones` | Referente | multipart: archivo + `vigencia_desde`, `vigencia_hasta?` | ✅ |
| `GET /documentos` / `GET /documentos/{id}/versiones` | Referente | Lista con estado de procesamiento | ✅ |
| `POST /versiones/{id}/baja` | Referente | Cierra vigencia / desactiva | ✅ |
| `GET /versiones/{id}/original` | Operador, Supervisor, Referente | Descarga (MVP: autorizado por sesión; post-MVP: Signed URL 5 min) | ◐ |
| `GET /bandejas/aprobacion` | Supervisor, Referente | Pendientes (excluye propias marcadas) | ✅ |
| `POST /conocimiento/{id}/aprobar` | Supervisor, Referente | Autor ≠ aprobador; encola indexación | ✅ |
| `POST /conocimiento/{id}/rechazar` | Supervisor, Referente | `{motivo}` obligatorio | ✅ |
| `GET /bandejas/control` · `POST /controles/{id}` | Supervisor | Control posterior EX-07 | ◐ |
| `GET /indicadores?desde=&hasta=` | Supervisor | Tablero | ◐ |
| `GET /indicadores/faltantes` | Supervisor | Sin respuesta / baja confianza | ◐ |
| `GET /auditoria?usuario=&accion=&desde=&hasta=` | Auditor | Logs | ◐ |
| `GET /salud` | Público | DB, Ollama, circuito (sin datos sensibles) | ✅ |

## Contrato central: `POST /api/v1/consultas/{id}/sugerencias`
Entrada: sin cuerpo (usa la consulta ya registrada: `modulo`, `fecha_problema`, `texto_anonimizado`). Opcional `{ "reintento": true }`.

Salida 200:
```json
{
  "sugerencia_id": "e47ba10a-42cc-4971-a123-1e01b2a3d999",
  "estado_consulta": "EN_ANALISIS",
  "texto_sugerido": "Para subsanar el bloqueo B-412 en internación domiciliaria para jubilados, constatar la carga del Formulario F-80 en Autorizaciones Especiales [F1]...",
  "sin_informacion": false,
  "confianza": 0.81,
  "requiere_confirmacion": false,
  "anonimizacion": { "ok": true, "entidades": ["DNI", "NOMBRE"] },
  "avisos": ["VERSION_NO_VIGENTE_A_LA_FECHA"],
  "fuentes": [
    { "ref": "F1", "tipo": "FRAGMENTO", "documento": "Manual Circuitos SIA", "seccion": "Autorizaciones",
      "version": 3, "vigencia": "2026-01-01/2026-06-30", "version_actual": 4, "version_id": "uuid" },
    { "ref": "C1", "tipo": "CONOCIMIENTO", "consulta_origen_numero": 4521 }
  ],
  "similares": [ { "numero": 4521, "resumen": "Rechazo B-412 ..." } ],
  "clasificacion_sugerida": { "tipo": "ERROR", "categoria": "AUTORIZACIONES" },
  "modelo": "qwen2.5:3b-instruct", "tokens": { "entrada": 1680, "salida": 240 },
  "tiempo_procesamiento_ms": 3150
}
```
Respuestas alternativas (siempre 200, la consulta no se pierde):
| Situación | `estado_consulta` | Campos |
|---|---|---|
| EX-03 timeout / circuito abierto | `PENDIENTE_SUGERENCIA` | `texto_sugerido: null`, `avisos: ["IA_NO_DISPONIBLE"]` |
| EX-01 sin fuentes | `EN_ANALISIS` | `sin_informacion: true`, `fuentes: []` |
| EX-08 anonimización dudosa | `REVISION_ANONIMIZACION` | `texto_sugerido` con fragmentos marcados `⟦…⟧`, `anonimizacion.ok: false` |
| EX-10 fuera de alcance | `EN_ANALISIS` | `avisos: ["FUERA_DE_ALCANCE"]` |
Errores: 403 (no es dueño), 404, 409 (estado no admite sugerencia), 429 (rate limit).

## Contratos internos
| Contrato | Firma (Python) |
|---|---|
| Login | `LoginInstitucionalClient.autenticar(usuario, password) -> IdentidadExterna(id_login, nombre, rol?)` · `esta_activo(id_login) -> bool` |
| Anonimizador | `anonimizar(texto: str, modo: Literal["entrada","salida"]) -> ResultadoAnon(texto, entidades: list[str], completo: bool)` |
| Recuperador | `buscar(q: ConsultaRecuperacion(texto, embedding, modulo_id, fecha_problema, k_frag, k_con)) -> list[Hallazgo(tipo, id, texto, score, metadatos)]` |
| Gateway generar | `generar(mensajes, temperatura=0.1, max_tokens=400) -> Generacion(texto, modelo, tokens_in, tokens_out, ms)` |
| Gateway embeddings | `embeddings(textos: list[str]) -> list[list[float]]` (dim 1024) |
| Gateway clasificar | `clasificar(texto, catalogo) -> (tipo_codigo, categoria_codigo)`; valores fuera de catálogo → `None` |
| Cola | `encolar(tipo, ref_id, session)` · `tomar_siguiente() -> Trabajo` (`FOR UPDATE SKIP LOCKED`) |

## API del login institucional (mock)
`POST /auth/login {usuario, password}` → `200 {id_login, nombre, rol}` | `401` | `503`. `GET /auth/usuarios/{id_login}/estado` → `{activo}`.
El contrato real está "a definir con la institución"; el adaptador aísla el cambio.
