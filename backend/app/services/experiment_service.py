"""Servizio di prima classe per Esperimenti batch e Confronti multi-strategia (A/B/C/D/E + D_oracle).

Garanzie strutturali e metodologiche:
- Disaccoppiamento Chat <-> Esperimenti: ogni run batch ha `origin="experiment"`,
  `conversation_id=None`, `user_message_id=None`.
- Isolamento di annullamento per singolo `experiment_id` (fermare un batch non tocca
  la Chat né altri esperimenti attivi).
- Gestione trasparente dei batch falliti: traccia `succeeded_items`, `failed_items`,
  `cancelled_items`; marca l'esperimento `failed` se tutti i task falliscono e riporta
  esplicitamente `error` in caso di fallimenti parziali o totali.
- Supporto per protocollo appaiato (`paired_protocol=True`): genera UNA sola proposta
  iniziale per task/replica, congela la decisione del router per C e D, randomizza
  l'ordine delle condizioni con `random_seed` registrato e separa il costo comune
  della proposta dalle stime end-to-end.
"""

from __future__ import annotations

import asyncio
import json
import random
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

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
from app.services.orchestrator import FrozenTaskProposal, orchestrator
from app.services.origin_utils import classify_run_origin, is_mock_provider
from app.services.repo_service import resolve_authorized_repo_path


STRATEGY_TO_CONDITION_CODE = {
    "direct": "A",
    "always": "B",
    "adaptive_no_verify": "C",
    "adaptive": "D",
    "simulate": "E",
    "verify": "verify_all",
}


def strategy_to_condition_code(strategy: str, router_mode: str = "hybrid_default") -> str:
    if strategy == "adaptive" and router_mode == "oracle":
        return "D_oracle"
    return STRATEGY_TO_CONDITION_CODE.get(strategy, strategy)


def _strategy_to_mode_and_verify(strategy: str) -> Tuple[str, bool]:
    """Mappa la strategia configurata nella coppia `(debate_mode, force_verification)`.

    Semantica esatta verificata da test:
    - `direct` (A): `("never", False)` — risposta diretta, nessun dibattito né verifica.
    - `always` (B): `("always", False)` — dibattito + giudice sempre, ESCLUDE la verifica.
    - `adaptive_no_verify` (C): `("auto", False)` — stesso router di D, ma `allow_verification=False` in orchestrator.
    - `adaptive` (D): `("auto", False)` — router adattivo con verifica solo su ramo alto.
    - `simulate` (E): `("auto", False)` — simulazione conseguenze senza dibattito (`condition_mode="simulate"`).
    - `verify` (`verify_all`): `("always", True)` — forza dibattito + verifica su TUTTI i task.
    """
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
        elif r.selected_strategy == "simulate_judge":
            dist.simulate_judge += 1
        if r.fallback_reason == "verification_unavailable":
            dist.verification_fallbacks += 1
    return dist


def _percentile(values: List[float], q: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 1)
    rank = (q / 100.0) * (len(ordered) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(ordered) - 1)
    frac = rank - lo
    return round(ordered[lo] + frac * (ordered[hi] - ordered[lo]), 1)


def _select_dataset_items(
    db: Session,
    dataset_id: str,
    split_filter: Optional[str],
    max_items: int,
) -> List[DatasetItem]:
    settings = get_settings()
    stmt = (
        select(DatasetItem)
        .where(DatasetItem.dataset_id == dataset_id)
        .order_by(DatasetItem.external_id.asc())
    )
    if split_filter and split_filter != "all":
        stmt = stmt.where(DatasetItem.split == split_filter)
    items = db.execute(stmt).scalars().all()
    if not items:
        if split_filter and split_filter != "all":
            raise ValueError(f"Il dataset selezionato non contiene task nello split '{split_filter}'.")
        raise ValueError("Il dataset selezionato non contiene task.")
    limit = min(max_items, settings.max_experiment_batch_items, len(items))
    return items[:limit]


class ExperimentRunner:
    """Gestisce l'esecuzione asincrona isolata e l'annullamento per ID di esperimenti e confronti."""

    def __init__(self) -> None:
        self._tasks: Dict[str, asyncio.Task[None]] = {}
        self._cancel_flags: Dict[str, asyncio.Event] = {}
        self._current_run_ids: Dict[str, str] = {}

    def _create_experiment_record(
        self,
        db: Session,
        *,
        name: str,
        dataset_id: str,
        project_id: Optional[str],
        strategy: str,
        router_mode: str,
        split_filter: Optional[str],
        total_items: int,
        max_refinement_cycles: int,
        comparison_group_id: Optional[str],
        paired_protocol: bool,
        random_seed: Optional[int],
    ) -> Experiment:
        settings = get_settings()
        provider = get_llm_provider(settings)
        exp_id = f"exp_{uuid.uuid4().hex[:10]}"
        cond_code = strategy_to_condition_code(strategy, router_mode)
        config_snapshot = {
            "provider": provider.name,
            "is_demo_provider": provider.is_demo,
            "models_by_role": {
                role: provider.model_for_role(role)
                for role in (
                    "coding_agent",
                    "difficulty_estimator",
                    "reviewer_a",
                    "reviewer_b",
                    "simulator_agent",
                    "judge",
                )
            },
            "max_debate_rounds": settings.max_debate_rounds,
            "max_refinement_cycles": max_refinement_cycles,
            "sandbox_verification_enabled": settings.enable_sandbox_verification,
            "router_mode": router_mode,
            "split_filter": split_filter or "all",
            "paired_protocol": paired_protocol,
            "random_seed": random_seed,
        }
        exp = Experiment(
            id=exp_id,
            comparison_group_id=comparison_group_id,
            name=name.strip(),
            dataset_id=dataset_id,
            project_id=project_id,
            strategy=strategy,
            condition_code=cond_code,
            router_mode=router_mode,
            split_filter=split_filter or "all",
            random_seed=random_seed,
            paired_protocol=paired_protocol,
            config_json=json.dumps(config_snapshot, ensure_ascii=False),
            max_items=total_items,
            max_refinement_cycles=max_refinement_cycles,
            status="queued",
            completed_items=0,
            total_items=total_items,
            provider=provider.name,
            model=provider.model_for_role("coding_agent"),
        )
        db.add(exp)
        db.commit()
        db.refresh(exp)
        return exp

    def start_experiment(
        self,
        db: Session,
        req: ExperimentCreateRequest,
        comparison_group_id: Optional[str] = None,
    ) -> ExperimentOut:
        dataset = db.get(Dataset, req.dataset_id)
        if dataset is None:
            raise ValueError("Dataset non trovato.")
        if req.project_id:
            resolve_authorized_repo_path(db, req.project_id)

        selected_items = _select_dataset_items(db, dataset.id, req.split_filter, req.max_items)
        exp = self._create_experiment_record(
            db,
            name=req.name,
            dataset_id=dataset.id,
            project_id=req.project_id,
            strategy=req.strategy,
            router_mode=req.router_mode,
            split_filter=req.split_filter,
            total_items=len(selected_items),
            max_refinement_cycles=req.max_refinement_cycles,
            comparison_group_id=comparison_group_id,
            paired_protocol=False,
            random_seed=req.random_seed,
        )

        flag = asyncio.Event()
        self._cancel_flags[exp.id] = flag
        task = asyncio.create_task(self._run_batch(exp.id, [it.id for it in selected_items], flag))
        self._tasks[exp.id] = task
        return build_experiment_out(db, exp)

    def start_comparison(self, db: Session, req: ExperimentCompareRequest) -> ExperimentComparisonOut:
        """Lancia un confronto coordinato di più condizioni sullo stesso dataset (indipendente o appaiato)."""
        dataset = db.get(Dataset, req.dataset_id)
        if dataset is None:
            raise ValueError("Dataset non trovato.")
        if req.project_id:
            resolve_authorized_repo_path(db, req.project_id)

        specs: List[Tuple[str, str]] = []  # (strategy, router_mode)
        for s in req.strategies:
            pair = (str(s), req.router_mode)
            if pair not in specs:
                specs.append(pair)
        if req.include_oracle_control:
            oracle_pair = ("adaptive", "oracle")
            if oracle_pair not in specs:
                specs.append(oracle_pair)
        if len(specs) < 2:
            raise ValueError("Seleziona almeno due strategie/condizioni distinte per un confronto.")

        selected_items = _select_dataset_items(db, dataset.id, req.split_filter, req.max_items)
        group_id = f"cmp_{uuid.uuid4().hex[:10]}"
        seed = req.random_seed if req.random_seed is not None else 42

        if not req.paired_protocol:
            created_exps: List[ExperimentOut] = []
            for strat, r_mode in specs:
                label_suffix = f"{strat} (oracle)" if r_mode == "oracle" else strat
                single_req = ExperimentCreateRequest(
                    name=f"{req.name.strip()} · {label_suffix}",
                    dataset_id=req.dataset_id,
                    project_id=req.project_id,
                    strategy=strat,  # type: ignore[arg-type]
                    router_mode=r_mode,  # type: ignore[arg-type]
                    split_filter=req.split_filter,
                    max_items=len(selected_items),
                    max_refinement_cycles=req.max_refinement_cycles,
                    random_seed=seed,
                )
                created_exps.append(self.start_experiment(db, single_req, comparison_group_id=group_id))
            return ExperimentComparisonOut(
                comparison_group_id=group_id,
                name=req.name.strip(),
                dataset_id=dataset.id,
                dataset_name=dataset.name,
                paired_protocol=False,
                random_seed=seed,
                provider=created_exps[0].provider,
                is_demo_provider=created_exps[0].is_demo_provider,
                created_at=created_exps[0].created_at,
                experiments=created_exps,
            )

        # Protocollo appaiato rigoroso: una sola proposta iniziale per task + router congelato per C e D + ordine randomizzato
        exp_records: List[Experiment] = []
        exp_flags: Dict[str, asyncio.Event] = {}
        for strat, r_mode in specs:
            label_suffix = f"{strat} (oracle)" if r_mode == "oracle" else strat
            exp = self._create_experiment_record(
                db,
                name=f"{req.name.strip()} · {label_suffix}",
                dataset_id=dataset.id,
                project_id=req.project_id,
                strategy=strat,
                router_mode=r_mode,
                split_filter=req.split_filter,
                total_items=len(selected_items),
                max_refinement_cycles=req.max_refinement_cycles,
                comparison_group_id=group_id,
                paired_protocol=True,
                random_seed=seed,
            )
            exp_records.append(exp)
            flag = asyncio.Event()
            exp_flags[exp.id] = flag
            self._cancel_flags[exp.id] = flag

        group_task = asyncio.create_task(
            self._run_paired_comparison(
                group_id=group_id,
                exp_ids=[e.id for e in exp_records],
                item_ids=[it.id for it in selected_items],
                exp_flags=exp_flags,
                base_router_mode=req.router_mode,
                project_id=req.project_id,
                seed=seed,
            )
        )
        self._tasks[group_id] = group_task
        created_outs = [build_experiment_out(db, e) for e in exp_records]
        return ExperimentComparisonOut(
            comparison_group_id=group_id,
            name=req.name.strip(),
            dataset_id=dataset.id,
            dataset_name=dataset.name,
            paired_protocol=True,
            random_seed=seed,
            provider=created_outs[0].provider,
            is_demo_provider=created_outs[0].is_demo_provider,
            created_at=created_outs[0].created_at,
            experiments=created_outs,
        )

    def cancel_experiment(self, exp_id: str) -> bool:
        """Annulla esclusivamente l'esperimento indicato e la sua run corrente (zero impatto su Chat o altri batch)."""
        flag = self._cancel_flags.get(exp_id)
        if flag is not None:
            flag.set()
        current_run_id = self._current_run_ids.get(exp_id)
        if current_run_id:
            orchestrator.cancel_run(current_run_id)
        task = self._tasks.get(exp_id)
        if task is not None and not task.done():
            task.cancel()
            return True
        return flag is not None

    def _finalize_experiment_status(self, exp_id: str, cancelled: bool = False, fatal_error: Optional[str] = None) -> None:
        with SessionLocal() as db:
            exp = db.get(Experiment, exp_id)
            if exp is None:
                return
            runs = db.execute(select(Run).where(Run.experiment_id == exp_id)).scalars().all()
            failed_runs = [r for r in runs if r.status == "failed"]
            succeeded_runs = [r for r in runs if r.status == "completed"]

            if cancelled:
                exp.status = "cancelled"
                if fatal_error:
                    exp.error = fatal_error
            elif fatal_error:
                exp.status = "failed"
                exp.error = fatal_error
            elif runs and len(failed_runs) == len(runs):
                first_err = next((r.error for r in failed_runs if r.error), "Errore esecuzione")
                exp.status = "failed"
                exp.error = f"Batch fallito ({len(failed_runs)}/{len(runs)} task in errore): {first_err}"
            else:
                exp.status = "completed"
                if failed_runs:
                    first_err = next((r.error for r in failed_runs if r.error), "Errore esecuzione")
                    exp.error = (
                        f"Completato con {len(failed_runs)}/{len(runs)} task falliti "
                        f"({len(succeeded_runs)} completati): {first_err}"
                    )
            exp.ended_at = datetime.now(timezone.utc)
            db.commit()

    async def _execute_single_experiment_item(
        self,
        *,
        exp_id: str,
        dataset_id: str,
        project_id: Optional[str],
        strategy: str,
        router_mode: str,
        max_refinement_cycles: int,
        item_id: str,
        cancel_flag: asyncio.Event,
        frozen_proposal: Optional[FrozenTaskProposal] = None,
        execution_order: Optional[int] = None,
        random_seed: Optional[int] = None,
    ) -> str:
        debate_mode, force_verify = _strategy_to_mode_and_verify(strategy)
        settings = get_settings()
        provider = get_llm_provider(settings)
        cond_code = strategy_to_condition_code(strategy, router_mode)

        with SessionLocal() as db:
            item = db.get(DatasetItem, item_id)
            if item is None:
                return ""
            run_id = f"run_{uuid.uuid4().hex[:12]}"
            db.add(
                Run(
                    id=run_id,
                    origin="experiment",
                    conversation_id=None,
                    user_message_id=None,
                    project_id=project_id,
                    experiment_id=exp_id,
                    dataset_id=dataset_id,
                    dataset_item_id=item.id,
                    task_prompt=item.prompt,
                    debate_mode=debate_mode,
                    force_verification=force_verify,
                    max_refinement_cycles=max_refinement_cycles,
                    configured_strategy=strategy,
                    condition_code=cond_code,
                    router_mode=router_mode,
                    execution_order=execution_order,
                    random_seed=random_seed,
                    status="queued",
                    provider=provider.name,
                    model=provider.model_for_role("coding_agent"),
                    measurement_source="mock" if provider.is_demo else "provider_reported",
                    ground_truth=item.expected_answer,
                )
            )
            db.commit()
            prompt_text = item.prompt
            ext_id = item.external_id

        await event_bus.emit(
            None,
            run_id,
            "user_message",
            "user",
            {"text": prompt_text, "display_name": f"Dataset ({ext_id})"},
            is_demo=provider.is_demo,
        )

        self._current_run_ids[exp_id] = run_id
        try:
            await orchestrator.execute_run_inline(
                run_id,
                cancel_flag=cancel_flag,
                frozen_proposal=frozen_proposal,
            )
        finally:
            if self._current_run_ids.get(exp_id) == run_id:
                self._current_run_ids.pop(exp_id, None)
        return run_id

    async def _run_batch(self, exp_id: str, item_ids: List[str], cancel_flag: asyncio.Event) -> None:
        try:
            with SessionLocal() as db:
                exp = db.get(Experiment, exp_id)
                if exp is None:
                    return
                exp.status = "running"
                strategy = exp.strategy
                dataset_id = exp.dataset_id
                project_id = exp.project_id
                router_mode = exp.router_mode or "hybrid_default"
                max_refinement_cycles = int(exp.max_refinement_cycles or 0)
                seed = exp.random_seed
                db.commit()

            for idx, item_id in enumerate(item_ids, start=1):
                if cancel_flag.is_set():
                    raise asyncio.CancelledError()

                await self._execute_single_experiment_item(
                    exp_id=exp_id,
                    dataset_id=dataset_id,
                    project_id=project_id,
                    strategy=strategy,
                    router_mode=router_mode,
                    max_refinement_cycles=max_refinement_cycles,
                    item_id=item_id,
                    cancel_flag=cancel_flag,
                    execution_order=idx,
                    random_seed=seed,
                )

                with SessionLocal() as db:
                    exp = db.get(Experiment, exp_id)
                    if exp is not None:
                        exp.completed_items = idx
                        db.commit()

            self._finalize_experiment_status(exp_id, cancelled=cancel_flag.is_set())

        except asyncio.CancelledError:
            self._finalize_experiment_status(exp_id, cancelled=True)
        except Exception as exc:
            self._finalize_experiment_status(
                exp_id,
                fatal_error=f"Errore durante il batch: {type(exc).__name__}: {exc}",
            )
        finally:
            self._tasks.pop(exp_id, None)
            self._cancel_flags.pop(exp_id, None)
            self._current_run_ids.pop(exp_id, None)

    async def _run_paired_comparison(
        self,
        *,
        group_id: str,
        exp_ids: List[str],
        item_ids: List[str],
        exp_flags: Dict[str, asyncio.Event],
        base_router_mode: str,
        project_id: Optional[str],
        seed: int,
    ) -> None:
        """Esegue un confronto appaiato congelando proposta iniziale e routing per ogni task."""
        exp_meta: Dict[str, Dict[str, object]] = {}
        try:
            with SessionLocal() as db:
                for eid in exp_ids:
                    exp = db.get(Experiment, eid)
                    if exp is None:
                        continue
                    exp.status = "running"
                    exp_meta[eid] = {
                        "dataset_id": exp.dataset_id,
                        "strategy": exp.strategy,
                        "router_mode": exp.router_mode or "hybrid_default",
                        "max_refinement_cycles": int(exp.max_refinement_cycles or 0),
                    }
                db.commit()

            rng = random.Random(seed)
            for task_idx, item_id in enumerate(item_ids, start=1):
                active_eids = [eid for eid in exp_ids if eid in exp_meta and not exp_flags[eid].is_set()]
                if not active_eids:
                    break

                with SessionLocal() as db:
                    item = db.get(DatasetItem, item_id)
                    if item is None:
                        continue
                    prompt_text = item.prompt

                # 1. Genera UNA SOLA proposta iniziale + routing congelato per questo task
                frozen: Optional[FrozenTaskProposal] = None
                proposal_error: Optional[str] = None
                try:
                    frozen = await orchestrator.generate_frozen_proposal(
                        prompt_text,
                        project_id=project_id,
                        router_mode="rules" if base_router_mode == "rules" else "hybrid_default",
                    )
                except Exception as exc:
                    proposal_error = f"{type(exc).__name__}: {exc}"

                # 2. Randomizza l'ordine delle condizioni per questo task usando il seed registrato
                shuffled_eids = list(active_eids)
                rng.shuffle(shuffled_eids)

                for order_pos, eid in enumerate(shuffled_eids, start=1):
                    flag = exp_flags[eid]
                    if flag.is_set():
                        continue
                    meta = exp_meta[eid]
                    if frozen is None:
                        # Se la proposta iniziale fallisce (es. [simulate_error]), esegui normalmente così registra run failed onestamente
                        await self._execute_single_experiment_item(
                            exp_id=eid,
                            dataset_id=str(meta["dataset_id"]),
                            project_id=project_id,
                            strategy=str(meta["strategy"]),
                            router_mode=str(meta["router_mode"]),
                            max_refinement_cycles=int(meta["max_refinement_cycles"]),
                            item_id=item_id,
                            cancel_flag=flag,
                            frozen_proposal=None,
                            execution_order=order_pos,
                            random_seed=seed,
                        )
                    else:
                        await self._execute_single_experiment_item(
                            exp_id=eid,
                            dataset_id=str(meta["dataset_id"]),
                            project_id=project_id,
                            strategy=str(meta["strategy"]),
                            router_mode=str(meta["router_mode"]),
                            max_refinement_cycles=int(meta["max_refinement_cycles"]),
                            item_id=item_id,
                            cancel_flag=flag,
                            frozen_proposal=frozen,
                            execution_order=order_pos,
                            random_seed=seed,
                        )

                    with SessionLocal() as db:
                        exp = db.get(Experiment, eid)
                        if exp is not None:
                            exp.completed_items = task_idx
                            db.commit()

                _ = proposal_error

            for eid in exp_ids:
                self._finalize_experiment_status(eid, cancelled=exp_flags[eid].is_set())
        except asyncio.CancelledError:
            for eid in exp_ids:
                self._finalize_experiment_status(eid, cancelled=True)
        except Exception as exc:
            err = f"Errore durante il confronto appaiato: {type(exc).__name__}: {exc}"
            for eid in exp_ids:
                self._finalize_experiment_status(eid, fatal_error=err)
        finally:
            self._tasks.pop(group_id, None)
            for eid in exp_ids:
                self._cancel_flags.pop(eid, None)
                self._current_run_ids.pop(eid, None)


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

    executed_steps: List[str] = []
    if run.executed_steps_json:
        try:
            parsed_steps = json.loads(run.executed_steps_json)
            if isinstance(parsed_steps, list):
                executed_steps = [str(s) for s in parsed_steps]
        except json.JSONDecodeError:
            executed_steps = []

    return RunSummaryOut(
        id=run.id,
        origin=classify_run_origin(run),
        is_demo_provider=is_mock_provider(run.provider, run.measurement_source),
        conversation_id=run.conversation_id,
        user_message_id=run.user_message_id,
        project_id=run.project_id,
        experiment_id=run.experiment_id,
        dataset_id=run.dataset_id,
        dataset_item_id=run.dataset_item_id,
        task_prompt=run.task_prompt,
        debate_mode=run.debate_mode,
        force_verification=bool(run.force_verification),
        max_refinement_cycles=int(run.max_refinement_cycles or 0),
        refinement_count=int(run.refinement_count or 0),
        configured_strategy=run.configured_strategy or "adaptive",
        requested_strategy=run.requested_strategy,
        selected_strategy=run.selected_strategy,
        fallback_reason=run.fallback_reason,
        condition_code=run.condition_code,
        router_mode=run.router_mode or "hybrid_default",
        executed_steps=executed_steps,
        predicted_risk_level=run.predicted_risk_level,
        reference_risk_level=run.reference_risk_level,
        shared_proposal_id=run.shared_proposal_id,
        proposal_input_tokens=run.proposal_input_tokens,
        proposal_output_tokens=run.proposal_output_tokens,
        proposal_cost_usd=run.proposal_cost_usd,
        proposal_latency_ms=run.proposal_latency_ms,
        execution_order=run.execution_order,
        random_seed=run.random_seed,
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
    methods = {
        r.evaluation_method
        for r in runs
        if r.predicted_correctness is not None and r.evaluation_method != "none"
    }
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
    succeeded_items = sum(1 for r in runs if r.status == "completed")
    failed_items = sum(1 for r in runs if r.status == "failed")
    cancelled_items = sum(1 for r in runs if r.status == "cancelled")

    accuracy = (
        round((sum(1 for r in eval_runs if r.predicted_correctness) / len(eval_runs)) * 100.0, 1)
        if eval_runs
        else None
    )
    e2e_rate = (
        round(
            (sum(1 for r in runs if r.status == "completed" and r.predicted_correctness is True) / len(runs))
            * 100.0,
            1,
        )
        if runs and eval_runs
        else None
    )

    latencies = [float(r.latency_ms) for r in runs if r.latency_ms is not None]
    avg_latency = round(sum(latencies) / len(latencies), 1) if latencies else None
    median_latency = _percentile(latencies, 50.0)
    p95_latency = _percentile(latencies, 95.0)

    tokens = [
        (r.input_tokens or 0) + (r.output_tokens or 0)
        for r in runs
        if r.input_tokens is not None or r.output_tokens is not None
    ]
    avg_tokens = round(sum(tokens) / len(tokens), 1) if tokens else None

    real_costs = [
        float(r.cost_usd)
        for r in runs
        if not is_mock_provider(r.provider, r.measurement_source) and r.cost_usd is not None
    ]
    total_cost = round(sum(real_costs), 6) if real_costs else None
    demo_flag = is_mock_provider(exp.provider)
    cost_source = "provider_reported" if real_costs else ("mock" if demo_flag else "unavailable")

    return ExperimentOut(
        id=exp.id,
        comparison_group_id=exp.comparison_group_id,
        name=exp.name,
        dataset_id=exp.dataset_id,
        dataset_name=ds.name if ds else None,
        project_id=exp.project_id,
        strategy=exp.strategy,
        condition_code=exp.condition_code or strategy_to_condition_code(exp.strategy, exp.router_mode or "hybrid_default"),
        router_mode=exp.router_mode or "hybrid_default",
        split_filter=exp.split_filter,
        random_seed=exp.random_seed,
        paired_protocol=bool(exp.paired_protocol),
        max_items=exp.max_items,
        max_refinement_cycles=int(exp.max_refinement_cycles or 0),
        status=exp.status,
        completed_items=exp.completed_items,
        succeeded_items=succeeded_items,
        failed_items=failed_items,
        cancelled_items=cancelled_items,
        total_items=exp.total_items,
        provider=exp.provider,
        is_demo_provider=demo_flag,
        model=exp.model,
        accuracy=accuracy,
        end_to_end_success_rate=e2e_rate,
        evaluated_items=len(eval_runs),
        evaluation_method=_aggregate_eval_method(runs),
        avg_latency_ms=avg_latency,
        median_latency_ms=median_latency,
        p95_latency_ms=p95_latency,
        avg_tokens=avg_tokens,
        total_cost_usd=total_cost,
        cost_source=cost_source,
        router_distribution=compute_router_distribution(runs),
        error=exp.error,
        created_at=exp.created_at,
        ended_at=exp.ended_at,
    )


def list_experiments(db: Session, provider_mode: str = "all") -> List[ExperimentOut]:
    rows = db.execute(select(Experiment).order_by(Experiment.created_at.desc())).scalars().all()
    if provider_mode == "real":
        rows = [r for r in rows if not is_mock_provider(r.provider)]
    elif provider_mode == "mock":
        rows = [r for r in rows if is_mock_provider(r.provider)]
    return [build_experiment_out(db, r) for r in rows]


def list_comparisons(db: Session, provider_mode: str = "all") -> List[ExperimentComparisonOut]:
    rows = (
        db.execute(
            select(Experiment)
            .where(Experiment.comparison_group_id.is_not(None))
            .order_by(Experiment.created_at.desc())
        )
        .scalars()
        .all()
    )
    if provider_mode == "real":
        rows = [r for r in rows if not is_mock_provider(r.provider)]
    elif provider_mode == "mock":
        rows = [r for r in rows if is_mock_provider(r.provider)]

    groups: Dict[str, List[Experiment]] = {}
    for exp in rows:
        gid = exp.comparison_group_id
        if gid:
            groups.setdefault(gid, []).append(exp)

    order_map = {
        "A": 0,
        "B": 1,
        "C": 2,
        "D": 3,
        "D_oracle": 4,
        "E": 5,
        "verify_all": 6,
    }
    result: List[ExperimentComparisonOut] = []
    for gid, exps in groups.items():
        exps_sorted = sorted(
            exps,
            key=lambda e: order_map.get(
                e.condition_code or strategy_to_condition_code(e.strategy, e.router_mode or "hybrid_default"),
                99,
            ),
        )
        first = exps_sorted[0]
        ds = db.get(Dataset, first.dataset_id)
        base_name = first.name.split(" · ")[0] if " · " in first.name else first.name
        result.append(
            ExperimentComparisonOut(
                comparison_group_id=gid,
                name=base_name,
                dataset_id=first.dataset_id,
                dataset_name=ds.name if ds else None,
                paired_protocol=bool(first.paired_protocol),
                random_seed=first.random_seed,
                provider=first.provider,
                is_demo_provider=is_mock_provider(first.provider),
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
