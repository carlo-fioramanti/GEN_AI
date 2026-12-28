"""Servizio di prima classe per Esperimenti batch e Confronti multi-strategia su dataset.

Disaccoppiamento pulito dalla Chat:
- Le run di esperimento hanno `conversation_id = None` e `user_message_id = None`:
  NON vengono mai create conversazioni fittizie né inquinata la cronologia della Chat.
- Ogni run preserva `configured_strategy = exp.strategy`, distinto dalla scelta effettiva
  del router (`selected_strategy`), per aggregazioni metriche rigorose.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal
from app.models import Dataset, DatasetItem, Experiment, Run
from app.providers import get_llm_provider
from app.schemas import (
    ExperimentCompareRequest,
    ExperimentComparisonOut,
    ExperimentCreateRequest,
    ExperimentDetailOut,
    ExperimentOut,
    RouterDistributionOut,
    RunSummaryOut,
)
from app.services.event_bus import event_bus
from app.services.orchestrator import orchestrator


def _strategy_to_mode_and_verify(strategy: str) -> tuple[str, bool]:
    if strategy == "direct":
        return "never", False
    if strategy == "always":
        return "always", False
    if strategy == "verify":
        return "always", True
    return "auto", False


def compute_router_distribution(runs: List[Run]) -> RouterDistributionOut:
    dist = RouterDistributionOut()
    for r in runs:
        if r.selected_strategy == "direct":
            dist.direct += 1
        elif r.selected_strategy == "debate_judge":
            dist.debate_judge += 1
        elif r.selected_strategy == "debate_judge_verify":
            dist.debate_judge_verify += 1
        if r.fallback_reason == "verification_unavailable":
            dist.verification_fallbacks += 1
    return dist


class ExperimentRunner:
    """Gestisce l'esecuzione asincrona e l'annullamento di esperimenti singoli e confronti multi-strategia."""

    def __init__(self) -> None:
        self._tasks: Dict[str, asyncio.Task[None]] = {}
        self._cancel_flags: Dict[str, asyncio.Event] = {}

    def start_experiment(
        self,
        db: Session,
        req: ExperimentCreateRequest,
        comparison_group_id: Optional[str] = None,
    ) -> ExperimentOut:
        settings = get_settings()
        provider = get_llm_provider(settings)
        dataset = db.get(Dataset, req.dataset_id)
        if dataset is None:
            raise ValueError("Dataset non trovato.")

        items = (
            db.execute(
                select(DatasetItem)
                .where(DatasetItem.dataset_id == dataset.id)
                .order_by(DatasetItem.external_id.asc())
            )
            .scalars()
            .all()
        )
        if not items:
            raise ValueError("Il dataset selezionato non contiene task.")

        limit = min(req.max_items, settings.max_experiment_batch_items, len(items))
        exp_id = f"exp_{uuid.uuid4().hex[:10]}"
        exp = Experiment(
            id=exp_id,
            comparison_group_id=comparison_group_id,
            name=req.name.strip(),
            dataset_id=dataset.id,
            strategy=req.strategy,
            max_items=limit,
            max_refinement_cycles=req.max_refinement_cycles,
            status="queued",
            completed_items=0,
            total_items=limit,
            provider=provider.name,
            model=provider.model_for_role("coding_agent"),
        )
        db.add(exp)
        db.commit()
        db.refresh(exp)

        flag = asyncio.Event()
        self._cancel_flags[exp_id] = flag
        task = asyncio.create_task(self._run_batch(exp_id, [it.id for it in items[:limit]], flag))
        self._tasks[exp_id] = task
        return build_experiment_out(db, exp)

    def start_comparison(self, db: Session, req: ExperimentCompareRequest) -> ExperimentComparisonOut:
        """Lancia un confronto coordinato di più strategie sullo stesso dataset e sugli stessi N task."""
        dataset = db.get(Dataset, req.dataset_id)
        if dataset is None:
            raise ValueError("Dataset non trovato.")

        unique_strategies: List[str] = []
        for s in req.strategies:
            if s not in unique_strategies:
                unique_strategies.append(s)
        if len(unique_strategies) < 2:
            raise ValueError("Seleziona almeno due strategie distinte per un confronto.")

        group_id = f"cmp_{uuid.uuid4().hex[:10]}"
        created_exps: List[ExperimentOut] = []
        for strat in unique_strategies:
            single_req = ExperimentCreateRequest(
                name=f"{req.name.strip()} · {strat}",
                dataset_id=req.dataset_id,
                strategy=strat,  # type: ignore[arg-type]
                max_items=req.max_items,
                max_refinement_cycles=req.max_refinement_cycles,
            )
            created_exps.append(self.start_experiment(db, single_req, comparison_group_id=group_id))

        return ExperimentComparisonOut(
            comparison_group_id=group_id,
            name=req.name.strip(),
            dataset_id=dataset.id,
            dataset_name=dataset.name,
            created_at=created_exps[0].created_at,
            experiments=created_exps,
        )

    def cancel_experiment(self, exp_id: str) -> bool:
        flag = self._cancel_flags.get(exp_id)
        if flag is not None:
            flag.set()
        task = self._tasks.get(exp_id)
        if task is not None and not task.done():
            task.cancel()
            return True
        return flag is not None

    async def _run_batch(self, exp_id: str, item_ids: List[str], cancel_flag: asyncio.Event) -> None:
        try:
            with SessionLocal() as db:
                exp = db.get(Experiment, exp_id)
                if exp is None:
                    return
                exp.status = "running"
                strategy = exp.strategy
                dataset_id = exp.dataset_id
                max_refinement_cycles = int(exp.max_refinement_cycles or 0)
                db.commit()

            debate_mode, force_verify = _strategy_to_mode_and_verify(strategy)
            settings = get_settings()
            provider = get_llm_provider(settings)

            for idx, item_id in enumerate(item_ids, start=1):
                if cancel_flag.is_set():
                    raise asyncio.CancelledError()

                with SessionLocal() as db:
                    item = db.get(DatasetItem, item_id)
                    if item is None:
                        continue
                    run_id = f"run_{uuid.uuid4().hex[:12]}"

                    # Run standalone di esperimento: nessuna Conversation fittizia!
                    db.add(
                        Run(
                            id=run_id,
                            conversation_id=None,
                            user_message_id=None,
                            project_id=None,
                            experiment_id=exp_id,
                            dataset_id=dataset_id,
                            dataset_item_id=item.id,
                            task_prompt=item.prompt,
                            debate_mode=debate_mode,
                            force_verification=force_verify,
                            max_refinement_cycles=max_refinement_cycles,
                            configured_strategy=strategy,
                            status="queued",
                            provider=provider.name,
                            model=provider.model_for_role("coding_agent"),
                            measurement_source="mock" if provider.is_demo else "provider_reported",
                            ground_truth=item.expected_answer,
                        )
                    )
                    db.commit()

                await event_bus.emit(
                    None,
                    run_id,
                    "user_message",
                    "user",
                    {"text": item.prompt, "display_name": f"Dataset ({item.external_id})"},
                    is_demo=provider.is_demo,
                )

                await orchestrator.execute_run_inline(run_id, cancel_flag=cancel_flag)

                with SessionLocal() as db:
                    exp = db.get(Experiment, exp_id)
                    if exp is not None:
                        exp.completed_items = idx
                        db.commit()

            with SessionLocal() as db:
                exp = db.get(Experiment, exp_id)
                if exp is not None:
                    exp.status = "completed"
                    exp.ended_at = datetime.now(timezone.utc)
                    db.commit()

        except asyncio.CancelledError:
            with SessionLocal() as db:
                exp = db.get(Experiment, exp_id)
                if exp is not None:
                    exp.status = "cancelled"
                    exp.ended_at = datetime.now(timezone.utc)
                    db.commit()
        except Exception as exc:
            with SessionLocal() as db:
                exp = db.get(Experiment, exp_id)
                if exp is not None:
                    exp.status = "failed"
                    exp.error = f"Errore durante il batch: {type(exc).__name__}"
                    exp.ended_at = datetime.now(timezone.utc)
                    db.commit()
        finally:
            self._tasks.pop(exp_id, None)
            self._cancel_flags.pop(exp_id, None)


def run_to_summary(run: Run) -> RunSummaryOut:
    total_tokens = (
        (run.input_tokens or 0) + (run.output_tokens or 0)
        if run.input_tokens is not None or run.output_tokens is not None
        else None
    )
    eval_details = None
    if run.evaluation_details_json:
        try:
            eval_details = json.loads(run.evaluation_details_json)
        except json.JSONDecodeError:
            eval_details = None

    return RunSummaryOut(
        id=run.id,
        conversation_id=run.conversation_id,
        user_message_id=run.user_message_id,
        project_id=run.project_id,
        experiment_id=run.experiment_id,
        dataset_id=run.dataset_id,
        task_prompt=run.task_prompt,
        debate_mode=run.debate_mode,
        force_verification=bool(run.force_verification),
        max_refinement_cycles=int(run.max_refinement_cycles or 0),
        refinement_count=int(run.refinement_count or 0),
        configured_strategy=run.configured_strategy or "adaptive",
        requested_strategy=run.requested_strategy,
        selected_strategy=run.selected_strategy,
        fallback_reason=run.fallback_reason,
        status=run.status,
        provider=run.provider,
        model=run.model,
        measurement_source=run.measurement_source,
        input_tokens=run.input_tokens,
        output_tokens=run.output_tokens,
        total_tokens=total_tokens,
        cost_usd=run.cost_usd,
        latency_ms=run.latency_ms,
        total_rounds=run.total_rounds,
        ground_truth=run.ground_truth,
        predicted_correctness=run.predicted_correctness,
        evaluation_method=run.evaluation_method or "none",
        evaluation_details=eval_details,
        error=run.error,
        started_at=run.started_at,
        ended_at=run.ended_at,
    )


def _aggregate_eval_method(runs: List[Run]) -> str:
    methods = {r.evaluation_method for r in runs if r.predicted_correctness is not None and r.evaluation_method != "none"}
    if not methods:
        return "none"
    if len(methods) == 1:
        return next(iter(methods))
    return "mixed"


def build_experiment_out(db: Session, exp: Experiment) -> ExperimentOut:
    ds = db.get(Dataset, exp.dataset_id)
    runs = (
        db.execute(select(Run).where(Run.experiment_id == exp.id).order_by(Run.started_at.asc()))
        .scalars()
        .all()
    )
    eval_runs = [r for r in runs if r.predicted_correctness is not None]
    accuracy = (
        round((sum(1 for r in eval_runs if r.predicted_correctness) / len(eval_runs)) * 100.0, 1)
        if eval_runs
        else None
    )
    latencies = [r.latency_ms for r in runs if r.latency_ms is not None]
    avg_latency = round(sum(latencies) / len(latencies), 1) if latencies else None

    tokens = [
        (r.input_tokens or 0) + (r.output_tokens or 0)
        for r in runs
        if r.input_tokens is not None or r.output_tokens is not None
    ]
    avg_tokens = round(sum(tokens) / len(tokens), 1) if tokens else None

    real_costs = [r.cost_usd for r in runs if r.measurement_source != "mock" and r.cost_usd is not None]
    total_cost = round(sum(real_costs), 6) if real_costs else None
    cost_source = "provider_reported" if real_costs else ("mock" if exp.provider == "mock" else "unavailable")

    return ExperimentOut(
        id=exp.id,
        comparison_group_id=exp.comparison_group_id,
        name=exp.name,
        dataset_id=exp.dataset_id,
        dataset_name=ds.name if ds else None,
        strategy=exp.strategy,
        max_items=exp.max_items,
        max_refinement_cycles=int(exp.max_refinement_cycles or 0),
        status=exp.status,
        completed_items=exp.completed_items,
        total_items=exp.total_items,
        provider=exp.provider,
        model=exp.model,
        accuracy=accuracy,
        evaluated_items=len(eval_runs),
        evaluation_method=_aggregate_eval_method(runs),
        avg_latency_ms=avg_latency,
        avg_tokens=avg_tokens,
        total_cost_usd=total_cost,
        cost_source=cost_source,
        router_distribution=compute_router_distribution(runs),
        error=exp.error,
        created_at=exp.created_at,
        ended_at=exp.ended_at,
    )


def list_experiments(db: Session) -> List[ExperimentOut]:
    rows = db.execute(select(Experiment).order_by(Experiment.created_at.desc())).scalars().all()
    return [build_experiment_out(db, r) for r in rows]


def list_comparisons(db: Session) -> List[ExperimentComparisonOut]:
    rows = (
        db.execute(
            select(Experiment)
            .where(Experiment.comparison_group_id.is_not(None))
            .order_by(Experiment.created_at.desc())
        )
        .scalars()
        .all()
    )
    groups: Dict[str, List[Experiment]] = {}
    for exp in rows:
        gid = exp.comparison_group_id
        if gid:
            groups.setdefault(gid, []).append(exp)

    order_map = {"direct": 0, "always": 1, "adaptive": 2, "verify": 3}
    result: List[ExperimentComparisonOut] = []
    for gid, exps in groups.items():
        exps_sorted = sorted(exps, key=lambda e: order_map.get(e.strategy, 99))
        first = exps_sorted[0]
        ds = db.get(Dataset, first.dataset_id)
        base_name = first.name.split(" · ")[0] if " · " in first.name else first.name
        result.append(
            ExperimentComparisonOut(
                comparison_group_id=gid,
                name=base_name,
                dataset_id=first.dataset_id,
                dataset_name=ds.name if ds else None,
                created_at=first.created_at,
                experiments=[build_experiment_out(db, e) for e in exps_sorted],
            )
        )
    return result


def get_experiment_detail(db: Session, exp_id: str) -> Optional[ExperimentDetailOut]:
    exp = db.get(Experiment, exp_id)
    if exp is None:
        return None
    runs = (
        db.execute(select(Run).where(Run.experiment_id == exp.id).order_by(Run.started_at.asc()))
        .scalars()
        .all()
    )
    return ExperimentDetailOut(
        experiment=build_experiment_out(db, exp),
        runs=[run_to_summary(r) for r in runs],
    )


experiment_runner = ExperimentRunner()
