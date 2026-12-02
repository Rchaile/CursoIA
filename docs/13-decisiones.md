# 13 · Registro de decisiones (ADR)

Formato: contexto → decisión → consecuencias. Agregar una entrada cada vez que se cambie algo del diseño.

## ADR-001 · Monolito modular en Python/FastAPI
- **Contexto:** un solo módulo piloto, una desarrolladora en la Etapa 1, librerías de IA nativas de Python. El equipo de la autora trabaja en Laravel/PHP.
- **Decisión:** FastAPI con módulos internos y contratos explícitos, como recomienda el relevamiento. Se descarta Laravel para esta etapa para no operar dos runtimes (PHP + Python para OCR/Presidio/IA).
- **Consecuencias:** curva de aprendizaje en Python; a cambio, un solo despliegue y Swagger automático. Los contratos internos permiten extraer módulos a servicios más adelante.

## ADR-002 · Despliegue de la entrega en un VPS único con Docker Compose
- **Contexto:** la cátedra exige app en vivo; la infraestructura institucional (Linux + Windows Server) no está disponible para el curso.
- **Decisión:** todo en un VPS Linux: PostgreSQL+pgvector, Ollama, backend, worker y reverse proxy (Caddy por HTTPS automático) en contenedores. Login institucional reemplazado por `login-mock` con el mismo contrato.
- **Consecuencias:** desvío respecto del diseño de producción (PostgreSQL en Windows Server, Apache como proxy). La migración solo cambia variables de entorno y el proxy; el código no cambia.

## ADR-003 · Modelo chico y timeout parametrizable en VPS sin GPU
- **Contexto:** RNF-06 pide ≤ 10 s y la Primera Entrega fija 8,5 s de timeout asumiendo GPU de 24 GB. Un VPS sin GPU es varias veces más lento.
- **Decisión:** `qwen2.5:3b-instruct` cuantizado; `IA_TIMEOUT_S` configurable (medir y fijar en el VPS); k=3–4 fragmentos; prompt compacto.
- **Consecuencias:** menor calidad de redacción; se documenta la latencia medida como hallazgo de la reflexión de IA local. Con GPU se vuelve a 8B–14B y 8,5 s.

## ADR-004 · Confianza calculada fuera del modelo
- **Decisión:** la confianza combina similitud de recuperación, cobertura de citas y citas inválidas. No se le pide al LLM que se autoevalúe.
- **Consecuencias:** inmune a "poné confianza alta" (prompt injection, CP-12); requiere calibrar pesos con el set de evaluación.

## ADR-005 · Cola de trabajos en PostgreSQL
- **Decisión:** tabla `trabajos` con `FOR UPDATE SKIP LOCKED`; sin Redis/RabbitMQ.
- **Consecuencias:** encolado transaccional con la acción (aprobación + indexación). Suficiente para el volumen del piloto.

## ADR-006 · Alcance reducido del MVP para el 6/12
- **Decisión:** ver tabla "Alcance del MVP" en `01-vision-alcance.md`. Diferidos: exportaciones, retención, Signed URLs, ClamAV, ABM de catálogos, cifrado en reposo.
- **Consecuencias:** se declaran como pendientes en la entrega; el diseño ya los contempla.

## ADR-007 · Ollama en contenedor Docker (no instalación nativa)
- **Contexto:** Ollama puede instalarse nativo (servicio systemd) o como contenedor.
- **Decisión:** contenedor `ollama/ollama` dentro del mismo Compose, con volumen persistente para los modelos, servicio `ollama-init` que los descarga y override `docker-compose.gpu.yml` para la GPU institucional.
- **Consecuencias:** mismo entorno en desarrollo, VPS y servidor institucional (coherente con la Primera Entrega: "contenedores Docker/Podman aislados"); el backend lo alcanza como `http://ollama:11434` sin exponer el puerto; pasar a vLLM es cambiar la imagen y `OLLAMA_URL`. En una PC con poca RAM se admite Ollama nativo solo para desarrollo (`OLLAMA_URL=http://host.docker.internal:11434`).

## Pendientes de definir con la institución
- Catálogo inicial de tipos y categorías (se usa uno propuesto).
- Contrato real de la API del login.
- Política de retención (validar con legales).
- Formato real del número de afiliado (para el reconocedor).
