import { lazy, Suspense } from "react";
import { createBrowserRouter, Navigate, RouterProvider } from "react-router-dom";

import { AppShell } from "./components/AppShell";
import { AuthProvider } from "./lib/auth";

const ComparePage = lazy(() => import("./pages/ComparePage"));
const DesignLanguage = lazy(() => import("./pages/DesignLanguage"));
const OverviewPage = lazy(() => import("./pages/OverviewPage"));
const RunsPage = lazy(() => import("./pages/RunsPage"));
const RunDetailPage = lazy(() => import("./pages/RunDetailPage"));
const ScenariosPage = lazy(() => import("./pages/ScenariosPage"));
const ScenarioEditorPage = lazy(() => import("./pages/ScenarioEditorPage"));
const ScenarioTrendsPage = lazy(() => import("./pages/ScenarioTrendsPage"));
const SettingsPage = lazy(() => import("./pages/SettingsPage"));
const TrendsPage = lazy(() => import("./pages/TrendsPage"));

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
      { path: "overview", element: <OverviewPage /> },
      { path: "runs", element: <RunsPage /> },
      { path: "runs/:runId", element: <RunDetailPage /> },
      { path: "runs/:runId/scenarios/:scenarioId", element: <ComparePage /> },
      { path: "scenarios", element: <ScenariosPage /> },
      { path: "scenarios/new", element: <ScenarioEditorPage /> },
      { path: "scenarios/:scenarioId", element: <ScenarioEditorPage /> },
      { path: "scenarios/:scenarioId/trends", element: <ScenarioTrendsPage /> },
      { path: "trends", element: <TrendsPage /> },
      { path: "settings", element: <SettingsPage /> },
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
