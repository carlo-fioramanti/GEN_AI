"""Schemi Pydantic per request/response REST e SSE di AgentDebate."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


DebateMode = Literal["auto", "always", "never"]
StrategyType = Literal["direct", "debate_judge", "debate_judge_verify"]
ExperimentStrategy = Literal["direct", "always", "adaptive", "verify"]


# --- Health & Projects ---

class HealthResponse(BaseModel):
    status: str
    app_name: str
    version: str
    provider: str
    model: str
    is_demo_mode: bool
    sandbox_verification_enabled: bool
    max_debate_rounds: int


class ProjectOut(BaseModel):
    id: str
    name: str
    description: str
    files_count: int
    has_tests: bool
    allowed: bool = True


# --- Conversations & Messages ---

class ConversationCreate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    project_id: Optional[str] = Field(default=None, max_length=64)
    default_debate_mode: DebateMode = "auto"


class ConversationUpdate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    project_id: Optional[str] = Field(default=None, max_length=64)
    default_debate_mode: Optional[DebateMode] = None


class ConversationOut(BaseModel):
    id: str
    project_id: Optional[str]
    project_name: Optional[str] = None
    title: str
    default_debate_mode: str
    created_at: datetime
    updated_at: datetime
    last_strategy: Optional[str] = None
    last_run_status: Optional[str] = None
    message_count: int = 0


class SendMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=12_000)
    debate_mode: DebateMode = "auto"
    force_verification: bool = False


class SendMessageResponse(BaseModel):
    message_id: str
    run_id: str
    status: str


class RunEventOut(BaseModel):
    id: str
    conversation_id: str
    run_id: str
    seq: int
    type: str
    actor: str
    message_id: Optional[str] = None
    timestamp: datetime
    payload: Dict[str, Any]
    is_demo: bool = False


class MessageOut(BaseModel):
    id: str
    conversation_id: str
    run_id: Optional[str] = None
    actor: str
    display_name: str
    round_index: Optional[int] = None
    text: str
    status: str
    created_at: datetime


class RunSummaryOut(BaseModel):
    id: str
    conversation_id: str
    user_message_id: str
    project_id: Optional[str] = None
    experiment_id: Optional[str] = None
    dataset_id: Optional[str] = None
    task_prompt: str
    debate_mode: str
    force_verification: bool
    selected_strategy: Optional[str] = None
    status: str
    provider: str
    model: str
    measurement_source: str
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    cost_usd: Optional[float] = None
    latency_ms: Optional[int] = None
    total_rounds: int = 0
    ground_truth: Optional[str] = None
    predicted_correctness: Optional[bool] = None
    error: Optional[str] = None
    started_at: datetime
    ended_at: Optional[datetime] = None


class TimelineResponse(BaseModel):
    conversation: ConversationOut
    last_seq: int
    events: List[RunEventOut]
    runs: List[RunSummaryOut]


# --- Patch & Debate & Replay ---

class PatchFileSummary(BaseModel):
    path: str
    status: str
    lines_added: int
    lines_removed: int


class PatchArtifactOut(BaseModel):
    id: str
    run_id: str
    status: str
    source: str
    diff: str
    files: List[PatchFileSummary]
    lines_added: int
    lines_removed: int
    created_at: datetime


class DebateRoundMessageOut(BaseModel):
    event_id: str
    message_id: Optional[str] = None
    actor: str
    display_name: str
    text: str
    timestamp: datetime
    is_demo: bool = False


class DebateRoundOut(BaseModel):
    round_index: int
    title: str
    status: str
    participants: List[str]
    messages: List[DebateRoundMessageOut]


class JudgeVerdictOut(BaseModel):
    verdict: str
    summary: str
    issues: List[str] = Field(default_factory=list)
    suggested_action: Optional[str] = None
    timestamp: Optional[datetime] = None


class VerificationOut(BaseModel):
    status: str
    command: Optional[str] = None
    checks: List[Dict[str, Any]] = Field(default_factory=list)
    reason: Optional[str] = None
    output: Optional[str] = None


class DebateDetailResponse(BaseModel):
    run: RunSummaryOut
    conversation_title: str
    project_name: Optional[str] = None
    issue_difficulty: Optional[str] = None
    difficulty_reason: Optional[str] = None
    route_strategy: Optional[str] = None
    route_reason: Optional[str] = None
    route_signals: Dict[str, Any] = Field(default_factory=dict)
    participants: List[Dict[str, Any]]
    rounds: List[DebateRoundOut]
    verification: Optional[VerificationOut] = None
    judge_decision: Optional[JudgeVerdictOut] = None
    final_response: Optional[str] = None
    patch: Optional[PatchArtifactOut] = None


class ReplayResponse(BaseModel):
    run: RunSummaryOut
    conversation_title: str
    total_events: int
    events: List[RunEventOut]


# --- Datasets ---

class DatasetItemIn(BaseModel):
    id: Optional[str] = None
    prompt: str = Field(..., min_length=1, max_length=8_000)
    expected_answer: Optional[str] = Field(default=None, max_length=4_000)
    expected_keywords: List[str] = Field(default_factory=list)
    difficulty_hint: Optional[str] = None


class DatasetImportRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    description: str = Field(default="", max_length=800)
    format: Literal["json", "jsonl"] = "jsonl"
    raw_content: Optional[str] = None
    items: Optional[List[DatasetItemIn]] = None


class DatasetOut(BaseModel):
    id: str
    name: str
    description: str
    source_format: str
    has_ground_truth: bool
    item_count: int
    is_demo: bool
    created_at: datetime


class DatasetItemOut(BaseModel):
    id: str
    external_id: str
    prompt: str
    expected_answer: Optional[str] = None
    expected_keywords: List[str] = Field(default_factory=list)
    difficulty_hint: Optional[str] = None


class DatasetDetailOut(BaseModel):
    dataset: DatasetOut
    items: List[DatasetItemOut]


# --- Experiments ---

class ExperimentCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=180)
    dataset_id: str
    strategy: ExperimentStrategy = "adaptive"
    max_items: int = Field(default=5, ge=1, le=25)


class ExperimentOut(BaseModel):
    id: str
    name: str
    dataset_id: str
    dataset_name: Optional[str] = None
    strategy: str
    max_items: int
    status: str
    completed_items: int
    total_items: int
    provider: str
    model: str
    accuracy: Optional[float] = None
    evaluated_items: int = 0
    avg_latency_ms: Optional[float] = None
    total_cost_usd: Optional[float] = None
    cost_source: str = "mock"
    error: Optional[str] = None
    created_at: datetime
    ended_at: Optional[datetime] = None


class ExperimentDetailOut(BaseModel):
    experiment: ExperimentOut
    runs: List[RunSummaryOut]


# --- Metrics ---

class MetricsSummaryResponse(BaseModel):
    total_runs: int
    completed_runs: int
    failed_runs: int
    cancelled_runs: int
    accuracy: Optional[float] = None
    accuracy_sample_size: int = 0
    accuracy_definition: str
    avg_cost_usd: Optional[float] = None
    total_cost_usd: Optional[float] = None
    cost_measurement_source: str
    cost_sample_size: int = 0
    avg_tokens: Optional[float] = None
    tokens_measurement_source: str
    avg_latency_ms: Optional[float] = None
    datasets_count: int
    dataset_items_count: int
    recent_experiments: List[ExperimentOut]
    recent_runs: List[RunSummaryOut]


class StrategyMetricsRow(BaseModel):
    strategy: str
    label: str
    run_count: int
    completed_count: int
    completion_rate: float
    accuracy: Optional[float] = None
    accuracy_sample_size: int = 0
    avg_cost_usd: Optional[float] = None
    total_cost_usd: Optional[float] = None
    cost_measurement_source: str
    avg_tokens: Optional[float] = None
    avg_latency_ms: Optional[float] = None


class MetricsByStrategyResponse(BaseModel):
    has_ground_truth: bool
    metric_unit_note: str
    strategies: List[StrategyMetricsRow]


# --- Agents, Router Config & Settings ---

class AgentInfoOut(BaseModel):
    id: str
    display_name: str
    category: Literal["debate_agent", "pipeline_component"]
    role_summary: str
    model: str
    provider: str
    is_demo: bool
    runs_participated: int
    color_key: str


class RouterPolicyConfig(BaseModel):
    large_diff_lines_threshold: int = Field(default=40, ge=5, le=2000)
    many_files_threshold: int = Field(default=3, ge=1, le=50)
    sensitive_path_patterns: List[str] = Field(default_factory=list)
    escalate_unknown_difficulty: bool = True
    escalate_missing_tests_on_medium: bool = True
    enable_second_debate_round: bool = True


class RouterDecisionLogItem(BaseModel):
    run_id: str
    conversation_id: str
    task_prompt: str
    debate_mode: str
    issue_difficulty: Optional[str] = None
    strategy: Optional[str] = None
    reason: Optional[str] = None
    signals: Dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime


class RouterConfigResponse(BaseModel):
    policy: RouterPolicyConfig
    sandbox_verification_enabled: bool
    recent_decisions: List[RouterDecisionLogItem]


class AppSettingsOut(BaseModel):
    provider: str
    effective_provider: str
    model: str
    is_demo_mode: bool
    has_api_key_configured: bool
    llm_base_url_host: str
    default_debate_mode: DebateMode
    max_debate_rounds: int
    server_max_debate_rounds: int
    max_run_tokens: int
    max_run_duration_seconds: int
    max_run_cost_usd: float
    enable_sandbox_verification: bool
    compact_technical_events: bool
    projects: List[ProjectOut]


class AppSettingsUpdate(BaseModel):
    default_debate_mode: Optional[DebateMode] = None
    max_debate_rounds: Optional[int] = Field(default=None, ge=1, le=5)
    compact_technical_events: Optional[bool] = None
