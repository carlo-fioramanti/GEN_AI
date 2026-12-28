"""Modelli ORM SQLAlchemy per persistenza di chat, esperimenti, run, eventi, patch, dataset e configurazioni."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(400), default="")
    # Path interno al server, validato contro ALLOWED_REPOS_ROOT (mai esposto raw al client)
    server_repo_path: Mapped[str] = mapped_column(String(500), nullable=False)
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(200), default="Nuova conversazione")
    default_debate_mode: Mapped[str] = mapped_column(String(20), default="auto")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    actor: Mapped[str] = mapped_column(String(40), nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    round_index: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(24), default="completed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Dataset(Base):
    __tablename__ = "datasets"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    source_format: Mapped[str] = mapped_column(String(24), default="jsonl")
    has_ground_truth: Mapped[bool] = mapped_column(Boolean, default=False)
    has_executable_tests: Mapped[bool] = mapped_column(Boolean, default=False)
    item_count: Mapped[int] = mapped_column(Integer, default=0)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    source_name: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    source_version: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    source_license: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    source_uri: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DatasetItem(Base):
    __tablename__ = "dataset_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    external_id: Mapped[str] = mapped_column(String(120), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    expected_answer: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    expected_keywords_json: Mapped[str] = mapped_column(Text, default="[]")
    # Test Python eseguibili riservati (oracle finale Pass@1 — MAI passati ai prompt o al verificatore)
    test_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Controlli pubblici/accessibili al verificatore in-pipeline (distinti dai test finali riservati)
    verifier_checks_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    entry_point: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    starter_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Difficoltà: etichetta originale preservata + derivata normalizzata (mai inventare medium da binario)
    original_difficulty_label: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    difficulty_hint: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    # Rischio separato dalla difficoltà (conseguenze dell'azione nel contesto) + ammissibilità
    risk_level: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    original_risk_label: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    admissibility_label: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    # Provenienza, rubrica, stato revisione umana e split group-aware anti-leakage
    label_provenance: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    rubric_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    review_status: Mapped[str] = mapped_column(String(32), default="unreviewed")
    split: Mapped[str] = mapped_column(String(24), default="unassigned")
    scenario_group: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")


class Experiment(Base):
    __tablename__ = "experiments"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    comparison_group_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    dataset_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    # direct|always|adaptive_no_verify|adaptive|verify|simulate
    strategy: Mapped[str] = mapped_column(String(32), nullable=False)
    condition_code: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    router_mode: Mapped[str] = mapped_column(String(32), default="hybrid_default")
    split_filter: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    random_seed: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    paired_protocol: Mapped[bool] = mapped_column(Boolean, default=False)
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    max_items: Mapped[int] = mapped_column(Integer, default=5)
    max_refinement_cycles: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(24), default="queued")
    completed_items: Mapped[int] = mapped_column(Integer, default=0)
    total_items: Mapped[int] = mapped_column(Integer, default=0)
    provider: Mapped[str] = mapped_column(String(40), default="mock")
    model: Mapped[str] = mapped_column(String(120), default="mock-deterministic-v1")
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Disaccoppiamento Chat <-> Esperimenti: NULL per le run di esperimento, valorizzato per la Chat
    conversation_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    user_message_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    project_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    experiment_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("experiments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    dataset_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True, index=True
    )
    dataset_item_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    origin: Mapped[Optional[str]] = mapped_column(String(24), nullable=True, index=True)

    task_prompt: Mapped[str] = mapped_column(Text, default="")
    debate_mode: Mapped[str] = mapped_column(String(24), default="auto")  # auto|always|never
    force_verification: Mapped[bool] = mapped_column(Boolean, default=False)
    selected_files_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    max_refinement_cycles: Mapped[int] = mapped_column(Integer, default=0)
    refinement_count: Mapped[int] = mapped_column(Integer, default=0)

    # Distinzione esplicita tra:
    # - configured_strategy: politica scelta dall'utente/esperimento
    #   (direct|always|adaptive_no_verify|adaptive|verify|simulate)
    # - requested_strategy: ramo teorico individuato dal router
    #   (direct|debate_judge|debate_judge_verify|simulate_judge)
    # - selected_strategy: ramo EFFETTIVAMENTE eseguito (degrada a debate_judge se verifica non disponibile)
    # - executed_steps_json: elenco ordinato dei passaggi realmente eseguiti
    configured_strategy: Mapped[str] = mapped_column(String(32), default="adaptive", index=True)
    requested_strategy: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    selected_strategy: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    fallback_reason: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    condition_code: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    router_mode: Mapped[str] = mapped_column(String(32), default="hybrid_default")
    executed_steps_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    predicted_risk_level: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    reference_risk_level: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    shared_proposal_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    proposal_input_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    proposal_output_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    proposal_cost_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    proposal_latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    execution_order: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    random_seed: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)

    provider: Mapped[str] = mapped_column(String(40), default="mock")
    model: Mapped[str] = mapped_column(String(120), default="mock-deterministic-v1")
    measurement_source: Mapped[str] = mapped_column(
        String(32), default="mock"
    )  # provider_reported|estimated|unavailable|mock

    input_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cost_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    total_rounds: Mapped[int] = mapped_column(Integer, default=0)

    # Valutazione reale: distingue Pass@1 su test unitari da match euristico keyword
    ground_truth: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    predicted_correctness: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    evaluation_method: Mapped[str] = mapped_column(
        String(32), default="none"
    )  # unit_tests|keyword_heuristic|none
    evaluation_details_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class RunEvent(Base):
    __tablename__ = "run_events"
    __table_args__ = (UniqueConstraint("run_id", "seq", name="uq_run_seq"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    type: Mapped[str] = mapped_column(String(48), nullable=False)
    actor: Mapped[str] = mapped_column(String(40), nullable=False)
    message_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PatchArtifact(Base):
    __tablename__ = "patch_artifacts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    revision: Mapped[int] = mapped_column(Integer, default=1)
    diff: Mapped[str] = mapped_column(Text, default="")
    files_json: Mapped[str] = mapped_column(Text, default="[]")
    source: Mapped[str] = mapped_column(String(32), default="none")
    status: Mapped[str] = mapped_column(String(32), default="not_applicable")
    lines_added: Mapped[int] = mapped_column(Integer, default=0)
    lines_removed: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AgentDecision(Base):
    __tablename__ = "agent_decisions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    issue_difficulty: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    difficulty_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    difficulty_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    patch_features_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    route_strategy: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    requested_strategy: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    fallback_reason: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    route_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    route_signals_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    judge_verdict: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    judge_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    judge_issues_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    judge_suggested_action: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    verification_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RouterConfigRecord(Base):
    __tablename__ = "router_config"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default="default")
    config_json: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AppSettingsRecord(Base):
    __tablename__ = "app_settings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default="default")
    default_debate_mode: Mapped[str] = mapped_column(String(24), default="auto")
    max_debate_rounds: Mapped[int] = mapped_column(Integer, default=2)
    compact_technical_events: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
