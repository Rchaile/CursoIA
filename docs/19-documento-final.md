# AIMA · Asistente Inteligente para Mesa de Ayuda
**Trabajo de Fin de Ciclo · Curso de IA para Programadores (UTN FRBA) · Entrega 2**

> Actualizado el 15/12/2026. Sigue las secciones de la plantilla de la cátedra (`Entrega_2_N2.docx`). Lo marcado con ⏳ depende de la publicación o de una persona: la lista está al final.

## Acceso directo
| Recurso | Dónde |
|---|---|
| Repositorio | <https://github.com/Rchaile/CursoIA> |
| Aplicación en vivo | ⏳ URL (ver "Datos de la publicación") |
| Estado de la aplicación | ⏳ `URL/api/v1/salud` |
| Guía de instalación | [20-instalacion-servidor.md](20-instalacion-servidor.md) |
| API (Swagger) | [Captura](evidencias/capturas/15-swagger.png). Apagada en el servidor por seguridad |
| Registros con tiempos y tokens | [`evidencias/logs-sugerencias.jsonl`](evidencias/logs-sugerencias.jsonl) |
| Video de demostración | ⏳ Se graba con la aplicación publicada; guion en [12-checklist-entrega2.md](12-checklist-entrega2.md) |

El repositorio y la demo usan **solo datos sintéticos**: ninguna persona, documento o normativa es real.

## Datos de la publicación
⏳ **Para completar por el equipo después de publicar.** El paso 9 de la [guía de instalación](20-instalacion-servidor.md) indica de dónde sale cada dato.

| Dato | Valor |
|---|---|
| URL de la aplicación | ⏳ |
| Estado (`URL/api/v1/salud`) | ⏳ `ok` / `degradado` |
| Fecha de publicación | ⏳ |
| Publicado por | ⏳ rol, sin nombre: el nombre va en el Word |
| Servidor: sistema operativo, núcleos y memoria | ⏳ |
| Placa de video | ⏳ modelo, o "no tiene" |
| Certificado | ⏳ público / interno (el navegador muestra una advertencia) |
| Modelo de IA (`IA_MODELO_LLM`) | ⏳ |
| Tiempo máximo de espera (`IA_TIMEOUT_S`) | ⏳ |
| Tiempo habitual de una sugerencia en el servidor | ⏳ |
| Prueba de humo | ⏳ fecha y `HUMO OK` |
| Probado desde otra red | ⏳ sí / no |
| Versión publicada (`git rev-parse --short HEAD`) | ⏳ |

**Usuarios para la corrección:** `operador1`, `supervisor1`, `referente1` y `auditor1`. La contraseña se informa solo en el Word que recibe la cátedra, nunca en este archivo.

**Capturas del servidor:** ⏳ ingreso con la URL a la vista · ⏳ una sugerencia con citas · ⏳ `ollama ps`.

## Ficha técnica
| | |
|---|---|
| Nombre | AIMA – Asistente Inteligente para Mesa de Ayuda |
| Integrantes y roles | Los seis de la Primera Entrega. Los nombres van en el Word y no en este archivo, porque el repositorio será público |
| Organización destinataria | Obra Social Provincial |
| Personas destinatarias | Operador base y operador avanzado de Mesa de Ayuda, jefe de Mesa de Ayuda, gerente de Sistemas e ingenieros de Sistemas (Nivel 2, los que conocen el SIA) |
| Dominio | Salud: mesa de ayuda interna, módulo SIA (Sistema Asistencial) |
| Estado | Aplicación completa para el flujo central. Probada en la PC de desarrollo; ⏳ publicación en el servidor |

**Resumen.** La Mesa de Ayuda de una obra social provincial responde consultas de delegaciones, centros de atención y prestadores. La documentación está dispersa y cambia con el tiempo: un problema de agosto de 2025 se resuelve con la norma de esa fecha, no con la actual. AIMA es un asistente para el operador. Registra la consulta, oculta los datos personales, busca la documentación **vigente a la fecha del problema** y propone una respuesta que cita sus fuentes. El operador la usa, la corrige, resuelve a mano o deriva a Nivel 2. Las respuestas corregidas pueden aprobarse y alimentar sugerencias futuras, sin reentrenar el modelo. Todo corre en equipos propios con modelos locales, porque los datos de salud no pueden salir a la nube. El modelo solo redacta: permisos, vigencias, estados y validación de citas los decide el código. En la evaluación con 30 preguntas, la búsqueda encontró el documento correcto en las 17 que tenían respuesta, siempre en la versión vigente. Con el modelo de 7B, el sistema entregó una respuesta con cita válida en todas las preguntas con respuesta que llegó a procesar a tiempo. Quedan dos límites medidos: sin placa de video una sugerencia tarda unos 40 segundos, y a veces el modelo cita un dato parecido que no responde la pregunta. Por eso ninguna respuesta se envía sin que una persona la revise.

### Objetivos de la Primera Entrega y qué se puede afirmar hoy
| Indicador | Situación inicial | Meta | Hoy |
|---|---|---|---|
| Tiempo por consulta | 15 min | 3 min | Sin medir: requiere el piloto con operadores |
| Derivación a Nivel 2 | 25 % | 5 % | Sin medir: requiere el piloto |
| Sugerencia generada | — | ≤ 10 s en el 90 % | **No se cumple sin GPU**: unos 40 s de mediana (sección 7) |

### Qué quedó hecho y qué no
| Hecho | Fuera de esta entrega |
|---|---|
| Ingreso con cinco perfiles contra un simulador del login institucional | Integración con el login real |
| Registro, sugerencia con citas, corrección, resolución manual, derivación y cierre. Si la respuesta no sirvió, la consulta vuelve a análisis con el motivo | Clasificación automática de consultas: el gateway la soporta, pero el flujo no la usa |
| Documentos con versiones, vigencias e indexación en segundo plano; el original se abre desde la fuente citada | OCR: los escaneos quedan "Para revisión" |
| Aprobación de conocimiento con separación de funciones | Consultas similares en pantalla |
| Anonimización de entrada y de salida | Pantalla para administrar secciones y catálogos: se cargan con un script |
| Tablero del supervisor y consulta de la auditoría | Exportar a Excel o PDF, y filtrar el tablero por operador, canal o categoría |

### Qué cambió respecto del diseño de la Primera Entrega
| Diseño | Implementado | Motivo |
|---|---|---|
| Presidio para anonimizar | Reglas propias con doble pasada | ADR-014 |
| GPU de 24 GB con modelos de 8B a 14B | CPU con 3B o 7B | Hardware disponible: ADR-003 y ADR-019 |
| PostgreSQL en otro servidor y Apache | Todo en Docker Compose, con Caddy | ADR-002 |
| OCR de escaneos | Quedan "Para revisión" | ADR-011 |

## 1. Arquitectura técnica y UML
**Monolito modular** en FastAPI: cada módulo es dueño de sus tablas y los demás lo usan a través de su servicio. Las tareas largas van a un proceso aparte, y los modelos corren en Ollama detrás de un gateway propio. Se descartaron los microservicios, por exceso para un solo módulo y un equipo chico, y las plataformas RAG ya armadas, porque no manejan estados, vigencias ni aprobaciones.

```mermaid
flowchart LR
  UI[React + TypeScript] -->|HTTPS| RP[Caddy]
  subgraph Servidor con Docker Compose
    RP --> API[Backend FastAPI<br/>seguridad · consultas · asistente<br/>anonimización · documentación<br/>conocimiento · auditoría · reportes]
    API --> DB[(PostgreSQL 16<br/>+ pgvector)]
    API --> GW[[Gateway de IA<br/>timeout + circuit breaker]] --> OL[Ollama<br/>LLM + bge-m3]
    API --> LM[Login institucional<br/>simulado]
    WK[Worker<br/>ingesta e indexación] --> DB
    WK --> GW
  end
```

**Qué decide el código y qué hace la IA**
| Tema | Código y SQL | IA |
|---|---|---|
| Permisos y estados | Siempre | Nunca |
| Vigencia | Filtro por fecha del problema, **antes** de ordenar por similitud | Nunca |
| Anonimización | Reglas propias; si hay dudas, la salida no se libera | Nunca |
| Búsqueda | Texto completo, umbral y orden | Vectores de la pregunta y los documentos |
| Respuesta | Valida que cada cita exista y calcula la confianza | Redacta |

**Pedido de una sugerencia**
```mermaid
sequenceDiagram
  actor O as Operador
  participant W as Interfaz
  participant A as Backend
  participant D as PostgreSQL
  participant I as Ollama
  O->>W: Registra consulta y fecha del problema
  W->>A: POST /consultas
  A->>A: Anonimiza el texto
  A->>D: Guarda consulta y auditoría (misma transacción)
  W->>A: POST /consultas/{id}/sugerencias
  A->>I: Vector del texto anonimizado
  A->>D: Busca solo versiones vigentes a esa fecha
  alt Nada supera el umbral
    A-->>W: "No encontré documentación" (EX-01)
  else Hay fuentes
    A->>I: Fuentes + texto anonimizado
    alt IA caída o fuera de tiempo
      A-->>W: Pendiente de sugerencia (EX-03)
    else Responde
      A->>A: Valida citas, calcula confianza, anonimiza la salida
      A->>D: Guarda sugerencia, fuentes y auditoría
      A-->>W: Respuesta con citas, vigencia y avisos
    end
  end
  O->>W: Usa, corrige, resuelve a mano o deriva
```

## 2. Tecnología elegida
| Componente | Tecnología | Por qué esta y no otra |
|---|---|---|
| Interfaz | React + TypeScript (Vite) | Bandejas por perfil y control fino de accesibilidad. Streamlit no lo permite |
| Backend | Python 3.12 + FastAPI | Ecosistema de IA y documentos en un solo lenguaje, y OpenAPI automático. Con PHP haría falta un segundo entorno para la IA |
| Base de datos | PostgreSQL 16 + pgvector | Vigencia, vectores y transacciones en la **misma consulta**. Pinecone es un servicio en la nube; FAISS y ChromaDB no dan esas garantías |
| IA | Ollama, `qwen2.5` de 3B o 7B y `bge-m3` | Sin costo por uso y sin sacar datos de la red |
| Orquestación de la IA | Código propio | Vigencia, anonimización y citas son reglas propias: LangChain sumaba dependencias sin resolverlas |
| Cola de trabajos | Tabla en PostgreSQL | Evita operar Redis o RabbitMQ |
| Despliegue | Docker Compose + Caddy | Mismo entorno en la PC y en el servidor, con HTTPS |

**Sobre la caché:** no se guardan respuestas, porque cada una depende de la fecha y del texto. Sí se aprovechan el modelo precargado en memoria y la caché interna de PostgreSQL y de Ollama. Las decisiones de diseño están en [13-decisiones.md](13-decisiones.md) (ADR-001 a ADR-022).

## 3. Evidencia de funcionamiento
Capturas de la aplicación y la IA reales en la PC de desarrollo, el 12/12/2026, con datos sintéticos. La 5 y la 6 son del 15/12/2026 y muestran la interfaz con datos simulados, sin servidor ni IA. El índice completo está en [evidencias/README.md](evidencias/README.md). ⏳ Repetir la URL, los tiempos y Ollama en el servidor.

### 3.1 Capturas de pantalla
**1. Ingreso**
![Pantalla de ingreso](evidencias/capturas/01-ingreso.png)

**2. Nueva consulta.** El texto incluye un nombre y un DNI ficticios.
![Nueva consulta](evidencias/capturas/04-nueva-consulta.png)

**3. Sugerencia con cita, vigencia y anonimización.** El problema es del 10/08/2025: cita la versión 1 del manual y avisa que la actual es la 2.
![Sugerencia con fuentes](evidencias/capturas/07-sugerencia-citas-vigencia.png)

**4. La IA puede caerse; la mesa no.** Con Ollama desconectado a propósito, la consulta queda guardada y se puede resolver a mano.
![IA no disponible](evidencias/capturas/11-ia-caida-ex03.png)

**5. Acciones desde la bandeja.** Cada consulta ofrece lo que su estado permite, sin tener que abrirla.
![Bandeja con acciones](evidencias/capturas/16-bandeja-acciones.png)

**6. "No se resolvió".** La consulta vuelve a análisis, la respuesta queda en el historial y el caso deja de alimentar sugerencias.
![No se resolvió](evidencias/capturas/17-no-se-resolvio.png)

### 3.2 Registros del servidor
Pedido real de la captura 3, del 12/12/2026. Los tres registros comparten `request_id`:
```text
ia.embeddings  bge-m3               tokens_in=31   tokens_out=0    216 ms     ok
ia.generar     qwen2.5:7b-instruct  tokens_in=742  tokens_out=52   25.742 ms  ok
POST /api/v1/consultas/{id}/sugerencias                            25.997 ms  200
```
Campos principales de la respuesta JSON:
```json
{
  "estado_consulta": "EN_ANALISIS",
  "sin_informacion": false,
  "texto_sugerido": "Tenés que completar el Formulario F-60, adjuntarlo a la solicitud y reenviarla a la bandeja general de Autorizaciones. No se debe volver a cargar la prestación desde cero. [F1]",
  "confianza": 0.684,
  "avisos": [],
  "tokens": { "entrada": 742, "salida": 52 }
}
```
El servidor **no registra a propósito el contenido** de los pedidos ni de las respuestas, solo medidas y códigos: así ningún dato personal queda en los registros. Los originales, en JSON, están en [`evidencias/logs-sugerencias.jsonl`](evidencias/logs-sugerencias.jsonl).

**Pruebas automáticas:** 2.279 del backend, con PostgreSQL real e IA simulada, y 640 de la interfaz, con revisión de accesibilidad (14/12/2026). El 15/12 se repitieron las 640 de la interfaz y las 1.474 del backend que no necesitan base de datos, todas correctas.

### 3.3 Evaluación de la IA
Son 30 preguntas sobre 6 documentos: 17 con respuesta y 13 sin ella. El modelo de 7B se midió dos veces porque sus respuestas varían.

| | 3B | 7B, primera | 7B, segunda |
|---|---|---|---|
| Respuestas entregadas con cita válida | 6 de 17 | 16 de 16 | 17 de 17 |
| De ellas, con los datos esperados | 4 de 6 | 15 de 16 | 16 de 17 |
| Citas inventadas (todas descartadas) | 12 | 0 | 0 |
| Respuestas sin sustento mostradas | 1 de 13 | 2 de 13 | 1 de 11 |
| Tiempo habitual (mediana) | 10 s | 40 s | 36 s |

Los totales del 7B son menores porque 3 de las 60 preguntas superaron los 180 segundos. **El conjunto es chico:** sirve para comparar configuraciones, no para predecir el comportamiento con la documentación real. El detalle está en [10-pruebas.md](10-pruebas.md).

## 4. Experiencia de usuario
| Heurística de Nielsen | ¿Cumple? | Cómo se aplica | Captura |
|---|---|---|---|
| 1. Visibilidad del estado | Sí | "Buscando en la documentación vigente al 05/05/2026…"; estados con texto e ícono | [06](evidencias/capturas/06-generando-sugerencia.png), [03](evidencias/capturas/03-bandeja.png) |
| 2. Lenguaje del usuario | Sí | Fecha del problema, versión vigente, derivar a Nivel 2; sin códigos técnicos | [07](evidencias/capturas/07-sugerencia-citas-vigencia.png) |
| 3. Control y libertad | Parcial | Cancelar la generación sin perder la consulta; confirmar antes de registrar; "No se resolvió" permite volver atrás. Falta avisar al salir con cambios sin guardar | [09](evidencias/capturas/09-dialogo-usar.png), [17](evidencias/capturas/17-no-se-resolvio.png) |
| 5. Prevención de errores | Sí | Campos obligatorios señalados uno por uno; fecha futura no permitida | [05](evidencias/capturas/05-nueva-consulta-validacion.png) |
| 6. Reconocer antes que recordar | Sí | Consulta, respuesta y fuentes con su vigencia, juntas en una pantalla | [07](evidencias/capturas/07-sugerencia-citas-vigencia.png) |
| 9. Recuperarse de errores | Sí | Cada aviso dice qué pasó y qué se puede hacer | [11](evidencias/capturas/11-ia-caida-ex03.png), [14](evidencias/capturas/14-login-caido-ex04.png) |

**Accesibilidad.** El objetivo es WCAG 2.2 AA: contraste medido, uso completo con teclado, foco visible y avisos para lectores de pantalla.

**Prueba con un usuario real.** ⏳ Perfil, tiempo por tarea, dudas y qué se corrigió (guía de 15 minutos en [10-pruebas.md](10-pruebas.md)).

## 5. Seguridad
| Riesgo | Referencia | Medida en el código | Dónde (`backend/app/`) |
|---|---|---|---|
| Instrucciones maliciosas en la consulta o en un documento | OWASP LLM01 | Los datos van delimitados y escapados; el modelo no tiene herramientas ni acceso a la base | `modules/asistente/prompt.py` |
| Fuga de datos personales | OWASP LLM02, Ley 25.326 | Anonimización antes de la IA y sobre su respuesta; si la salida no es segura, no se muestra | `modules/anonimizacion/` |
| Confiar en la salida del modelo | OWASP LLM05 | Las citas inventadas se borran, sin cita válida no hay respuesta y el texto se muestra sin HTML | `modules/asistente/prompt.py` |
| Acceso indebido | OWASP API1 y API5 | Perfil exigido en cada operación; nadie aprueba lo que redactó | `modules/seguridad/deps.py`, `modules/conocimiento/service.py` |
| Abuso de recursos y fuerza bruta | OWASP API2 y API4 | Límites de pedidos y de intentos de ingreso, tiempo máximo y circuit breaker | `core/ratelimit.py`, `gateway_ia/` |
| Inyección SQL y XSS | OWASP A03 | Consultas parametrizadas y política de contenido estricta | `recuperador/pgvector.py`, `core/security_headers.py` |
| Archivos maliciosos | OWASP A08 | Formatos permitidos, verificación del contenido y máximo de 20 MB | `modules/documentacion/service.py` |
| Secretos expuestos | OWASP A05 | `.env` fuera del repositorio y búsqueda de secretos en cada commit | `.pre-commit-config.yaml` (raíz) |

**Riesgo aceptado (ADR-018).** Los documentos institucionales se anonimizan, pero un dato mal escrito no frena su carga: traen muchos números de normas que parecen datos personales. El referente que los sube es responsable de que no incluyan datos de afiliados. La tabla completa está en [07-seguridad.md](07-seguridad.md).

## 6. Trabajo con IA
El desarrollo se organizó con un **orquestador y nueve agentes especializados** de Claude Code. Las tareas de código se especificaron, se delegaron y las revisaron agentes que no las habían escrito. La desarrolladora tomó las decisiones de producto y autorizó cada commit.

| Herramienta | Uso | Evaluación crítica |
|---|---|---|
| Claude | Pasar el relevamiento a especificación y plan | Ordenó el trabajo, pero documentó archivos y funciones que nunca existieron |
| Claude Code | Código, pruebas, revisión, despliegue y documentación | Rápido y con buena cobertura; los errores más serios los detectó la revisión independiente |
| ChatGPT y Gemini | Etapa de diseño, junto con Claude (Primera Entrega): panorama, casos de uso y contratos | Dieron un borrador rápido, pero proponían enviar datos sensibles a la nube o que la IA adivinara fechas |

**Errores de la IA que se corrigieron**
| Qué propuso | Por qué era grave | Cómo se resolvió |
|---|---|---|
| Un anonimizador que daba por seguro un texto con un DNI escrito con comas o en dos líneas | El dato llegaba al modelo y a la pantalla | Normalización previa y bloqueo ante la duda |
| Guardar un texto inseguro que se había decidido no mostrar | Otra pantalla lo devolvía | Ese texto ya no se guarda (`bdb1672`) |
| Una redirección después del ingreso que aceptaba direcciones externas | Permitía llevar al usuario a un sitio falso | Se valida la dirección final (`fca23ca`) |
| Instrucciones que duplicaban las respuestas "con cita" de 6 a 12 | Las 12 eran solo referencias, sin texto | Se descartaron y se corrigió el control (`94486e5`) |
| Un tope de procesador para la IA que limitaba el promedio y no los picos | La PC de desarrollo se volvió a apagar con el tope puesto | Además se fija la cantidad de hilos en cada pedido (ADR-021). Falta confirmarlo con una prueba de carga |
| Concluir, con pocas preguntas, que la IA nunca respondía sin sustento | Con más preguntas apareció un caso | Se amplió la evaluación y se corrigió la afirmación (`68d25e6`) |

La bitácora completa está en [14-registro-cowork.md](14-registro-cowork.md).

**Reflexión de co-work** (⏳ propuesta: la revisa la desarrolladora):

> Sin IA, lo que más hubiera demorado son las pruebas y la seguridad: más de 2.900 pruebas automáticas, la revisión de riesgos y el ensayo del despliegue nos hubieran llevado, como mínimo, el triple. Pero la velocidad tuvo un costo: había que desconfiar. El fallo más grave fue silencioso. El anonimizador daba por limpio un texto que todavía tenía un DNI visible, escrito con comas o partido en dos líneas. No había ningún error en pantalla, y ese dato llegaba al modelo. Se corrigió para que, ante la duda, el sistema frene y pida una revisión. También aprendimos a no creerle a la primera medición: con pocas preguntas la IA parecía no equivocarse nunca, y al ampliar la prueba aparecieron los errores. La IA escribió gran parte del código; decidir qué era aceptable siguió siendo nuestro trabajo.

## 7. Reflexión sobre la IA local
**1. Qué componentes de la nube se reemplazaron.** Un diseño habitual usaría un modelo comercial para redactar y otro servicio para los vectores. En AIMA las dos tareas corren en Ollama, en el mismo servidor. La Primera Entrega estimó unos 7,7 millones de tokens de entrada y 1,3 millones de salida por mes: con modelos locales no hay costo por uso, aunque sí de equipo, energía y mantenimiento.

**2. Qué aporta al negocio.** Las consultas pueden traer diagnósticos y datos de afiliados, protegidos por la Ley 25.326. Que no salgan de la red es lo que hace viable el proyecto. Además, el servicio sigue funcionando sin internet y no depende de los precios de un proveedor.

**3. Qué cambió en la forma de trabajar.** Elegir un modelo pasó a ser una decisión de ingeniería que se mide:
- **Memoria:** el de 3B ocupa 2,4 GB y el de 7B, 5,5 GB, más 1,2 GB del modelo de vectores. Con 8 GB para Docker, el de 7B entra justo.
- **Arranque en frío:** la primera respuesta tarda entre 40 y 97 segundos, así que un servicio precarga los modelos.
- **Velocidad en CPU:** 7,9 tokens por segundo con 3B y 3,6 con 7B.
- **Carga sobre el equipo:** la inferencia en CPU es una carga sostenida. La PC de desarrollo se apagó tres veces en un día; la causa no está confirmada. Hubo que limitar los hilos de la IA y revisar el equipo.
- **Tamaño del pedido:** se usan 3 fragmentos en lugar de 4 y respuestas de hasta 120 tokens, porque cada uno suma espera.

**4. Qué límites tiene y cómo se mitigan.**
- **Velocidad:** no se cumple la meta de 10 segundos sin placa de video. El registro de consultas no espera a la IA y el operador siempre puede resolver a mano.
- **Calidad:** el modelo de 3B no cita de forma confiable. Cambiar las instrucciones no alcanzó, y sí el modelo de 7B, a costa de cuadruplicar la espera.
- **Respuestas convincentes y equivocadas:** ante "¿cuánto tiempo tengo para usar una autorización aprobada?", el de 7B contestó con el plazo que tiene Auditoría para responderla, citando un documento real y con 83 % de confianza. La validación de citas no puede detectarlo, así que la revisión humana es parte del diseño.
- **Concurrencia:** en CPU, varias sugerencias a la vez se frenan entre sí. No se midió con varios operadores.

**Evidencia del modelo en ejecución:** [`evidencias/ollama.txt`](evidencias/ollama.txt) y [`evidencias/verificar-ollama.txt`](evidencias/verificar-ollama.txt). ⏳ Captura de pantalla de `ollama ps`.

## 8. Matriz de evaluación
| Criterio | Peso | Dónde está |
|---|---|---|
| App funcionando y enlaces | 30 % | Acceso directo y sección 3. ⏳ URL y repositorio público |
| Arquitectura y stack justificado | 20 % | Secciones 1 y 2 |
| UX/UI, Nielsen y usuarios | 20 % | Sección 4. ⏳ Prueba con un usuario real |
| Reflexión sobre IA local | 20 % | Sección 7 |
| Ciberseguridad OWASP | 10 % | Sección 5 |

## Conclusión y próximos pasos
AIMA muestra que se puede asistir a una mesa de ayuda de salud sin enviar datos a la nube, siempre que el modelo tenga un papel acotado. Lo que debe ser exacto lo resuelve el código; el modelo redacta y una persona decide.

Próximos pasos:
1. Piloto con operadores, para medir tiempo por consulta y derivaciones.
2. Servidor con placa de video, para acercarse a los 10 segundos.
3. Detectar respuestas que citan un dato real pero no contestan la pregunta.
4. OCR, administración de catálogos e integración con el login institucional.

---
## ⏳ Lo que falta completar
| Falta | Quién | Cuándo |
|---|---|---|
| Publicar y completar "Datos de la publicación" y las URL de "Acceso directo" | El equipo | Al instalar en el servidor |
| Repositorio público: el 12/12, sin iniciar sesión, la dirección daba error 404 | El equipo | Antes de entregar |
| Capturas del servidor, incluida `ollama ps` | El equipo | Al instalar en el servidor |
| Prueba con un usuario real (15 minutos) | Desarrolladora | Con la aplicación publicada |
| Revisar la reflexión de la sección 6 | Desarrolladora | Antes de entregar |
| Video, de hasta 3 minutos | Desarrolladora y orquestador | Con la aplicación publicada |
| Nombres de los integrantes y contraseña de prueba, solo en el Word | Desarrolladora | Antes de entregar |
