# AIMA · Frontend

React 18 + TypeScript (estricto) + Vite + React Router. Sin UI kits ni recursos externos (CSP `default-src 'self'`).

## Requisitos
Node 20 LTS (`engines` y `.nvmrc`). Con Node 18.15 todavía compila y pasan los tests, pero npm avisa `EBADENGINE`.

## Comandos
```bash
npm ci              # instala exactamente lo de package-lock.json
npm run dev         # http://localhost:5173 — proxy /api → http://127.0.0.1:8000 (backend local)
npm run build       # typecheck + build a frontend/dist (lo sirve Caddy, ver infra/Caddyfile)
npm run lint        # ESLint: TS, React, hooks, jsx-a11y (strict); prohíbe dangerouslySetInnerHTML
npm run typecheck   # tsc --noEmit
npm test            # Vitest + Testing Library + axe-core (jsdom)
```

Backend de desarrollo en otro puerto o host: `AIMA_BACKEND_PUERTO=8010 npm run dev` o
`AIMA_BACKEND_URL=http://127.0.0.1:8010 npm run dev` (también en `frontend/.env.local`, que no se commitea).
Si el 5173 está ocupado: `npm run dev -- --port 5174`.

## Mocks
`npm run dev` usa los mocks de `src/api/mocks/` (sesión en memoria: al recargar hay que volver a ingresar).
Contraseña de todos los usuarios del mock: `demo`.
- `operador1`, `supervisor1`, `referente1`, `admin1`, `auditor1` → ingreso OK con el menú de docs/05.
- `nohabilitado1` → 403 `NO_HABILITADO` · `inactivo1` → 403 `USUARIO_INACTIVO`.
- `caido` (cualquier contraseña) → 503 `LOGIN_NO_DISPONIBLE` (banner EX-04).
- Cualquier otro usuario o contraseña → 401 `CREDENCIALES_INVALIDAS`.
- Usar el backend real en dev: `VITE_USAR_MOCKS=false npm run dev`.
El build de producción y los tests nunca usan mocks (los tests simulan `fetch`).

## Sesión
- `ProveedorSesion` pide `GET /sesion/yo` al cargar; la sesión vive solo en memoria (nada en storage).
- Rutas protegidas (`<Layout>`): sin sesión → `/ingreso?volver=<ruta>`; tras el login vuelve ahí
  (solo rutas internas: `sesion/redireccion.ts` rechaza URLs externas, `//`, `\` y esquemas).
- Un 401 en cualquier pedido → "Tu sesión terminó. Volvé a ingresar."; un 503 `LOGIN_NO_DISPONIBLE` → banner EX-04.
- El menú se dibuja con `sesion.menu` del backend.

## Estructura
- `src/api/` — cliente `fetch` tipado (`client.ts`: `/api/v1`, `credentials: "include"`, `X-Requested-With`, errores de docs/05 → mensaje en español), tipos y mocks.
- `src/components/` — `Layout` (cabecera, menú por perfil, skip-link, `<main>`), `Estado` (cargando/vacío/error), `Dialogo` (modal accesible), `Pagina`, `TextoPlano`.
- `src/pages/` — una pantalla por archivo, numeradas según docs/08.
- `src/sesion/` — proveedor y contexto de sesión, redirect seguro y catálogo del menú.
- `src/test/` — setup de Vitest y utilidades (`simularFetch`, `renderApp`).

## Reglas
- El texto del modelo se muestra con `<TextoPlano>` (nunca `dangerouslySetInnerHTML`).
- Rutas con UUID (`/consultas/:id`); el número de consulta es solo texto visible.
- Ocultar una opción del menú no reemplaza el control de permisos del backend.
