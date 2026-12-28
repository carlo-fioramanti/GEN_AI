import type {
  AgentInfoOut,
  AppSettingsOut,
  ConversationOut,
  DatasetDetailOut,
  DatasetDistributionSummary,
  DatasetOut,
  DebateDetailResponse,
  DebateMode,
  ExperimentComparisonOut,
  ExperimentDetailOut,
  ExperimentOut,
  ExperimentStrategy,
  HealthResponse,
  MetricsByStrategyResponse,
  MetricsSourceFilter,
  MetricsSummaryResponse,
  PatchArtifactOut,
  ProjectFilesOut,
  ProjectOut,
  ProviderModeFilter,
  RefineRunResponse,
  ReplayResponse,
  ResetDatabaseResponse,
  RouterConfigResponse,
  RouterModeType,
  RouterPolicyConfig,
  RunEventOut,
  RunSummaryOut,
  SendMessageResponse,
  TimelineResponse,
} from "../types/api";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(apiUrl(path), {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    let detail = `Errore HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") {
        detail = body.detail;
      }
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  getHealth: () => request<HealthResponse>("/api/health"),
  getProjects: () => request<ProjectOut[]>("/api/projects"),
  getProjectFiles: (projectId: string) =>
    request<ProjectFilesOut>(`/api/projects/${projectId}/files`),

  // Conversations
  listConversations: () => request<ConversationOut[]>("/api/conversations"),
  createConversation: (body: {
    title?: string;
    project_id?: string | null;
    default_debate_mode?: DebateMode;
  }) =>
    request<ConversationOut>("/api/conversations", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateConversation: (
    id: string,
    body: { title?: string; project_id?: string | null; default_debate_mode?: DebateMode }
  ) =>
    request<ConversationOut>(`/api/conversations/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deleteConversation: (id: string) =>
    request<void>(`/api/conversations/${id}`, { method: "DELETE" }),
  getTimeline: (conversationId: string, afterSeq = 0) =>
    request<TimelineResponse>(
      `/api/conversations/${conversationId}/timeline?after_seq=${afterSeq}`
    ),
  sendMessage: (
    conversationId: string,
    body: {
      content: string;
      debate_mode: DebateMode;
      force_verification?: boolean;
      selected_files?: string[];
    }
  ) =>
    request<SendMessageResponse>(`/api/conversations/${conversationId}/messages`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  // Runs, Patch, Debate, Replay
  listRuns: (
    limit = 40,
    params?: {
      source?: MetricsSourceFilter;
      provider_mode?: ProviderModeFilter;
      experiment_id?: string;
    }
  ) => {
    const qs = new URLSearchParams({ limit: String(limit) });
    if (params?.source && params.source !== "all") qs.set("source", params.source);
    if (params?.provider_mode && params.provider_mode !== "all") {
      qs.set("provider_mode", params.provider_mode);
    }
    if (params?.experiment_id) qs.set("experiment_id", params.experiment_id);
    return request<RunSummaryOut[]>(`/api/runs?${qs.toString()}`);
  },
  getRun: (runId: string) => request<RunSummaryOut>(`/api/runs/${runId}`),
  cancelRun: (runId: string) =>
    request<{ run_id: string; status: string; cancelled: boolean }>(`/api/runs/${runId}/cancel`, {
      method: "POST",
    }),
  refineRun: (runId: string) =>
    request<RefineRunResponse>(`/api/runs/${runId}/refine`, {
      method: "POST",
    }),
  getRunPatch: (runId: string, revision?: number) =>
    request<PatchArtifactOut>(
      `/api/runs/${runId}/patch${revision ? `?revision=${revision}` : ""}`
    ),
  getRunPatches: (runId: string) => request<PatchArtifactOut[]>(`/api/runs/${runId}/patches`),
  getRunDebate: (runId: string) => request<DebateDetailResponse>(`/api/runs/${runId}/debate`),
  getRunReplay: (runId: string) => request<ReplayResponse>(`/api/runs/${runId}/replay`),

  // Metrics
  getMetricsSummary: (params: {
    source?: MetricsSourceFilter;
    provider_mode?: ProviderModeFilter;
    dataset_id?: string;
    strategy?: string;
    experiment_ids?: string[];
    comparison_group_id?: string;
    days?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params.source) qs.set("source", params.source);
    if (params.provider_mode && params.provider_mode !== "all") {
      qs.set("provider_mode", params.provider_mode);
    }
    if (params.dataset_id && params.dataset_id !== "all") qs.set("dataset_id", params.dataset_id);
    if (params.strategy && params.strategy !== "all") qs.set("strategy", params.strategy);
    if (params.experiment_ids && params.experiment_ids.length > 0) {
      qs.set("experiment_ids", params.experiment_ids.join(","));
    }
    if (params.comparison_group_id && params.comparison_group_id !== "all") {
      qs.set("comparison_group_id", params.comparison_group_id);
    }
    if (params.days && params.days > 0) qs.set("days", String(params.days));
    const q = qs.toString();
    return request<MetricsSummaryResponse>(`/api/metrics/summary${q ? `?${q}` : ""}`);
  },
  getMetricsByStrategy: (params: {
    source?: MetricsSourceFilter;
    provider_mode?: ProviderModeFilter;
    dataset_id?: string;
    strategy?: string;
    experiment_ids?: string[];
    comparison_group_id?: string;
    days?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params.source) qs.set("source", params.source);
    if (params.provider_mode && params.provider_mode !== "all") {
      qs.set("provider_mode", params.provider_mode);
    }
    if (params.dataset_id && params.dataset_id !== "all") qs.set("dataset_id", params.dataset_id);
    if (params.strategy && params.strategy !== "all") qs.set("strategy", params.strategy);
    if (params.experiment_ids && params.experiment_ids.length > 0) {
      qs.set("experiment_ids", params.experiment_ids.join(","));
    }
    if (params.comparison_group_id && params.comparison_group_id !== "all") {
      qs.set("comparison_group_id", params.comparison_group_id);
    }
    if (params.days && params.days > 0) qs.set("days", String(params.days));
    const q = qs.toString();
    return request<MetricsByStrategyResponse>(`/api/metrics/by-strategy${q ? `?${q}` : ""}`);
  },

  // Datasets
  listDatasets: () => request<DatasetOut[]>("/api/datasets"),
  getDataset: (id: string) => request<DatasetDetailOut>(`/api/datasets/${id}`),
  getDatasetSummary: (id: string) =>
    request<DatasetDistributionSummary>(`/api/datasets/${id}/summary`),
  importDataset: (body: {
    name: string;
    description: string;
    format: "json" | "jsonl";
    raw_content: string;
    source_name?: string;
    source_version?: string;
    risk_mapping_policy?: string;
    strict_split_isolation?: boolean;
  }) =>
    request<DatasetDetailOut>("/api/datasets", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  createDemoDataset: () =>
    request<DatasetDetailOut>("/api/datasets/demo", { method: "POST" }),
  deleteDataset: (id: string) =>
    request<void>(`/api/datasets/${id}`, { method: "DELETE" }),

  // Experiments & Comparisons
  listExperiments: (providerMode?: ProviderModeFilter) => {
    const q = providerMode && providerMode !== "all" ? `?provider_mode=${providerMode}` : "";
    return request<ExperimentOut[]>(`/api/experiments${q}`);
  },
  listComparisons: (providerMode?: ProviderModeFilter) => {
    const q = providerMode && providerMode !== "all" ? `?provider_mode=${providerMode}` : "";
    return request<ExperimentComparisonOut[]>(`/api/experiments/comparisons${q}`);
  },
  getComparisonAnalysis: (groupId: string) =>
    request<Record<string, unknown>>(`/api/experiments/comparisons/${groupId}/analysis`),
  getExperiment: (id: string) => request<ExperimentDetailOut>(`/api/experiments/${id}`),
  createExperiment: (body: {
    name: string;
    dataset_id: string;
    project_id?: string | null;
    strategy: ExperimentStrategy;
    router_mode?: RouterModeType;
    split_filter?: "all" | "dev" | "eval" | "test";
    max_items: number;
    max_refinement_cycles?: number;
    random_seed?: number;
  }) =>
    request<ExperimentOut>("/api/experiments", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  compareExperiments: (body: {
    name: string;
    dataset_id: string;
    project_id?: string | null;
    strategies: ExperimentStrategy[];
    router_mode?: RouterModeType;
    include_oracle_control?: boolean;
    split_filter?: "all" | "dev" | "eval" | "test";
    max_items: number;
    max_refinement_cycles?: number;
    paired_protocol?: boolean;
    random_seed?: number;
  }) =>
    request<ExperimentComparisonOut>("/api/experiments/compare", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  cancelExperiment: (id: string) =>
    request<{ experiment_id: string; cancelled: boolean }>(`/api/experiments/${id}/cancel`, {
      method: "POST",
    }),

  // Agents, Router, Settings
  listAgents: () => request<AgentInfoOut[]>("/api/agents"),
  getRouterConfig: () => request<RouterConfigResponse>("/api/router/config"),
  updateRouterConfig: (policy: RouterPolicyConfig) =>
    request<RouterPolicyConfig>("/api/router/config", {
      method: "PUT",
      body: JSON.stringify(policy),
    }),
  getSettings: () => request<AppSettingsOut>("/api/settings"),
  updateSettings: (body: {
    default_debate_mode?: DebateMode;
    max_debate_rounds?: number;
    compact_technical_events?: boolean;
  }) =>
    request<AppSettingsOut>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  resetDatabase: () =>
    request<ResetDatabaseResponse>("/api/settings/reset-database", {
      method: "POST",
      body: JSON.stringify({ confirm: true }),
    }),
};

export const SSE_EVENT_TYPES = [
  "user_message",
  "run_started",
  "agent_started",
  "agent_message_delta",
  "agent_message_completed",
  "difficulty_estimated",
  "patch_proposed",
  "patch_analyzed",
  "route_selected",
  "debate_round_started",
  "debate_round_completed",
  "reviewer_message",
  "verification_started",
  "verification_result",
  "simulation_completed",
  "judge_decision",
  "refinement_started",
  "final_response",
  "run_finished",
  "run_failed",
  "run_cancelled",
] as const;

export function subscribeConversationSSE(
  conversationId: string,
  afterSeq: number,
  handlers: {
    onEvent: (event: RunEventOut) => void;
    onOpen?: () => void;
    onError?: () => void;
  }
): () => void {
  const url = apiUrl(`/api/conversations/${conversationId}/events?after_seq=${afterSeq}`);
  const es = new EventSource(url);

  es.onopen = () => {
    handlers.onOpen?.();
  };

  es.onerror = () => {
    handlers.onError?.();
  };

  const listener = (evt: MessageEvent<string>) => {
    try {
      const parsed = JSON.parse(evt.data) as RunEventOut;
      handlers.onEvent(parsed);
    } catch {
      // Ignora heartbeat o payload malformati
    }
  };

  for (const typeName of SSE_EVENT_TYPES) {
    es.addEventListener(typeName, listener as EventListener);
  }
  es.onmessage = listener;

  return () => {
    for (const typeName of SSE_EVENT_TYPES) {
      es.removeEventListener(typeName, listener as EventListener);
    }
    es.close();
  };
}
