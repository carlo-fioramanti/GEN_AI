import type {
  AgentInfoOut,
  AppSettingsOut,
  ConversationOut,
  DatasetDetailOut,
  DatasetOut,
  DebateDetailResponse,
  DebateMode,
  ExperimentDetailOut,
  ExperimentOut,
  ExperimentStrategy,
  HealthResponse,
  MetricsByStrategyResponse,
  MetricsSummaryResponse,
  PatchArtifactOut,
  ProjectOut,
  ReplayResponse,
  RouterConfigResponse,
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
    body: { content: string; debate_mode: DebateMode; force_verification?: boolean }
  ) =>
    request<SendMessageResponse>(`/api/conversations/${conversationId}/messages`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  // Runs, Patch, Debate, Replay
  listRuns: (limit = 40) => request<RunSummaryOut[]>(`/api/runs?limit=${limit}`),
  getRun: (runId: string) => request<RunSummaryOut>(`/api/runs/${runId}`),
  cancelRun: (runId: string) =>
    request<{ run_id: string; status: string; cancelled: boolean }>(`/api/runs/${runId}/cancel`, {
      method: "POST",
    }),
  getRunPatch: (runId: string) => request<PatchArtifactOut>(`/api/runs/${runId}/patch`),
  getRunDebate: (runId: string) => request<DebateDetailResponse>(`/api/runs/${runId}/debate`),
  getRunReplay: (runId: string) => request<ReplayResponse>(`/api/runs/${runId}/replay`),

  // Metrics
  getMetricsSummary: (params: { dataset_id?: string; strategy?: string; days?: number }) => {
    const qs = new URLSearchParams();
    if (params.dataset_id && params.dataset_id !== "all") qs.set("dataset_id", params.dataset_id);
    if (params.strategy && params.strategy !== "all") qs.set("strategy", params.strategy);
    if (params.days && params.days > 0) qs.set("days", String(params.days));
    const q = qs.toString();
    return request<MetricsSummaryResponse>(`/api/metrics/summary${q ? `?${q}` : ""}`);
  },
  getMetricsByStrategy: (params: { dataset_id?: string; strategy?: string; days?: number }) => {
    const qs = new URLSearchParams();
    if (params.dataset_id && params.dataset_id !== "all") qs.set("dataset_id", params.dataset_id);
    if (params.strategy && params.strategy !== "all") qs.set("strategy", params.strategy);
    if (params.days && params.days > 0) qs.set("days", String(params.days));
    const q = qs.toString();
    return request<MetricsByStrategyResponse>(`/api/metrics/by-strategy${q ? `?${q}` : ""}`);
  },

  // Datasets
  listDatasets: () => request<DatasetOut[]>("/api/datasets"),
  getDataset: (id: string) => request<DatasetDetailOut>(`/api/datasets/${id}`),
  importDataset: (body: {
    name: string;
    description: string;
    format: "json" | "jsonl";
    raw_content: string;
  }) =>
    request<DatasetDetailOut>("/api/datasets", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  createDemoDataset: () =>
    request<DatasetDetailOut>("/api/datasets/demo", { method: "POST" }),
  deleteDataset: (id: string) =>
    request<void>(`/api/datasets/${id}`, { method: "DELETE" }),

  // Experiments
  listExperiments: () => request<ExperimentOut[]>("/api/experiments"),
  getExperiment: (id: string) => request<ExperimentDetailOut>(`/api/experiments/${id}`),
  createExperiment: (body: {
    name: string;
    dataset_id: string;
    strategy: ExperimentStrategy;
    max_items: number;
  }) =>
    request<ExperimentOut>("/api/experiments", {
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
  "judge_decision",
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
