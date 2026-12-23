import { lazy, Suspense } from "react";
import { createBrowserRouter, Navigate, RouterProvider } from "react-router-dom";

import { AppShell } from "./components/AppShell";
import { AuthProvider } from "./lib/auth";

const DesignLanguage = lazy(() => import("./pages/DesignLanguage"));
const RunsPage = lazy(() => import("./pages/RunsPage"));
const RunDetailPage = lazy(() => import("./pages/RunDetailPage"));

const router = createBrowserRouter([
  {
    path: "/",
    element: (
      <AuthProvider>
        <AppShell />
      </AuthProvider>
    ),
    children: [
      { index: true, element: <Navigate to="/runs" replace /> },
      { path: "runs", element: <RunsPage /> },
      { path: "runs/:runId", element: <RunDetailPage /> },
    ],
  },
  {
    path: "/__design",
    element: (
      <Suspense fallback={null}>
        <DesignLanguage />
      </Suspense>
    ),
  },
  {
    path: "*",
    element: <Navigate to="/runs" replace />,
  },
]);

export function App() {
  return <RouterProvider router={router} />;
}
