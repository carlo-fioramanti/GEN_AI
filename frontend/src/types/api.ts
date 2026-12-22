export type DebateMode = "auto" | "always" | "never";
export type StrategyType = "direct" | "debate_judge" | "debate_judge_verify";
export type ExperimentStrategy = "direct" | "always" | "adaptive" | "verify";

export interface HealthResponse {
  status: string;
  app_name: string;
  version: string;
  provider: string;
  model: string;
  is_demo_mode: boolean;
  sandbox_verification_enabled: boolean;
  max_debate_rounds: number;
}

export interface ProjectOut {
  id: string;
  name: string;
  description: string;
  files_count: number;
  has_tests: boolean;
  allowed: boolean;
}

export interface ConversationOut {
  id: string;
  project_id: string | null;
  project_name: string | null;
  title: string;
  default_debate_mode: DebateMode;
  created_at: string;
  updated_at: string;
  last_strategy: StrategyType | null;
  last_run_status: string | null;
  message_count: number;
}

export interface SendMessageResponse {
  message_id: string;
  run_id: string;
  status: string;
}

export interface RunEventOut {
  id: string;
  conversation_id: string;
  run_id: string;
  seq: number;
  type: string;
  actor: string;
  message_id: string | null;
  timestamp: string;
  payload: Record<string, unknown>;
  is_demo: boolean;
}

export interface RunSummaryOut {
  id: string;
  conversation_id: string;
  user_message_id: string;
  project_id: string | null;
  experiment_id: string | null;
  dataset_id: string | null;
  task_prompt: string;
  debate_mode: DebateMode;
  force_verification: boolean;
  selected_strategy: StrategyType | null;
  status: string;
  provider: string;
  model: string;
  measurement_source: string;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  cost_usd: number | null;
  latency_ms: number | null;
  total_rounds: number;
  ground_truth: string | null;
  predicted_correctness: boolean | null;
  error: string | null;
  started_at: string;
  ended_at: string | null;
}

export interface TimelineResponse {
  conversation: ConversationOut;
  last_seq: number;
  events: RunEventOut[];
  runs: RunSummaryOut[];
}

export interface PatchFileSummary {
  path: string;
  status: string;
  lines_added: number;
  lines_removed: number;
}

export interface PatchArtifactOut {
  id: string;
  run_id: string;
  status: string;
  source: string;
  diff: string;
  files: PatchFileSummary[];
  lines_added: number;
  lines_removed: number;
  created_at: string;
}

export interface DebateRoundMessageOut {
  event_id: string;
  message_id: string | null;
  actor: string;
  display_name: string;
  text: string;
  timestamp: string;
  is_demo: boolean;
}

export interface DebateRoundOut {
  round_index: number;
  title: string;
  status: string;
  participants: string[];
  messages: DebateRoundMessageOut[];
}

export interface JudgeVerdictOut {
  verdict: string;
  summary: string;
  issues: string[];
  suggested_action: string | null;
  timestamp: string | null;
}

export interface VerificationOut {
  status: string;
  command: string | null;
  checks: Record<string, unknown>[];
  reason: string | null;
  output: string | null;
}

export interface DebateDetailResponse {
  run: RunSummaryOut;
  conversation_title: string;
  project_name: string | null;
  issue_difficulty: string | null;
  difficulty_reason: string | null;
  route_strategy: string | null;
  route_reason: string | null;
  route_signals: Record<string, unknown>;
  participants: Array<{ id: string; display_name: string; status: string }>;
  rounds: DebateRoundOut[];
  verification: VerificationOut | null;
  judge_decision: JudgeVerdictOut | null;
  final_response: string | null;
  patch: PatchArtifactOut | null;
}

export interface ReplayResponse {
  run: RunSummaryOut;
  conversation_title: string;
  total_events: number;
  events: RunEventOut[];
}

export interface DatasetOut {
  id: string;
  name: string;
  description: string;
  source_format: string;
  has_ground_truth: boolean;
  item_count: number;
  is_demo: boolean;
  created_at: string;
}

export interface DatasetItemOut {
  id: string;
  external_id: string;
  prompt: string;
  expected_answer: string | null;
  expected_keywords: string[];
  difficulty_hint: string | null;
}

export interface DatasetDetailOut {
  dataset: DatasetOut;
  items: DatasetItemOut[];
}

export interface ExperimentOut {
  id: string;
  name: string;
  dataset_id: string;
  dataset_name: string | null;
  strategy: ExperimentStrategy;
  max_items: number;
  status: string;
  completed_items: number;
  total_items: number;
  provider: string;
  model: string;
  accuracy: number | null;
  evaluated_items: number;
  avg_latency_ms: number | null;
  total_cost_usd: number | null;
  cost_source: string;
  error: string | null;
  created_at: string;
  ended_at: string | null;
}

export interface ExperimentDetailOut {
  experiment: ExperimentOut;
  runs: RunSummaryOut[];
}

export interface MetricsSummaryResponse {
  total_runs: number;
  completed_runs: number;
  failed_runs: number;
  cancelled_runs: number;
  accuracy: number | null;
  accuracy_sample_size: number;
  accuracy_definition: string;
  avg_cost_usd: number | null;
  total_cost_usd: number | null;
  cost_measurement_source: string;
  cost_sample_size: number;
  avg_tokens: number | null;
  tokens_measurement_source: string;
  avg_latency_ms: number | null;
  datasets_count: number;
  dataset_items_count: number;
  recent_experiments: ExperimentOut[];
  recent_runs: RunSummaryOut[];
}

export interface StrategyMetricsRow {
  strategy: string;
  label: string;
  run_count: number;
  completed_count: number;
  completion_rate: number;
  accuracy: number | null;
  accuracy_sample_size: number;
  avg_cost_usd: number | null;
  total_cost_usd: number | null;
  cost_measurement_source: string;
  avg_tokens: number | null;
  avg_latency_ms: number | null;
}

export interface MetricsByStrategyResponse {
  has_ground_truth: boolean;
  metric_unit_note: string;
  strategies: StrategyMetricsRow[];
}

export interface AgentInfoOut {
  id: string;
  display_name: string;
  category: "debate_agent" | "pipeline_component";
  role_summary: string;
  model: string;
  provider: string;
  is_demo: boolean;
  runs_participated: number;
  color_key: string;
}

export interface RouterPolicyConfig {
  large_diff_lines_threshold: number;
  many_files_threshold: number;
  sensitive_path_patterns: string[];
  escalate_unknown_difficulty: boolean;
  escalate_missing_tests_on_medium: boolean;
  enable_second_debate_round: boolean;
}

export interface RouterDecisionLogItem {
  run_id: string;
  conversation_id: string;
  task_prompt: string;
  debate_mode: string;
  issue_difficulty: string | null;
  strategy: string | null;
  reason: string | null;
  signals: Record<string, unknown>;
  timestamp: string;
}

export interface RouterConfigResponse {
  policy: RouterPolicyConfig;
  sandbox_verification_enabled: boolean;
  recent_decisions: RouterDecisionLogItem[];
}

export interface AppSettingsOut {
  provider: string;
  effective_provider: string;
  model: string;
  is_demo_mode: boolean;
  has_api_key_configured: boolean;
  llm_base_url_host: string;
  default_debate_mode: DebateMode;
  max_debate_rounds: number;
  server_max_debate_rounds: number;
  max_run_tokens: number;
  max_run_duration_seconds: number;
  max_run_cost_usd: number;
  enable_sandbox_verification: boolean;
  compact_technical_events: boolean;
  projects: ProjectOut[];
}
