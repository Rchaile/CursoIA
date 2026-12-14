# 01 · Visión y alcance

## Problema
La Mesa de Ayuda de la Obra Social Provincial atiende consultas de delegaciones, centros de atención y prestadores sobre el módulo **SIA** y circuitos administrativos. Hoy:

1. **Dispersión documental**: manuales, normativas y diagramas en PDF escaneados, imágenes y TXT. Búsqueda manual de 12 a 18 min por llamada.
2. **Vigencia retroactiva**: muchas consultas refieren a hechos pasados y se responden con la norma actual.
3. **Escalamiento excesivo a Nivel 2** (Área de Sistemas / Referentes): ~25 % de derivación, resoluciones de 48–72 h.
4. Las búsquedas léxicas puras fallan por vocabulario; las soluciones cloud violan la Ley 25.326 y no controlan vigencias.

## Propuesta
Asistente en co-work para el **operador** (no atiende al público) que:
- responde desde documentación interna **vigente a la fecha del problema** y desde casos resueltos aprobados,
- cita siempre la fuente verificable,
- anonimiza datos de afiliados,
- aprende de respuestas aprobadas (incluidas las soluciones devueltas por Nivel 2) **sin reentrenar** el modelo,
- registra cada consulta con origen, clasificación, derivación y estado.

## Objetivos medibles (de la Primera Entrega)
| Indicador | Hoy | Meta |
|---|---|---|
| Tiempo por consulta | 15 min | 3 min |
| Derivación a Nivel 2 | 25 % (~50/día) | 5 % (~10/día) |
| Sugerencia generada | — | ≤ 10 s en el 90 % (RNF-06) |
| Volumen | 150–200 consultas/día | — |

## Alcance Etapa 1 (sistema real, piloto SIA)
Incluido: carga y versionado de documentación con vigencias (PDF, imágenes con OCR, CSV, TXT; en el MVP el OCR queda diferido, ADR-011) · consulta en lenguaje natural con RAG + historial · registro completo de consultas · validación del operador y aprobación de supervisores/referentes · aprendizaje por pares aprobados · anonimización · login institucional vía API · tablero básico y auditoría.

Fuera de alcance: otros módulos · migración a Qdrant/Weaviate (Etapa 2) · atención directa a afiliados · operar sobre el sistema institucional · integración con la herramienta de tickets.

## Alcance del MVP para la Entrega 2 (6/12/2026)
La Entrega 2 exige **app funcionando en producción** (VPS) con **datos sintéticos** y repo con commits progresivos. Con una sola desarrolladora, el MVP prioriza el **flujo central completo** de punta a punta:

| Incluido en MVP | Simplificado en MVP | Diferido (post-entrega, Etapa 1 completa) |
|---|---|---|
| Login (contra **mock** de la API institucional) con 5 perfiles | Clasificación automática: LLM elige de catálogo cerrado; corrección de supervisor | Exportación Excel/PDF (RF-21) |
| Registrar consulta + sugerencia RAG con citas y vigencia | Anonimización: regex propias y disparadores, sin NER (ADR-014) | Retención y depuración parametrizable (RF-27) |
| Aceptar / corregir / resolver a mano / derivar a Nivel 2 / cerrar | Tablero: 4 indicadores en una pantalla | Signed URLs a originales (se abren con la sesión, "Ver documento") |
| Bandeja de aprobación + indexación del conocimiento | Sin OCR (ADR-011, T-31): imágenes y PDF sin texto → `PARA_REVISION` (EX-09) | Control posterior EX-07 completo (se registra la marca) |
| Carga de documentos con versiones y vigencia + ingesta asíncrona | Auditoría: inserción + listado simple | ABM de catálogos por UI (se cargan por seed) |
| EX-01, EX-03, EX-06, EX-08 funcionando | EX-05 (conflicto): aviso si 2 fuentes de distintos documentos con baja coherencia | ClamAV, cifrado en reposo, hash encadenado |

> Regla: si una funcionalidad del MVP no llega, se documenta como "pendiente" en el checklist en lugar de entregarla a medias.

## Supuestos
- La API real del login institucional se integrará después; se implementa un **adaptador** con la misma interfaz y un mock.
- El VPS no tiene GPU: se usa un modelo chico (3B) y el timeout se parametriza (ver ADR-003).
- Catálogo de tipos y categorías aún no definido por la institución → se propone uno inicial (ver `04-modelo-datos.md`).
