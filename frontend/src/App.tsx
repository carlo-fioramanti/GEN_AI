import React, { useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { api } from "./api/client";
import { AgentsPage } from "./pages/AgentsPage";
import { ChatPage } from "./pages/ChatPage";
import { DatasetsPage } from "./pages/DatasetsPage";
import { DebateDetailPage } from "./pages/DebateDetailPage";
import { ExperimentsPage } from "./pages/ExperimentsPage";
import { MetricsDashboardPage } from "./pages/MetricsDashboardPage";
import { ReplayPage } from "./pages/ReplayPage";
import { RouterPage } from "./pages/RouterPage";
import { SettingsPage } from "./pages/SettingsPage";
import type { HealthResponse } from "./types/api";

export const AppRoutes: React.FC<{ health: HealthResponse | null }> = ({ health }) => {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/chat" replace />} />
      <Route path="/chat" element={<ChatPage health={health} />} />
      <Route path="/chat/:conversationId" element={<ChatPage health={health} />} />
      <Route path="/debates/:runId" element={<DebateDetailPage health={health} />} />
      <Route path="/experiments" element={<ExperimentsPage health={health} />} />
      <Route path="/experiments/:experimentId" element={<ExperimentsPage health={health} />} />
      <Route path="/datasets" element={<DatasetsPage health={health} />} />
      <Route path="/metrics" element={<MetricsDashboardPage health={health} />} />
      <Route path="/replay" element={<ReplayPage health={health} />} />
      <Route path="/replay/:runId" element={<ReplayPage health={health} />} />
      <Route path="/agents" element={<AgentsPage health={health} />} />
      <Route path="/router" element={<RouterPage health={health} />} />
      <Route path="/settings" element={<SettingsPage health={health} />} />
      <Route path="*" element={<Navigate to="/chat" replace />} />
    </Routes>
  );
};

export function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);

  useEffect(() => {
    api
      .getHealth()
      .then(setHealth)
      .catch(() => setHealth(null));
  }, []);

  return (
    <BrowserRouter>
      <AppRoutes health={health} />
    </BrowserRouter>
  );
}

export default App;
