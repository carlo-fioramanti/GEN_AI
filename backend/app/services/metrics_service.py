"""Calcolo trasparente delle metriche reali dal database SQLite.

Garanzie di integrità:
- Nessuna cifra inventata o presa dai mockup.
- `accuracy` è `None` se `accuracy_sample_size == 0` (solo run valutate contro ground truth).
- `cost_usd` non somma MAI le run eseguite con `MockProvider` come spesa reale.
- Ogni aggregazione espone chiaramente denominatore (`sample_size`) e fonte (`measurement_source`).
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
from app.services.experiment_service import build_experiment_out, run_to_summary


STRATEGY_BUCKETS = [
    ("direct", "Singolo"),
    ("always", "Always"),
    ("adaptive", "Adaptiva"),
    ("verify", "Verifica"),
]


def _classify_run_bucket(run: Run) -> str:
    """Mappa ogni run in uno dei 4 bucket visivi della dashboard in modo coerente."""
    if run.selected_strategy == "debate_judge_verify" or run.force_verification:
        return "verify"
    if run.selected_strategy == "direct" or run.debate_mode == "never":
        return "direct"
    if run.debate_mode == "always":
        return "always"
    return "adaptive"


def _filter_runs(
    db: Session,
    dataset_id: Optional[str] = None,
    strategy: Optional[str] = None,
    days: Optional[int] = None,
) -> List[Run]:
    stmt = select(Run).order_by(Run.started_at.desc())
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
        rows = [r for r in rows if _classify_run_bucket(r) == strategy or r.selected_strategy == strategy]
    return rows


def get_metrics_summary(
    db: Session,
    dataset_id: Optional[str] = None,
    strategy: Optional[str] = None,
    days: Optional[int] = None,
) -> MetricsSummaryResponse:
    runs = _filter_runs(db, dataset_id=dataset_id, strategy=strategy, days=days)
    total_runs = len(runs)
    completed_runs = sum(1 for r in runs if r.status == "completed")
    failed_runs = sum(1 for r in runs if r.status == "failed")
    cancelled_runs = sum(1 for r in runs if r.status == "cancelled")

    # Accuratezza: SOLO su run con ground truth valutata
    gt_runs = [r for r in runs if r.predicted_correctness is not None]
    accuracy = (
        round((sum(1 for r in gt_runs if r.predicted_correctness) / len(gt_runs)) * 100.0, 1)
        if gt_runs
        else None
    )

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

    # Token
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

    # Latenza misurata
    latencies = [r.latency_ms for r in runs if r.latency_ms is not None]
    avg_latency_ms = round(sum(latencies) / len(latencies), 1) if latencies else None

    datasets_count = int(db.execute(select(func.count(Dataset.id))).scalar_one() or 0)
    dataset_items_count = int(db.execute(select(func.count(DatasetItem.id))).scalar_one() or 0)

    exp_stmt = select(Experiment).order_by(Experiment.created_at.desc()).limit(6)
    if dataset_id and dataset_id not in {"all", "chat_only"}:
        exp_stmt = exp_stmt.where(Experiment.dataset_id == dataset_id)
    recent_exps = [build_experiment_out(db, e) for e in db.execute(exp_stmt).scalars().all()]

    return MetricsSummaryResponse(
        total_runs=total_runs,
        completed_runs=completed_runs,
        failed_runs=failed_runs,
        cancelled_runs=cancelled_runs,
        accuracy=accuracy,
        accuracy_sample_size=len(gt_runs),
        accuracy_definition=(
            "Percentuale di run con esito conforme alla ground truth del dataset importato "
            "(N/D per normali chat senza etichetta attesa)."
        ),
        avg_cost_usd=avg_cost,
        total_cost_usd=total_cost,
        cost_measurement_source=cost_source,
        cost_sample_size=len(real_cost_runs),
        avg_tokens=avg_tokens,
        tokens_measurement_source=tokens_source,
        avg_latency_ms=avg_latency_ms,
        datasets_count=datasets_count,
        dataset_items_count=dataset_items_count,
        recent_experiments=recent_exps,
        recent_runs=[run_to_summary(r) for r in runs[:10]],
    )


def get_metrics_by_strategy(
    db: Session,
    dataset_id: Optional[str] = None,
    strategy: Optional[str] = None,
    days: Optional[int] = None,
) -> MetricsByStrategyResponse:
    runs = _filter_runs(db, dataset_id=dataset_id, strategy=strategy, days=days)
    grouped: Dict[str, List[Run]] = {key: [] for key, _ in STRATEGY_BUCKETS}
    for run in runs:
        bucket = _classify_run_bucket(run)
        grouped.setdefault(bucket, []).append(run)

    any_gt = any(r.predicted_correctness is not None for r in runs)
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
                avg_cost_usd=avg_c,
                total_cost_usd=total_c,
                cost_measurement_source=c_source,
                avg_tokens=round(sum(toks) / len(toks), 1) if toks else None,
                avg_latency_ms=round(sum(lats) / len(lats), 1) if lats else None,
            )
        )

    note = (
        "Accuratezza calcolata solo su run con ground truth; costo USD solo su chiamate a provider reali (esclude MockProvider)."
        if any_gt
        else "Nessun dataset con ground truth eseguito nel filtro corrente: mostrati i conteggi e completamenti reali per strategia."
    )
    return MetricsByStrategyResponse(
        has_ground_truth=any_gt,
        metric_unit_note=note,
        strategies=rows,
    )
