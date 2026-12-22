"""Servizio per l'esecuzione controllata di esperimenti batch su dataset importati."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal
from app.models import Conversation, Dataset, DatasetItem, Experiment, Message, Run
from app.providers import get_llm_provider
from app.schemas import ExperimentCreateRequest, ExperimentDetailOut, ExperimentOut, RunSummaryOut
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


class ExperimentRunner:
    """Gestisce l'esecuzione asincrona e l'annullamento dei batch di esperimenti."""

    def __init__(self) -> None:
        self._tasks: Dict[str, asyncio.Task[None]] = {}
        self._cancel_flags: Dict[str, asyncio.Event] = {}

    def start_experiment(self, db: Session, req: ExperimentCreateRequest) -> ExperimentOut:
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
            name=req.name.strip(),
            dataset_id=dataset.id,
            strategy=req.strategy,
            max_items=limit,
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
                exp_name = exp.name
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
                    conv_id = f"conv_{uuid.uuid4().hex[:10]}"
                    msg_id = f"msg_{uuid.uuid4().hex[:12]}"
                    run_id = f"run_{uuid.uuid4().hex[:12]}"

                    conv = Conversation(
                        id=conv_id,
                        project_id=None,
                        title=f"[{exp_name}] {item.external_id}",
                        default_debate_mode=debate_mode,
                    )
                    db.add(conv)
                    db.add(
                        Message(
                            id=msg_id,
                            conversation_id=conv_id,
                            run_id=run_id,
                            actor="user",
                            display_name="Tu",
                            text=item.prompt,
                            status="completed",
                        )
                    )
                    db.add(
                        Run(
                            id=run_id,
                            conversation_id=conv_id,
                            user_message_id=msg_id,
                            project_id=None,
                            experiment_id=exp_id,
                            dataset_id=dataset_id,
                            dataset_item_id=item.id,
                            task_prompt=item.prompt,
                            debate_mode=debate_mode,
                            force_verification=force_verify,
                            status="queued",
                            provider=provider.name,
                            model=provider.model_for_role("coding_agent"),
                            measurement_source="mock" if provider.is_demo else "provider_reported",
                            ground_truth=item.expected_answer,
                        )
                    )
                    db.commit()

                await event_bus.emit(
                    conv_id,
                    run_id,
                    "user_message",
                    "user",
                    {"message_id": msg_id, "text": item.prompt, "display_name": "Tu"},
                    message_id=msg_id,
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
        selected_strategy=run.selected_strategy,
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
        error=run.error,
        started_at=run.started_at,
        ended_at=run.ended_at,
    )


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

    real_costs = [r.cost_usd for r in runs if r.measurement_source != "mock" and r.cost_usd is not None]
    total_cost = round(sum(real_costs), 6) if real_costs else None
    cost_source = "provider_reported" if real_costs else ("mock" if exp.provider == "mock" else "unavailable")

    return ExperimentOut(
        id=exp.id,
        name=exp.name,
        dataset_id=exp.dataset_id,
        dataset_name=ds.name if ds else None,
        strategy=exp.strategy,
        max_items=exp.max_items,
        status=exp.status,
        completed_items=exp.completed_items,
        total_items=exp.total_items,
        provider=exp.provider,
        model=exp.model,
        accuracy=accuracy,
        evaluated_items=len(eval_runs),
        avg_latency_ms=avg_latency,
        total_cost_usd=total_cost,
        cost_source=cost_source,
        error=exp.error,
        created_at=exp.created_at,
        ended_at=exp.ended_at,
    )


def list_experiments(db: Session) -> List[ExperimentOut]:
    rows = db.execute(select(Experiment).order_by(Experiment.created_at.desc())).scalars().all()
    return [build_experiment_out(db, r) for r in rows]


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
