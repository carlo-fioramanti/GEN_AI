export type DebateMode = "auto" | "always" | "never";
export type StrategyType = "direct" | "debate_judge" | "debate_judge_verify";
export type ExperimentStrategy = "direct" | "always" | "adaptive" | "verify";
export type MetricsSourceFilter = "all" | "experiments" | "chat";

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

export interface ProjectFilesOut {
  project_id: string;
  files: string[];
}

export interface ResetDatabaseResponse {
  status: string;
  deleted: Record<string, number>;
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
  conversation_id: string | null;
  run_id: string;
  seq: number;
  type: string;
  actor: string;
  message_id: string | null;
  timestamp: string;
  payload: Record<string, unknown>;
  is_demo: boolean;
}

export interface RouterDistributionOut {
  direct: number;
  debate_judge: number;
  debate_judge_verify: number;
  verification_fallbacks: number;
}

export interface RunSummaryOut {
  id: string;
  conversation_id: string | null;
  user_message_id: string | null;
  project_id: string | null;
  experiment_id: string | null;
  dataset_id: string | null;
  task_prompt: string;
  debate_mode: DebateMode;
  force_verification: boolean;
  max_refinement_cycles: number;
  refinement_count: number;
  configured_strategy: string;
  requested_strategy: StrategyType | null;
  selected_strategy: StrategyType | null;
  fallback_reason: string | null;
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
  evaluation_method: string;
  evaluation_details: Record<string, unknown> | null;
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
  revision: number;
  status: string;
  source: string;
  diff: string;
  files: PatchFileSummary[];
  lines_added: number;
  lines_removed: number;
  created_at: string;
}

export interface RefineRunResponse {
  run_id: string;
  status: string;
  revision: number;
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
  context_label: string;
  conversation_title: string | null;
  experiment_name: string | null;
  project_name: string | null;
  issue_difficulty: string | null;
  difficulty_reason: string | null;
  route_strategy: string | null;
  requested_strategy: string | null;
  fallback_reason: string | null;
  route_reason: string | null;
  route_signals: Record<string, unknown>;
  participants: Array<{ id: string; display_name: string; status: string }>;
  initial_proposal: DebateRoundMessageOut | null;
  refinement_proposal: DebateRoundMessageOut | null;
  rounds: DebateRoundOut[];
  verification: VerificationOut | null;
  judge_decision: JudgeVerdictOut | null;
  final_response: string | null;
  patch: PatchArtifactOut | null;
  patches: PatchArtifactOut[];
  last_event_seq: number;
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
  has_executable_tests: boolean;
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
  test_code: string | null;
  entry_point: string | null;
  starter_code: string | null;
  difficulty_hint: string | null;
}

export interface DatasetDetailOut {
  dataset: DatasetOut;
  items: DatasetItemOut[];
}

export interface ExperimentOut {
  id: string;
  comparison_group_id: string | null;
  name: string;
  dataset_id: string;
  dataset_name: string | null;
  strategy: ExperimentStrategy;
  max_items: number;
  max_refinement_cycles: number;
  status: string;
  completed_items: number;
  total_items: number;
  provider: string;
  model: string;
  accuracy: number | null;
  evaluated_items: number;
  evaluation_method: string;
  avg_latency_ms: number | null;
  avg_tokens: number | null;
  total_cost_usd: number | null;
  cost_source: string;
  router_distribution: RouterDistributionOut;
  error: string | null;
  created_at: string;
  ended_at: string | null;
}

export interface ExperimentDetailOut {
  experiment: ExperimentOut;
  runs: RunSummaryOut[];
}

export interface ExperimentComparisonOut {
  comparison_group_id: string;
  name: string;
  dataset_id: string;
  dataset_name: string | null;
  created_at: string;
  experiments: ExperimentOut[];
}

export interface MetricsSummaryResponse {
  source_filter: MetricsSourceFilter;
  total_runs: number;
  experiment_runs: number;
  chat_runs: number;
  completed_runs: number;
  failed_runs: number;
  cancelled_runs: number;
  accuracy: number | null;
  accuracy_sample_size: number;
  accuracy_method: string;
  unit_tests_accuracy: number | null;
  unit_tests_sample_size: number;
  heuristic_accuracy: number | null;
  heuristic_sample_size: number;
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
  router_distribution: RouterDistributionOut;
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
  evaluation_method: string;
  avg_cost_usd: number | null;
  total_cost_usd: number | null;
  cost_measurement_source: string;
  avg_tokens: number | null;
  avg_latency_ms: number | null;
  router_distribution: RouterDistributionOut;
}

export interface MetricsByStrategyResponse {
  source_filter: MetricsSourceFilter;
  has_ground_truth: boolean;
  accuracy_method: string;
  metric_unit_note: string;
  strategies: StrategyMetricsRow[];
  router_distribution: RouterDistributionOut;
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
  conversation_id: string | null;
  experiment_id: string | null;
  task_prompt: string;
  debate_mode: string;
  configured_strategy: string;
  issue_difficulty: string | null;
  requested_strategy: string | null;
  strategy: string | null;
  fallback_reason: string | null;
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
  custom_pricing_configured: boolean;
  llm_price_input_per_1m: number | null;
  llm_price_output_per_1m: number | null;
  enable_sandbox_verification: boolean;
  sandbox_execution_mode: string;
  sandbox_docker_image: string;
  compact_technical_events: boolean;
  projects: ProjectOut[];
}
