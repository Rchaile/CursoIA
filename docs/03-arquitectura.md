# 03 · Arquitectura

## Topología: monolito modular desacoplado
Un backend FastAPI con módulos internos con contratos explícitos, un worker para tareas largas y el servidor de modelos como proceso aparte detrás de un gateway propio. Se descartaron microservicios (sobredimensionado para un módulo y un equipo chico) y plataformas RAG existentes (Dify/RAGFlow/Open WebUI: no modelan estados, vigencias, marcas ni aprobaciones).

```mermaid
flowchart LR
  subgraph Cliente
    UI[SPA React + TS]
  end
  subgraph VPS Linux - Docker Compose
    RP[Reverse proxy HTTPS]
    subgraph Backend FastAPI
      SEG[Seguridad y sesión]
      CON[Consultas]
      ASI[Asistente RAG]
      ANO[Anonimización]
      DOC[Documentación]
      CONO[Conocimiento]
      REP[Reportes]
      AUD[Auditoría]
      REC[[RecuperadorInterface]]
      GW[[Gateway IA]]
    end
    WK[Worker: ingesta / indexación]
    DB[(PostgreSQL 16 + pgvector)]
    FS[(Archivos originales)]
    OL[Ollama: LLM + bge-m3]
    LM[Login mock]
  end
  UI --> RP --> SEG
  SEG --> LM
  CON --> ASI --> ANO
  ASI --> REC --> DB
  ASI --> GW --> OL
  DOC --> FS
  DOC -- encola --> DB
  WK --> DB
  WK --> GW
  CONO -- encola --> DB
  CON & DOC & CONO & SEG --> AUD --> DB
```

## Límite IA vs. lógica determinística
| Dimensión | Determinístico (backend / SQL) | IA (Ollama) |
|---|---|---|
| Autenticación y permisos | API login, cookie HttpOnly firmada, RBAC por endpoint | No interviene |
| Vigencia | Filtro SQL por `fecha_problema` | No interviene |
| Anonimización | Regex DNI, CUIL, afiliado, matrícula, teléfono; bloqueo EX-08 | NER (Presidio/spaCy): fuera del MVP, ver ADR-014 |
| Recuperación | tsvector, filtros, umbrales, deduplicación por hash | Similitud coseno (HNSW, bge-m3) |
| Validación de salida | Citas ⊆ IDs enviados; anti-XSS; re-anonimización | Redacción |
| Clasificación | Solo valores de catálogo; otro valor → descartado | Propone tipo/categoría (el gateway lo soporta; el flujo todavía no lo usa) |
| Estados | Máquina de estados en backend + transacción | No interviene |
| Confianza | Calculada con señales externas (puntaje de recuperación, cobertura de citas) | No se le pregunta |

## Módulos y responsabilidades
| Módulo | Dueño de tablas | Responsabilidad |
|---|---|---|
| `seguridad` | usuarios, perfiles, sesiones | Login delegado (adaptador `LoginInstitucionalClient`), sesión, dependencia `require_perfil(...)` |
| `consultas` | consultas, respuestas_finales, derivaciones, controles_posteriores | Registro, máquina de estados, marcas, derivación, cierre |
| `asistente` | sugerencias, fuentes_citadas | Orquestación RAG: anonimizar → recuperar → prompt → validar → confianza/avisos |
| `anonimizacion` | — | `anonimizar(texto, modo) -> ResultadoAnonimizacion` |
| `documentacion` | modulos, secciones, documentos, documento_versiones, fragmentos | Alta/versionado/baja, validación de solapamiento, encolado de ingesta |
| `conocimiento` | conocimiento | Bandeja, aprobación (autor ≠ aprobador), encolado de indexación |
| `administracion` | catalogos, parametros | Catálogos y umbrales (seed en MVP) |
| `reportes` | — (sin tablas) | Tablero (T-27): combina los indicadores que calculan `consultas` y `asistente`, cada uno sobre sus tablas |
| `auditoria` | auditoria | `registrar(...)` en la sesión de BD de la acción |
| `recuperador` | — | `RecuperadorInterface.buscar(texto, embedding, modulo_id, fecha_problema, k)` |
| `gateway_ia` | — | `generar`, `embeddings`, `clasificar`; timeout, circuit breaker, métricas |
| `workers` | trabajos | Cola con `SKIP LOCKED`, reintentos (3) |

## Estructura del repositorio
```
aima/
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI, routers, middlewares
│   │   ├── core/                   # config (pydantic-settings), db, logging JSON, errores, salud, ratelimit, security_headers
│   │   ├── modules/<modulo>/       # models.py, schemas.py, service.py, router.py
│   │   ├── recuperador/            # interface.py, pgvector.py
│   │   ├── gateway_ia/             # client.py, circuito.py (circuit breaker), errores.py; el prompt vive en modules/asistente/prompt.py
│   │   ├── workers/                # cola.py, extraccion.py, fragmentacion.py, ingesta.py, run.py (indexación de conocimiento: T-23)
│   │   └── scripts/seed.py
│   ├── alembic/
│   ├── tests/
│   └── pyproject.toml
├── frontend/                       # Vite + React + TS
├── login-mock/                     # FastAPI mínima con el contrato de la API institucional
├── data/sinteticos/                # documentos y consultas ficticias del SIA
├── infra/                          # Caddyfile / apache.conf, scripts de backup
├── docs/
├── docker-compose.yml
├── .env.example
└── CLAUDE.md
```

## Stack tecnológico justificado (tabla obligatoria Entrega 2, sección 2)
| Componente | Tecnología | Por qué esta y no otra |
|---|---|---|
| Frontend | React + TypeScript (Vite) | Recomendado en el relevamiento; SPA con estados de carga y bandejas por perfil; tipado reduce errores de contrato. Streamlit descartado: no permite UX de bandejas, accesibilidad WCAG ni control de XSS fino. |
| Backend | Python + FastAPI | OCR y clientes de LLM son nativos de Python (y Presidio/spaCy, si se retoma el NER: ADR-014); async para no bloquear mientras el LLM genera; OpenAPI/Swagger automático (enlace pedido en la entrega). Laravel/PHP evaluado (experiencia del equipo) pero obliga a un segundo runtime Python para IA. |
| Base de datos | PostgreSQL 16 + pgvector | ACID para estados y aprobaciones; vigencia y vectores en la **misma consulta SQL y transacción**; tsvector para búsqueda híbrida. ChromaDB/FAISS sin transacciones ni filtrado rico; Pinecone es cloud (viola Ley 25.326); SQL Server 2025 con licencia y vector en preview. |
| Modelo de IA | Local vía Ollama: `qwen2.5:3b-instruct` o `qwen2.5:7b-instruct` en CPU (ADR-019) → `llama3.1:8b`/`qwen2.5:14b` con GPU; embeddings `bge-m3` (1024 dim, multilingüe) | Costo por token 0, datos no salen de la red; buen español. GPT-4o/Claude/Gemini descartados por privacidad de datos de salud. |
| Orquestación | Código propio liviano | Las reglas propias (vigencia, anonimización, marcas, validación de citas) pesan más que lo que aporta LangChain; menos dependencias y control total del prompt. |
| Cola de trabajos | Tabla PostgreSQL + `FOR UPDATE SKIP LOCKED` | Sin otra pieza que operar; transaccional con la acción que encola. |
| Despliegue | VPS Linux + Docker Compose + reverse proxy HTTPS | Reproduce el entorno on-premise Linux del diseño; Vercel/Render no permiten correr Ollama ni garantizan soberanía de datos. |

## Despliegue: diseño institucional vs. entrega
| | Diseño institucional (producción) | Entrega 2 (VPS) |
|---|---|---|
| Nodo app + IA | Servidor Linux con Apache + GPU 16–24 GB | VPS Linux (sin GPU o GPU chica) |
| Datos | PostgreSQL en Windows Server | PostgreSQL en contenedor del mismo VPS |
| Servidor de modelos | Ollama → vLLM | Ollama |
| Login | API institucional | `login-mock` con el mismo contrato |
Ver ADR-002 y ADR-003 en `13-decisiones.md`.

## Resiliencia
- **Gateway IA**: timeout `IA_TIMEOUT_S`; circuit breaker 3 fallos → abierto `IA_CB_OPEN_S`=60 s → la consulta queda `PENDIENTE_SUGERENCIA` sin llamar al modelo.
- **Rate limit**: 10 req/min por operador en `POST /consultas/{id}/sugerencias`, en memoria (`core/ratelimit.py`, T-25, ADR-017).
- **Worker**: reintento idempotente hasta 3 veces → versión `PARA_REVISION` (EX-09).
