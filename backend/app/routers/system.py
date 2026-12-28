"""API per Agenti, configurazione Router e Impostazioni (senza mai esporre segreti o prompt interni)."""

from __future__ import annotations

import json
from typing import List
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import AGENT_DISPLAY_NAMES, get_settings
from app.database import get_db
from app.models import (
    AgentDecision,
    AppSettingsRecord,
    Conversation,
    Dataset,
    DatasetItem,
    Experiment,
    Message,
    PatchArtifact,
    Run,
    RunEvent,
)
from app.providers import get_llm_provider
from app.schemas import (
    AgentInfoOut,
    AppSettingsOut,
    AppSettingsUpdate,
    ResetDatabaseRequest,
    ResetDatabaseResponse,
    RouterConfigResponse,
    RouterDecisionLogItem,
    RouterPolicyConfig,
)
from app.services.experiment_service import experiment_runner
from app.services.orchestrator import orchestrator
from app.services.origin_utils import classify_run_origin
from app.services.repo_service import list_projects_out, sync_allowed_projects
from app.services.router_service import get_router_policy, save_router_policy

router = APIRouter(prefix="/api", tags=["configuration"])


AGENT_CATALOG = [
    (
        "coding_agent",
        "debate_agent",
        "Analizza la richiesta e il contesto del repository consentito, genera codice e propone patch in workspace isolato.",
        "purple",
    ),
    (
        "reviewer_a",
        "debate_agent",
        "Valuta correttezza algoritmica, aderenza architetturale e best practice in modo indipendente al Round 1.",
        "blue",
    ),
    (
        "reviewer_b",
        "debate_agent",
        "Esamina casi limite, sicurezza, gestione degli errori e copertura di test segnalando criticità concrete.",
        "green",
    ),
    (
        "judge",
        "debate_agent",
        "Sintetizza gli argomenti pubblici del dibattito e l'eventuale verifica tecnica emettendo un verdetto strutturato.",
        "amber",
    ),
    (
        "simulator_agent",
        "debate_agent",
        "Condizione E (P4): predice conseguenze, rischi e possibili fallimenti della proposta senza dibattito né esecuzione.",
        "indigo",
    ),
    (
        "difficulty_estimator",
        "pipeline_component",
        "Stima la complessità della richiesta in parallelo ad Agente Code senza ispezionare la patch.",
        "indigo",
    ),
    (
        "patch_analyzer",
        "pipeline_component",
        "Analizza staticamente gli unified diff (file toccati, linee modificate, test, aree sensibili).",
        "slate",
    ),
    (
        "router",
        "pipeline_component",
        "Funzione Python deterministica e configurabile che seleziona risposta diretta, dibattito o dibattito+verifica.",
        "violet",
    ),
    (
        "verification_tool",
        "pipeline_component",
        "Esegue controlli consentiti (pytest) solo in copia temporanea isolata se autorizzato dal server.",
        "teal",
    ),
]


@router.get("/agents", response_model=List[AgentInfoOut])
def get_agents(db: Session = Depends(get_db)) -> List[AgentInfoOut]:
    settings = get_settings()
    provider = get_llm_provider(settings)

    counts_raw = db.execute(
        select(RunEvent.actor, func.count(func.distinct(RunEvent.run_id))).group_by(RunEvent.actor)
    ).all()
    counts = {actor: int(cnt) for actor, cnt in counts_raw}

    result: List[AgentInfoOut] = []
    for actor_id, category, summary, color_key in AGENT_CATALOG:
        model = (
            provider.model_for_role(actor_id)
            if actor_id
            in {
                "coding_agent",
                "reviewer_a",
                "reviewer_b",
                "judge",
                "simulator_agent",
                "difficulty_estimator",
            }
            else "python-deterministic"
        )
        result.append(
            AgentInfoOut(
                id=actor_id,
                display_name=AGENT_DISPLAY_NAMES.get(actor_id, actor_id),
                category=category,  # type: ignore[arg-type]
                role_summary=summary,
                model=model,
                provider=provider.name if model != "python-deterministic" else "local-engine",
                is_demo=provider.is_demo if model != "python-deterministic" else False,
                runs_participated=counts.get(actor_id, 0),
                color_key=color_key,
            )
        )
    return result


@router.get("/router/config", response_model=RouterConfigResponse)
def get_router_config(db: Session = Depends(get_db)) -> RouterConfigResponse:
    settings = get_settings()
    policy = get_router_policy(db)

    rows = db.execute(
        select(AgentDecision, Run)
        .join(Run, AgentDecision.run_id == Run.id)
        .order_by(AgentDecision.created_at.desc())
        .limit(20)
    ).all()

    decisions: List[RouterDecisionLogItem] = []
    for dec, run in rows:
        try:
            signals = json.loads(dec.route_signals_json or "{}")
        except json.JSONDecodeError:
            signals = {}
        decisions.append(
            RouterDecisionLogItem(
                run_id=run.id,
                origin=classify_run_origin(run),
                conversation_id=run.conversation_id,
                experiment_id=run.experiment_id,
                task_prompt=run.task_prompt[:140],
                debate_mode=run.debate_mode,
                configured_strategy=run.configured_strategy or "adaptive",
                router_mode=run.router_mode or "hybrid_default",
                issue_difficulty=dec.issue_difficulty,
                predicted_risk_level=run.predicted_risk_level or dec.issue_difficulty,
                requested_strategy=dec.requested_strategy or dec.route_strategy,
                strategy=dec.route_strategy,
                fallback_reason=dec.fallback_reason,
                reason=dec.route_reason,
                signals=signals,
                timestamp=dec.created_at,
            )
        )

    return RouterConfigResponse(
        policy=policy,
        sandbox_verification_enabled=settings.enable_sandbox_verification,
        recent_decisions=decisions,
    )


@router.put("/router/config", response_model=RouterPolicyConfig)
def update_router_config(
    payload: RouterPolicyConfig,
    db: Session = Depends(get_db),
) -> RouterPolicyConfig:
    cleaned = RouterPolicyConfig(
        large_diff_lines_threshold=payload.large_diff_lines_threshold,
        many_files_threshold=payload.many_files_threshold,
        sensitive_path_patterns=[p.strip().lower() for p in payload.sensitive_path_patterns if p.strip()][:30],
        escalate_unknown_difficulty=payload.escalate_unknown_difficulty,
        escalate_missing_tests_on_medium=payload.escalate_missing_tests_on_medium,
        enable_second_debate_round=payload.enable_second_debate_round,
    )
    return save_router_policy(db, cleaned)


def _get_or_create_settings_record(db: Session) -> AppSettingsRecord:
    rec = db.get(AppSettingsRecord, "default")
    if rec is None:
        cfg = get_settings()
        rec = AppSettingsRecord(
            id="default",
            default_debate_mode="auto",
            max_debate_rounds=cfg.max_debate_rounds,
            compact_technical_events=False,
        )
        db.add(rec)
        db.commit()
        db.refresh(rec)
    return rec


@router.get("/settings", response_model=AppSettingsOut)
def get_app_settings(db: Session = Depends(get_db)) -> AppSettingsOut:
    cfg = get_settings()
    provider = get_llm_provider(cfg)
    rec = _get_or_create_settings_record(db)
    parsed_host = urlparse(cfg.llm_base_url).netloc or cfg.llm_base_url

    return AppSettingsOut(
        provider=cfg.llm_provider,
        effective_provider=provider.name,
        model=provider.model_for_role("coding_agent"),
        is_demo_mode=provider.is_demo,
        has_api_key_configured=bool(cfg.llm_api_key.strip()),
        llm_base_url_host=parsed_host,
        default_debate_mode=rec.default_debate_mode,  # type: ignore[arg-type]
        max_debate_rounds=min(rec.max_debate_rounds, cfg.max_debate_rounds),
        server_max_debate_rounds=cfg.max_debate_rounds,
        max_run_tokens=cfg.max_run_tokens,
        max_run_duration_seconds=cfg.max_run_duration_seconds,
        max_run_cost_usd=cfg.max_run_cost_usd,
        custom_pricing_configured=(
            cfg.llm_price_input_per_1m is not None and cfg.llm_price_output_per_1m is not None
        ),
        llm_price_input_per_1m=cfg.llm_price_input_per_1m,
        llm_price_output_per_1m=cfg.llm_price_output_per_1m,
        enable_sandbox_verification=cfg.enable_sandbox_verification,
        sandbox_execution_mode=cfg.sandbox_execution_mode,
        sandbox_docker_image=cfg.sandbox_docker_image,
        compact_technical_events=bool(rec.compact_technical_events),
        projects=list_projects_out(db, cfg),
    )


@router.put("/settings", response_model=AppSettingsOut)
def update_app_settings(
    payload: AppSettingsUpdate,
    db: Session = Depends(get_db),
) -> AppSettingsOut:
    cfg = get_settings()
    rec = _get_or_create_settings_record(db)
    if payload.default_debate_mode is not None:
        rec.default_debate_mode = payload.default_debate_mode
    if payload.max_debate_rounds is not None:
        rec.max_debate_rounds = max(1, min(payload.max_debate_rounds, cfg.max_debate_rounds))
    if payload.compact_technical_events is not None:
        rec.compact_technical_events = payload.compact_technical_events
    db.commit()
    return get_app_settings(db)


@router.post("/settings/reset-database", response_model=ResetDatabaseResponse)
def reset_local_database(
    payload: ResetDatabaseRequest,
    db: Session = Depends(get_db),
) -> ResetDatabaseResponse:
    """Ripulisce conversazioni, run, esperimenti e dataset locali preservando impostazioni e progetti allowlistati."""
    if not payload.confirm:
        raise HTTPException(
            status_code=400,
            detail="Conferma esplicita richiesta (`confirm: true`) per eseguire il reset del database locale.",
        )

    # Interrompe eventuali task attivi prima della pulizia
    active_run_ids = db.execute(select(Run.id)).scalars().all()
    for rid in active_run_ids:
        orchestrator.cancel_run(rid)
    active_exp_ids = db.execute(select(Experiment.id)).scalars().all()
    for eid in active_exp_ids:
        experiment_runner.cancel_experiment(eid)

    deleted_counts = {
        "run_events": db.execute(delete(RunEvent)).rowcount or 0,
        "patch_artifacts": db.execute(delete(PatchArtifact)).rowcount or 0,
        "agent_decisions": db.execute(delete(AgentDecision)).rowcount or 0,
        "messages": db.execute(delete(Message)).rowcount or 0,
        "runs": db.execute(delete(Run)).rowcount or 0,
        "experiments": db.execute(delete(Experiment)).rowcount or 0,
        "dataset_items": db.execute(delete(DatasetItem)).rowcount or 0,
        "datasets": db.execute(delete(Dataset)).rowcount or 0,
        "conversations": db.execute(delete(Conversation)).rowcount or 0,
    }
    db.commit()
    sync_allowed_projects(db)
    return ResetDatabaseResponse(status="reset", deleted=deleted_counts)
