import { createBrowserRouter, RouterProvider } from "react-router";
import { rutas } from "./rutas";
import { ProveedorSesion } from "./sesion/ProveedorSesion";

const router = createBrowserRouter(rutas);

export function App() {
  return (
    <ProveedorSesion>
      <RouterProvider router={router} />
    </ProveedorSesion>
  );
}
