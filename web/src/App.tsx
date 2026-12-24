import { lazy, Suspense } from "react";
import { createBrowserRouter, Navigate, RouterProvider, useLocation } from "react-router-dom";

import { LandingPage } from "./pages/LandingPage";

const AuthenticatedApp = lazy(() => import("./components/AuthenticatedApp"));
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

function RouteGate() {
  const { pathname } = useLocation();

  if (pathname === "/") {
    return <LandingPage />;
  }

  return (
    <Suspense fallback={<div role="status">Loading console…</div>}>
      <AuthenticatedApp />
    </Suspense>
  );
}

const router = createBrowserRouter([
  {
    path: "/",
    element: <RouteGate />,
    children: [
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
      { path: "login", element: null },
      { path: "signup", element: null },
      { path: "*", element: <Navigate to="/runs" replace /> },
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
