# AIMA · Frontend

React 18 + TypeScript (estricto) + Vite + React Router. Sin UI kits ni recursos externos (CSP `default-src 'self'`).

## Requisitos
Node 20 LTS recomendado (funciona con Node ≥ 18.15; algunas dependencias de desarrollo avisan `EBADENGINE` en 18.15).

## Comandos
```bash
npm ci              # instala exactamente lo de package-lock.json
npm run dev         # http://localhost:5173 — proxy /api → http://127.0.0.1:8000 (backend local)
npm run build       # typecheck + build a frontend/dist (lo sirve Caddy, ver infra/Caddyfile)
npm run lint        # ESLint: TS, React, hooks, jsx-a11y (strict); prohíbe dangerouslySetInnerHTML
npm run typecheck   # tsc --noEmit
```

## Mocks
Mientras no exista `GET /api/v1/sesion/yo` (T-10), `npm run dev` usa el mock de `src/api/mocks/sesion.ts`.
- Cambiar de perfil: `http://localhost:5173/consultas?perfil=SUPERVISOR` (OPERADOR, SUPERVISOR, REFERENTE, ADMINISTRADOR, AUDITOR).
- Usar el backend real en dev: `VITE_USAR_MOCKS=false npm run dev`.
El build de producción nunca usa mocks.

## Estructura
- `src/api/` — cliente `fetch` tipado (`client.ts`: `/api/v1`, `credentials: "include"`, `X-Requested-With`, errores de docs/05 → mensaje en español), tipos y mocks.
- `src/components/` — `Layout` (cabecera, menú por perfil, skip-link, `<main>`), `Estado` (cargando/vacío/error), `Dialogo` (modal accesible), `Pagina`, `TextoPlano`.
- `src/pages/` — una pantalla por archivo, numeradas según docs/08.
- `src/sesion/` — contexto de sesión y catálogo del menú.

## Reglas
- El texto del modelo se muestra con `<TextoPlano>` (nunca `dangerouslySetInnerHTML`).
- Rutas con UUID (`/consultas/:id`); el número de consulta es solo texto visible.
- Ocultar una opción del menú no reemplaza el control de permisos del backend.
