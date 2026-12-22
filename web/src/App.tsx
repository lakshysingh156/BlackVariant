import { createBrowserRouter, RouterProvider } from "react-router-dom";
import { lazy, Suspense } from "react";

const DesignLanguage = lazy(() => import("./pages/DesignLanguage"));

const router = createBrowserRouter([
  {
    path: "/",
    element: (
      <Suspense fallback={null}>
        <DesignLanguage />
      </Suspense>
    ),
  },
  {
    path: "/__design",
    element: (
      <Suspense fallback={null}>
        <DesignLanguage />
      </Suspense>
    ),
  },
]);

export function App() {
  return <RouterProvider router={router} />;
}
