"""Catálogo cerrado de acciones auditables (RF-23, docs/07-seguridad.md).

Solo se incluyen acciones **nombradas** en la documentación. Fuente de cada una:

- `ACCESO_DENEGADO`: docs/07 (matriz de permisos) y docs/10 CP-09 — perfil no permitido → 403 + auditoría (mesa compartida, ADR-015).
- `LOGIN_SERVICIO_NO_DISPONIBLE`: docs/07 (EX-04) — login institucional caído → 503 + auditoría.
- `DOCUMENTO_CREADO`, `VERSION_CARGADA`, `VERSION_DADA_DE_BAJA`: T-12 (HU-07, `POST /documentos`,
  `POST /documentos/{id}/versiones` y `POST /versiones/{id}/baja`). Nombres aprobados por la
  desarrolladora (2026-12-03); documentadas en docs/07.
- `VERSION_PROCESADA`: T-13 (worker de ingesta). Acción del sistema (`usuario_id` None) al dejar una
  versión `INDEXADA` o `PARA_REVISION`; detalle: `estado`, `motivo_codigo`, `cantidad`. Aprobada por la
  desarrolladora (2026-12-03); documentadas en docs/07.

- `VERSION_REINTENTADA`: el referente vuelve a pedir la indexación de una versión `PARA_REVISION`
  (`POST /versiones/{id}/reintento`, pedido de la desarrolladora del 2026-12-14); documentada en docs/07.

- `CONSULTA_REABIERTA` y `CONOCIMIENTO_DADO_DE_BAJA`: "No se resolvió"
  (`POST /consultas/{id}/reapertura`, pedido de la desarrolladora del 2026-12-14); documentadas en docs/07.

- `LOGIN_OK`, `LOGIN_FALLIDO`, `LOGOUT`: T-08 (HU-01, RF-23 "accesos"). Aprobadas por la desarrolladora
  (2026-12-03); documentadas en docs/07. `LOGIN_FALLIDO` nunca guarda el usuario tipeado ni la
  contraseña: solo `motivo_codigo` (`CREDENCIALES_INVALIDAS`, `NO_HABILITADO`, `INACTIVO`).

- `CONSULTA_REGISTRADA`, `CONSULTA_ESTADO_CAMBIADO`: T-16 (HU-02, `POST /consultas` y
  `consultas.service.transicionar`). Aprobadas por la desarrolladora (2026-12-04); documentadas en docs/07. Detalle del registro: `estado`, `codigo` (módulo), `cantidad` (entidades reemplazadas) y
  `motivo_codigo=ANONIMIZACION_INCOMPLETA` si corresponde. Del cambio de estado: `estado_anterior`,
  `estado_nuevo` y, opcionalmente, `motivo_codigo`.

- `SUGERENCIA_GENERADA`, `SUGERENCIA_NO_GENERADA`: T-18 (`POST /consultas/{id}/sugerencias`). Aprobadas
  por la desarrolladora (2026-12-04); documentadas en docs/07. `GENERADA` cuando queda
  fila en `sugerencias` (OK, EX-01, EX-08; entidad `sugerencia`); `NO_GENERADA` cuando no (EX-03, EX-10,
  anonimización de entrada incompleta; entidad `consulta`). Detalle: `estado` (de la consulta), `codigo`
  (resultado), `cantidad` (reemplazos de la anonimización de salida) y `motivo_codigo` (motivos de
  anonimización en EX-08; si no, los avisos). Nunca texto.

- `SUGERENCIA_ACEPTADA`, `SUGERENCIA_DESCARTADA`, `ANONIMIZACION_REVISADA`, `CONSULTA_DERIVADA`,
  `RETORNO_NIVEL2_REGISTRADO`, `RESPUESTA_REGISTRADA`, `CONSULTA_CERRADA`, `CONOCIMIENTO_PROPUESTO`: T-21
  (resolución, derivación, cierre y revisión de EX-08 y de la entrada). Aprobadas por la desarrolladora
  (2026-12-04); documentadas en docs/07.
  Detalle solo con códigos y cantidades; nunca el texto de la respuesta, del motivo ni de Nivel 2.

- `CONOCIMIENTO_APROBADO`, `CONOCIMIENTO_RECHAZADO`, `CONOCIMIENTO_INDEXADO`: T-23 (bandeja de
  aprobación, HU-06, RF-13/14, CU-04). Aprobado/rechazado: detalle `estado_anterior`, `estado_nuevo`
  (y `cantidad` = largo del motivo en el rechazo; nunca el texto). Indexado: acción del sistema
  (`usuario_id` None) cuando el worker guarda el embedding; detalle `estado` y `cantidad` (dimensión).
  El intento de aprobar o rechazar lo propio (docs/04 "Autor ≠ aprobador", CP-10) se audita como
  `ACCESO_DENEGADO` con `recurso=conocimiento` y `motivo_codigo=AUTOR_IGUAL_APROBADOR`. Aprobadas por
  la desarrolladora (2026-12-05); documentadas en docs/07.

- `CONSULTA_MODIFICADA`: ajuste 2026-12-05 (`PATCH /consultas/{id}`, edición de la consulta mientras no
  está resuelta). Detalle: `estado` (final), `campo` (lista de **nombres** de los campos cambiados, nunca
  valores), `cantidad` (sugerencias descartadas por la edición) y `motivo_codigo`
  (`ANONIMIZACION_INCOMPLETA` si el texto nuevo quedó incompleto). Aprobada por la desarrolladora el
  2026-12-05 (también que editar no cambie el estado de la consulta); documentada en docs/07.

Acciones que la documentación pide auditar pero todavía **sin nombre** (no se inventan acá; se
agregan cuando docs/05 o docs/07 las nombren, en la tarea que las use):
- cambios de catálogos y perfiles (HU-13) — post-MVP.

Agregar una acción = sumarla a este Enum **y** a la documentación en el mismo commit.
"""

from enum import StrEnum


class Accion(StrEnum):
    ACCESO_DENEGADO = "ACCESO_DENEGADO"
    LOGIN_SERVICIO_NO_DISPONIBLE = "LOGIN_SERVICIO_NO_DISPONIBLE"
    DOCUMENTO_CREADO = "DOCUMENTO_CREADO"
    VERSION_CARGADA = "VERSION_CARGADA"
    VERSION_DADA_DE_BAJA = "VERSION_DADA_DE_BAJA"
    VERSION_PROCESADA = "VERSION_PROCESADA"
    VERSION_REINTENTADA = "VERSION_REINTENTADA"
    LOGIN_OK = "LOGIN_OK"
    LOGIN_FALLIDO = "LOGIN_FALLIDO"
    LOGOUT = "LOGOUT"
    CONSULTA_REGISTRADA = "CONSULTA_REGISTRADA"
    CONSULTA_ESTADO_CAMBIADO = "CONSULTA_ESTADO_CAMBIADO"
    CONSULTA_MODIFICADA = "CONSULTA_MODIFICADA"
    SUGERENCIA_GENERADA = "SUGERENCIA_GENERADA"
    SUGERENCIA_NO_GENERADA = "SUGERENCIA_NO_GENERADA"
    SUGERENCIA_ACEPTADA = "SUGERENCIA_ACEPTADA"
    SUGERENCIA_DESCARTADA = "SUGERENCIA_DESCARTADA"
    ANONIMIZACION_REVISADA = "ANONIMIZACION_REVISADA"
    CONSULTA_DERIVADA = "CONSULTA_DERIVADA"
    RETORNO_NIVEL2_REGISTRADO = "RETORNO_NIVEL2_REGISTRADO"
    RESPUESTA_REGISTRADA = "RESPUESTA_REGISTRADA"
    CONSULTA_CERRADA = "CONSULTA_CERRADA"
    CONSULTA_REABIERTA = "CONSULTA_REABIERTA"
    CONOCIMIENTO_PROPUESTO = "CONOCIMIENTO_PROPUESTO"
    CONOCIMIENTO_APROBADO = "CONOCIMIENTO_APROBADO"
    CONOCIMIENTO_RECHAZADO = "CONOCIMIENTO_RECHAZADO"
    CONOCIMIENTO_INDEXADO = "CONOCIMIENTO_INDEXADO"
    CONOCIMIENTO_DADO_DE_BAJA = "CONOCIMIENTO_DADO_DE_BAJA"
