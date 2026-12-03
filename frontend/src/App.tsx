import { createBrowserRouter, RouterProvider } from "react-router";
import { Layout } from "./components/Layout";
import { Aprobaciones } from "./pages/Aprobaciones";
import { Auditoria } from "./pages/Auditoria";
import { Bandeja } from "./pages/Bandeja";
import { DetalleConsulta } from "./pages/DetalleConsulta";
import { Documentos } from "./pages/Documentos";
import { Ingreso } from "./pages/Ingreso";
import { Inicio } from "./pages/Inicio";
import { NoEncontrada } from "./pages/NoEncontrada";
import { NuevaConsulta } from "./pages/NuevaConsulta";
import { Tablero } from "./pages/Tablero";

/**
 * Rutas de las pantallas de docs/08-ux-pantallas.md.
 * 1b (bandeja vacía), 3b (sin sugerencia), 4 (diálogo resolver/derivar) y 5 (confirmaciones)
 * son estados/diálogos dentro de 1 y 3, no rutas propias.
 * El backend controla el acceso; el router solo dibuja.
 */
const router = createBrowserRouter([
  { path: "/ingreso", element: <Ingreso /> },
  {
    path: "/",
    element: <Layout />,
    children: [
      { index: true, element: <Inicio /> },
      { path: "consultas", element: <Bandeja /> },
      { path: "consultas/nueva", element: <NuevaConsulta /> },
      { path: "consultas/:id", element: <DetalleConsulta /> },
      { path: "aprobaciones", element: <Aprobaciones /> },
      { path: "documentos", element: <Documentos /> },
      { path: "tablero", element: <Tablero /> },
      { path: "auditoria", element: <Auditoria /> },
      { path: "*", element: <NoEncontrada /> },
    ],
  },
]);

export function App() {
  return <RouterProvider router={router} />;
}
