"""Calcolo rigoroso e trasparente delle metriche reali dal database SQLite.

Correzioni architetturali chiave:
1. Separazione per dominio (`source = experiments | chat | all`):
   non mescola silenziosamente benchmark su dataset con chat interattive ad-hoc.
2. Bucketing corretto per `configured_strategy` (politica configurata):
   i task di un esperimento `Adaptiva` rimangono TUTTI nel bucket `Adaptiva` anche quando
   il router instrada singoli task a `direct` o `debate_judge`, mentre la distribuzione
   effettiva delle scelte del router viene esposta separatamente in `router_distribution`.
3. Distinzione esplicita tra accuratezza reale su test unitari (`unit_tests`, Pass@1)
   e match euristico (`keyword_heuristic`), con `accuracy=None` senza ground truth.
4. `cost_usd` non somma mai `MockProvider` come spesa reale.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Dataset, DatasetItem, Experiment, Run
from app.schemas import (
    MetricsByStrategyResponse,
    MetricsSummaryResponse,
    StrategyMetricsRow,
)
from app.services.experiment_service import (
    build_experiment_out,
    compute_router_distribution,
    run_to_summary,
)


STRATEGY_BUCKETS = [
    ("direct", "Singolo"),
    ("always", "Always"),
    ("adaptive", "Adaptiva"),
    ("verify", "Verifica"),
]


def resolve_configured_strategy(run: Run) -> str:
    """Restituisce la politica configurata della run (mai sovrascritta dal ramo scelto dal router)."""
    if run.configured_strategy in {"direct", "always", "adaptive", "verify"}:
        return run.configured_strategy
    # Fallback compatibile per eventuali record legacy
    if run.debate_mode == "never":
        return "direct"
    if run.debate_mode == "always" and run.force_verification:
        return "verify"
    if run.debate_mode == "always":
        return "always"
    return "adaptive"


def _filter_runs(
    db: Session,
    source: str = "all",
    dataset_id: Optional[str] = None,
    strategy: Optional[str] = None,
    days: Optional[int] = None,
) -> List[Run]:
    stmt = select(Run).order_by(Run.started_at.desc())

    # Filtro esplicito di dominio: Esperimenti vs Chat interattive
    if source == "experiments":
        stmt = stmt.where(Run.experiment_id.is_not(None))
    elif source == "chat":
        stmt = stmt.where(Run.experiment_id.is_(None))

    if dataset_id and dataset_id != "all":
        if dataset_id == "chat_only":
            stmt = stmt.where(Run.dataset_id.is_(None))
        else:
            stmt = stmt.where(Run.dataset_id == dataset_id)
    if days is not None and days > 0:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        stmt = stmt.where(Run.started_at >= cutoff)

    rows = db.execute(stmt).scalars().all()
    if strategy and strategy != "all":
        rows = [
            r
            for r in rows
            if resolve_configured_strategy(r) == strategy or r.selected_strategy == strategy
        ]
    return rows


def _eval_method_summary(gt_runs: List[Run]) -> str:
    methods = {r.evaluation_method for r in gt_runs if r.evaluation_method and r.evaluation_method != "none"}
    if not methods:
        return "none"
    if len(methods) == 1:
        return next(iter(methods))
    return "mixed"


def get_metrics_summary(
    db: Session,
    source: str = "all",
    dataset_id: Optional[str] = None,
    strategy: Optional[str] = None,
    days: Optional[int] = None,
) -> MetricsSummaryResponse:
    runs = _filter_runs(db, source=source, dataset_id=dataset_id, strategy=strategy, days=days)
    total_runs = len(runs)
    experiment_runs = sum(1 for r in runs if r.experiment_id is not None)
    chat_runs = total_runs - experiment_runs
    completed_runs = sum(1 for r in runs if r.status == "completed")
    failed_runs = sum(1 for r in runs if r.status == "failed")
    cancelled_runs = sum(1 for r in runs if r.status == "cancelled")

    # Accuratezza separata tra Pass@1 (test unitari) e keyword heuristic
    gt_runs = [r for r in runs if r.predicted_correctness is not None]
    unit_runs = [r for r in gt_runs if r.evaluation_method == "unit_tests"]
    heur_runs = [r for r in gt_runs if r.evaluation_method == "keyword_heuristic"]

    accuracy = (
        round((sum(1 for r in gt_runs if r.predicted_correctness) / len(gt_runs)) * 100.0, 1)
        if gt_runs
        else None
    )
    unit_acc = (
        round((sum(1 for r in unit_runs if r.predicted_correctness) / len(unit_runs)) * 100.0, 1)
        if unit_runs
        else None
    )
    heur_acc = (
        round((sum(1 for r in heur_runs if r.predicted_correctness) / len(heur_runs)) * 100.0, 1)
        if heur_runs
        else None
    )
    acc_method = _eval_method_summary(gt_runs)

    # Costo reale: MAI sommare MockProvider come spesa USD
    real_cost_runs = [r for r in runs if r.measurement_source != "mock" and r.cost_usd is not None]
    if real_cost_runs:
        total_cost = round(sum(float(r.cost_usd or 0.0) for r in real_cost_runs), 6)
        avg_cost = round(total_cost / len(real_cost_runs), 6)
        sources = {r.measurement_source for r in real_cost_runs}
        cost_source = "provider_reported" if sources == {"provider_reported"} else "estimated"
    else:
        total_cost = None
        avg_cost = None
        has_mock = any(r.measurement_source == "mock" for r in runs)
        cost_source = "mock" if has_mock else "unavailable"

    token_vals = [
        (r.input_tokens or 0) + (r.output_tokens or 0)
        for r in runs
        if r.input_tokens is not None or r.output_tokens is not None
    ]
    avg_tokens = round(sum(token_vals) / len(token_vals), 1) if token_vals else None
    if not token_vals:
        tokens_source = "unavailable"
    elif all(r.measurement_source == "mock" for r in runs if r.input_tokens is not None):
        tokens_source = "mock"
    elif all(r.measurement_source == "provider_reported" for r in runs if r.input_tokens is not None):
        tokens_source = "provider_reported"
    else:
        tokens_source = "estimated"

    latencies = [r.latency_ms for r in runs if r.latency_ms is not None]
    avg_latency_ms = round(sum(latencies) / len(latencies), 1) if latencies else None

    datasets_count = int(db.execute(select(func.count(Dataset.id))).scalar_one() or 0)
    dataset_items_count = int(db.execute(select(func.count(DatasetItem.id))).scalar_one() or 0)

    exp_stmt = select(Experiment).order_by(Experiment.created_at.desc()).limit(6)
    if dataset_id and dataset_id not in {"all", "chat_only"}:
        exp_stmt = exp_stmt.where(Experiment.dataset_id == dataset_id)
    recent_exps = (
        []
        if source == "chat"
        else [build_experiment_out(db, e) for e in db.execute(exp_stmt).scalars().all()]
    )

    if acc_method == "unit_tests":
        acc_def = "Pass@1 reale: percentuale di task che superano i test unitari Python in sandbox."
    elif acc_method == "keyword_heuristic":
        acc_def = "Match euristico su parole chiave attese (non esegue il codice generato)."
    elif acc_method == "mixed":
        acc_def = "Combinazione di Pass@1 (test unitari) e match euristico keyword; vedi dettaglio per strategia."
    else:
        acc_def = "Disponibile solo per run valutate su dataset con test unitari o ground truth."

    return MetricsSummaryResponse(
        source_filter=source,
        total_runs=total_runs,
        experiment_runs=experiment_runs,
        chat_runs=chat_runs,
        completed_runs=completed_runs,
        failed_runs=failed_runs,
        cancelled_runs=cancelled_runs,
        accuracy=accuracy,
        accuracy_sample_size=len(gt_runs),
        accuracy_method=acc_method,
        unit_tests_accuracy=unit_acc,
        unit_tests_sample_size=len(unit_runs),
        heuristic_accuracy=heur_acc,
        heuristic_sample_size=len(heur_runs),
        accuracy_definition=acc_def,
        avg_cost_usd=avg_cost,
        total_cost_usd=total_cost,
        cost_measurement_source=cost_source,
        cost_sample_size=len(real_cost_runs),
        avg_tokens=avg_tokens,
        tokens_measurement_source=tokens_source,
        avg_latency_ms=avg_latency_ms,
        datasets_count=datasets_count,
        dataset_items_count=dataset_items_count,
        router_distribution=compute_router_distribution(runs),
        recent_experiments=recent_exps,
        recent_runs=[run_to_summary(r) for r in runs[:10]],
    )


def get_metrics_by_strategy(
    db: Session,
    source: str = "all",
    dataset_id: Optional[str] = None,
    strategy: Optional[str] = None,
    days: Optional[int] = None,
) -> MetricsByStrategyResponse:
    runs = _filter_runs(db, source=source, dataset_id=dataset_id, strategy=strategy, days=days)
    grouped: Dict[str, List[Run]] = {key: [] for key, _ in STRATEGY_BUCKETS}

    # Raggruppa RIGOROSAMENTE per politica configurata (`configured_strategy`)
    for run in runs:
        bucket = resolve_configured_strategy(run)
        grouped.setdefault(bucket, []).append(run)

    all_gt = [r for r in runs if r.predicted_correctness is not None]
    any_gt = len(all_gt) > 0
    overall_method = _eval_method_summary(all_gt)

    rows: List[StrategyMetricsRow] = []
    for key, label in STRATEGY_BUCKETS:
        bucket_runs = grouped.get(key, [])
        count = len(bucket_runs)
        completed = sum(1 for r in bucket_runs if r.status == "completed")
        completion_rate = round((completed / count) * 100.0, 1) if count else 0.0

        gt_runs = [r for r in bucket_runs if r.predicted_correctness is not None]
        acc = (
            round((sum(1 for r in gt_runs if r.predicted_correctness) / len(gt_runs)) * 100.0, 1)
            if gt_runs
            else None
        )

        real_costs = [
            float(r.cost_usd or 0.0)
            for r in bucket_runs
            if r.measurement_source != "mock" and r.cost_usd is not None
        ]
        if real_costs:
            total_c = round(sum(real_costs), 6)
            avg_c = round(total_c / len(real_costs), 6)
            c_source = "provider_reported"
        else:
            total_c = None
            avg_c = None
            c_source = "mock" if any(r.measurement_source == "mock" for r in bucket_runs) else "unavailable"

        toks = [
            (r.input_tokens or 0) + (r.output_tokens or 0)
            for r in bucket_runs
            if r.input_tokens is not None or r.output_tokens is not None
        ]
        lats = [r.latency_ms for r in bucket_runs if r.latency_ms is not None]

        rows.append(
            StrategyMetricsRow(
                strategy=key,
                label=label,
                run_count=count,
                completed_count=completed,
                completion_rate=completion_rate,
                accuracy=acc,
                accuracy_sample_size=len(gt_runs),
                evaluation_method=_eval_method_summary(gt_runs),
                avg_cost_usd=avg_c,
                total_cost_usd=total_c,
                cost_measurement_source=c_source,
                avg_tokens=round(sum(toks) / len(toks), 1) if toks else None,
                avg_latency_ms=round(sum(lats) / len(lats), 1) if lats else None,
                router_distribution=compute_router_distribution(bucket_runs),
            )
        )

    if any_gt:
        method_label = (
            "Pass@1 (test unitari Python)"
            if overall_method == "unit_tests"
            else ("match euristico keyword" if overall_method == "keyword_heuristic" else "misto Pass@1/euristico")
        )
        note = (
            f"Raggruppato per strategia configurata ({method_label}). "
            "I task di 'Adaptiva' restano in 'Adaptiva'; la distribuzione delle scelte del router è mostrata a parte."
        )
    else:
        note = (
            "Raggruppato per strategia configurata. Nessun dataset valutato nel filtro corrente: "
            "mostrati i conteggi reali di run completate."
        )

    return MetricsByStrategyResponse(
        source_filter=source,
        has_ground_truth=any_gt,
        accuracy_method=overall_method,
        metric_unit_note=note,
        strategies=rows,
        router_distribution=compute_router_distribution(runs),
    )
