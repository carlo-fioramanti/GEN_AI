"""Calcolo rigoroso e trasparente delle metriche reali dal database SQLite.

Proprietà garantite:
1. Separazione per origine (`source = experiments | chat | ambiguous | all`) tramite
   `classify_run_origin`: eventuali record ambigui preesistenti sono gestiti esplicitamente
   e non vengono mai confusi silenziosamente con la Chat o inclusi nei confronti di Esperimenti.
2. Separazione tra provider reali e mock (`provider_mode = all | real | mock`).
3. Selezione mirata per confronti scientifici (`experiment_ids` o `comparison_group_id`),
   includendo solo le run degli esperimenti selezionati.
4. Bucketing per `configured_strategy` (A/B/C/D/E/verify_all) con `router_distribution` separata.
5. Distinzione netta tra Pass@1 su test unitari indipendenti (`unit_tests`) e
   corrispondenza lessicale (`keyword_heuristic`), con `accuracy=None` senza oracolo.
6. Statistiche di latenza mediana e p95, tasso end-to-end (inclusi fallimenti operativi)
   e nessun costo inventato su MockProvider o modelli senza listino.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Sequence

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
from app.services.origin_utils import classify_run_origin, is_mock_provider


STRATEGY_BUCKETS = [
    ("direct", "A", "Singolo"),
    ("always", "B", "Always"),
    ("adaptive_no_verify", "C", "Adattiva (no ver.)"),
    ("adaptive", "D", "Adaptiva"),
    ("simulate", "E", "Simulazione"),
    ("verify", "verify_all", "Verifica"),
]

VALID_CONFIGURED_STRATEGIES = {key for key, _, _ in STRATEGY_BUCKETS}


def compute_percentile(values: Sequence[float], q: float) -> Optional[float]:
    """Calcola un percentile lineare (0..100) su valori numerici non vuoti."""
    if not values:
        return None
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return round(ordered[0], 1)
    rank = (q / 100.0) * (len(ordered) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(ordered) - 1)
    frac = rank - lo
    val = ordered[lo] + frac * (ordered[hi] - ordered[lo])
    return round(val, 1)


def resolve_configured_strategy(run: Run) -> str:
    """Restituisce la politica configurata della run (mai sovrascritta dal ramo scelto dal router)."""
    if run.configured_strategy in VALID_CONFIGURED_STRATEGIES:
        return run.configured_strategy
    # Fallback compatibile per eventuali record legacy
    if run.debate_mode == "never":
        return "direct"
    if run.debate_mode == "always" and run.force_verification:
        return "verify"
    if run.debate_mode == "always":
        return "always"
    return "adaptive"


def _resolve_selected_experiment_ids(
    db: Session,
    experiment_ids: Optional[List[str]],
    comparison_group_id: Optional[str],
) -> Optional[set[str]]:
    selected: set[str] = set()
    has_constraint = False
    if experiment_ids:
        has_constraint = True
        selected.update(experiment_ids)
    if comparison_group_id:
        has_constraint = True
        group_ids = (
            db.execute(
                select(Experiment.id).where(Experiment.comparison_group_id == comparison_group_id)
            )
            .scalars()
            .all()
        )
        if experiment_ids:
            selected &= set(group_ids)
        else:
            selected.update(group_ids)
    return selected if has_constraint else None


def _filter_runs(
    db: Session,
    source: str = "all",
    provider_mode: str = "all",
    dataset_id: Optional[str] = None,
    strategy: Optional[str] = None,
    experiment_ids: Optional[List[str]] = None,
    comparison_group_id: Optional[str] = None,
    days: Optional[int] = None,
) -> List[Run]:
    stmt = select(Run).order_by(Run.started_at.desc())

    selected_exp_ids = _resolve_selected_experiment_ids(db, experiment_ids, comparison_group_id)
    if selected_exp_ids is not None:
        if not selected_exp_ids:
            return []
        stmt = stmt.where(Run.experiment_id.in_(selected_exp_ids))

    if dataset_id and dataset_id != "all":
        if dataset_id == "chat_only":
            stmt = stmt.where(Run.dataset_id.is_(None))
        else:
            stmt = stmt.where(Run.dataset_id == dataset_id)
    if days is not None and days > 0:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        stmt = stmt.where(Run.started_at >= cutoff)

    rows = db.execute(stmt).scalars().all()

    filtered: List[Run] = []
    for r in rows:
        origin = classify_run_origin(r)
        if source == "experiments" and origin != "experiment":
            continue
        if source == "chat" and origin != "chat":
            continue
        if source == "ambiguous" and origin != "ambiguous":
            continue
        if selected_exp_ids is not None and origin != "experiment":
            continue

        mock_flag = is_mock_provider(r.provider, r.measurement_source)
        if provider_mode == "real" and mock_flag:
            continue
        if provider_mode == "mock" and not mock_flag:
            continue

        if strategy and strategy != "all":
            if resolve_configured_strategy(r) != strategy and r.selected_strategy != strategy:
                continue

        filtered.append(r)
    return filtered


def _eval_method_summary(gt_runs: List[Run]) -> str:
    methods = {
        r.evaluation_method
        for r in gt_runs
        if r.evaluation_method and r.evaluation_method != "none"
    }
    if not methods:
        return "none"
    if len(methods) == 1:
        return next(iter(methods))
    return "mixed"


def get_metrics_summary(
    db: Session,
    source: str = "all",
    provider_mode: str = "all",
    dataset_id: Optional[str] = None,
    strategy: Optional[str] = None,
    experiment_ids: Optional[List[str]] = None,
    comparison_group_id: Optional[str] = None,
    days: Optional[int] = None,
) -> MetricsSummaryResponse:
    runs = _filter_runs(
        db,
        source=source,
        provider_mode=provider_mode,
        dataset_id=dataset_id,
        strategy=strategy,
        experiment_ids=experiment_ids,
        comparison_group_id=comparison_group_id,
        days=days,
    )
    total_runs = len(runs)
    origins = [classify_run_origin(r) for r in runs]
    experiment_runs = sum(1 for o in origins if o == "experiment")
    chat_runs = sum(1 for o in origins if o == "chat")
    ambiguous_runs = sum(1 for o in origins if o == "ambiguous")
    mock_runs = sum(1 for r in runs if is_mock_provider(r.provider, r.measurement_source))
    real_runs = total_runs - mock_runs

    completed_runs = sum(1 for r in runs if r.status == "completed")
    failed_runs = sum(1 for r in runs if r.status == "failed")
    cancelled_runs = sum(1 for r in runs if r.status == "cancelled")

    # Correttezza separata tra Pass@1 (test unitari indipendenti) e corrispondenza lessicale (keyword)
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
    real_cost_runs = [
        r
        for r in runs
        if not is_mock_provider(r.provider, r.measurement_source) and r.cost_usd is not None
    ]
    if real_cost_runs:
        total_cost = round(sum(float(r.cost_usd or 0.0) for r in real_cost_runs), 6)
        avg_cost = round(total_cost / len(real_cost_runs), 6)
        sources = {r.measurement_source for r in real_cost_runs}
        cost_source = "provider_reported" if sources == {"provider_reported"} else "estimated"
    else:
        total_cost = None
        avg_cost = None
        has_mock = any(is_mock_provider(r.provider, r.measurement_source) for r in runs)
        cost_source = "mock" if has_mock else "unavailable"

    token_vals = [
        (r.input_tokens or 0) + (r.output_tokens or 0)
        for r in runs
        if r.input_tokens is not None or r.output_tokens is not None
    ]
    avg_tokens = round(sum(token_vals) / len(token_vals), 1) if token_vals else None
    if not token_vals:
        tokens_source = "unavailable"
    elif all(is_mock_provider(r.provider, r.measurement_source) for r in runs if r.input_tokens is not None):
        tokens_source = "mock"
    elif all(
        r.measurement_source == "provider_reported"
        for r in runs
        if r.input_tokens is not None
    ):
        tokens_source = "provider_reported"
    else:
        tokens_source = "estimated"

    latencies = [float(r.latency_ms) for r in runs if r.latency_ms is not None]
    avg_latency_ms = round(sum(latencies) / len(latencies), 1) if latencies else None
    median_latency_ms = compute_percentile(latencies, 50.0)
    p95_latency_ms = compute_percentile(latencies, 95.0)

    datasets_count = int(db.execute(select(func.count(Dataset.id))).scalar_one() or 0)
    dataset_items_count = int(db.execute(select(func.count(DatasetItem.id))).scalar_one() or 0)

    selected_exp_ids = _resolve_selected_experiment_ids(db, experiment_ids, comparison_group_id)
    exp_stmt = select(Experiment).order_by(Experiment.created_at.desc())
    if dataset_id and dataset_id not in {"all", "chat_only"}:
        exp_stmt = exp_stmt.where(Experiment.dataset_id == dataset_id)
    if selected_exp_ids is not None:
        exp_stmt = exp_stmt.where(Experiment.id.in_(selected_exp_ids))
    if days is not None and days > 0:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        exp_stmt = exp_stmt.where(Experiment.created_at >= cutoff)

    exp_rows = [] if source in {"chat", "ambiguous"} else db.execute(exp_stmt).scalars().all()
    if provider_mode == "real":
        exp_rows = [e for e in exp_rows if not is_mock_provider(e.provider)]
    elif provider_mode == "mock":
        exp_rows = [e for e in exp_rows if is_mock_provider(e.provider)]
    recent_exps = [build_experiment_out(db, e) for e in exp_rows[:8]]

    if acc_method == "unit_tests":
        acc_def = "Pass@1 reale: percentuale di task che superano i test unitari indipendenti riservati in sandbox."
    elif acc_method == "keyword_heuristic":
        acc_def = "Corrispondenza lessicale su parole chiave attese (non misura la correttezza funzionale del codice)."
    elif acc_method == "mixed":
        acc_def = "Combinazione di Pass@1 (test unitari) e corrispondenza lessicale; vedi dettaglio per strategia."
    else:
        acc_def = "Disponibile solo per run valutate su dataset con test indipendenti o riferimenti attesi."

    return MetricsSummaryResponse(
        source_filter=source,
        provider_mode_filter=provider_mode,
        total_runs=total_runs,
        experiment_runs=experiment_runs,
        chat_runs=chat_runs,
        ambiguous_runs=ambiguous_runs,
        mock_runs=mock_runs,
        real_runs=real_runs,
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
        median_latency_ms=median_latency_ms,
        p95_latency_ms=p95_latency_ms,
        datasets_count=datasets_count,
        dataset_items_count=dataset_items_count,
        router_distribution=compute_router_distribution(runs),
        recent_experiments=recent_exps,
        recent_runs=[run_to_summary(r) for r in runs[:10]],
    )


def get_metrics_by_strategy(
    db: Session,
    source: str = "all",
    provider_mode: str = "all",
    dataset_id: Optional[str] = None,
    strategy: Optional[str] = None,
    experiment_ids: Optional[List[str]] = None,
    comparison_group_id: Optional[str] = None,
    days: Optional[int] = None,
) -> MetricsByStrategyResponse:
    runs = _filter_runs(
        db,
        source=source,
        provider_mode=provider_mode,
        dataset_id=dataset_id,
        strategy=strategy,
        experiment_ids=experiment_ids,
        comparison_group_id=comparison_group_id,
        days=days,
    )
    grouped: Dict[str, List[Run]] = {key: [] for key, _, _ in STRATEGY_BUCKETS}

    # Raggruppa RIGOROSAMENTE per politica configurata (`configured_strategy`)
    for run in runs:
        bucket = resolve_configured_strategy(run)
        grouped.setdefault(bucket, []).append(run)

    all_gt = [r for r in runs if r.predicted_correctness is not None]
    any_gt = len(all_gt) > 0
    overall_method = _eval_method_summary(all_gt)

    rows: List[StrategyMetricsRow] = []
    for key, cond_code, label in STRATEGY_BUCKETS:
        bucket_runs = grouped.get(key, [])
        count = len(bucket_runs)
        completed = sum(1 for r in bucket_runs if r.status == "completed")
        failed = sum(1 for r in bucket_runs if r.status == "failed")
        completion_rate = round((completed / count) * 100.0, 1) if count else 0.0

        gt_runs = [r for r in bucket_runs if r.predicted_correctness is not None]
        acc = (
            round((sum(1 for r in gt_runs if r.predicted_correctness) / len(gt_runs)) * 100.0, 1)
            if gt_runs
            else None
        )
        # Tasso end-to-end: conta gli insuccessi operativi (failed/cancelled) nel denominatore totale
        e2e_rate = (
            round(
                (sum(1 for r in bucket_runs if r.status == "completed" and r.predicted_correctness is True) / count)
                * 100.0,
                1,
            )
            if count > 0 and gt_runs
            else None
        )

        real_costs = [
            float(r.cost_usd or 0.0)
            for r in bucket_runs
            if not is_mock_provider(r.provider, r.measurement_source) and r.cost_usd is not None
        ]
        if real_costs:
            total_c = round(sum(real_costs), 6)
            avg_c = round(total_c / len(real_costs), 6)
            c_source = "provider_reported"
        else:
            total_c = None
            avg_c = None
            c_source = (
                "mock"
                if any(is_mock_provider(r.provider, r.measurement_source) for r in bucket_runs)
                else "unavailable"
            )

        toks = [
            (r.input_tokens or 0) + (r.output_tokens or 0)
            for r in bucket_runs
            if r.input_tokens is not None or r.output_tokens is not None
        ]
        lats = [float(r.latency_ms) for r in bucket_runs if r.latency_ms is not None]

        rows.append(
            StrategyMetricsRow(
                strategy=key,
                condition_code=cond_code,
                label=label,
                run_count=count,
                completed_count=completed,
                failed_count=failed,
                completion_rate=completion_rate,
                accuracy=acc,
                end_to_end_success_rate=e2e_rate,
                accuracy_sample_size=len(gt_runs),
                evaluation_method=_eval_method_summary(gt_runs),
                avg_cost_usd=avg_c,
                total_cost_usd=total_c,
                cost_measurement_source=c_source,
                avg_tokens=round(sum(toks) / len(toks), 1) if toks else None,
                avg_latency_ms=round(sum(lats) / len(lats), 1) if lats else None,
                median_latency_ms=compute_percentile(lats, 50.0),
                p95_latency_ms=compute_percentile(lats, 95.0),
                router_distribution=compute_router_distribution(bucket_runs),
            )
        )

    if any_gt:
        method_label = (
            "Pass@1 su test unitari indipendenti"
            if overall_method == "unit_tests"
            else (
                "corrispondenza lessicale (keyword)"
                if overall_method == "keyword_heuristic"
                else "misto Pass@1/lessicale"
            )
        )
        note = (
            f"Raggruppato per strategia configurata ({method_label}). "
            "Le run di ciascuna politica restano nel proprio bucket; la distribuzione effettiva del router è esposta a parte."
        )
    else:
        note = (
            "Raggruppato per strategia configurata. Nessun dataset valutato nel filtro corrente: "
            "mostrati i conteggi reali di run completate."
        )

    return MetricsByStrategyResponse(
        source_filter=source,
        provider_mode_filter=provider_mode,
        has_ground_truth=any_gt,
        accuracy_method=overall_method,
        metric_unit_note=note,
        strategies=rows,
        router_distribution=compute_router_distribution(runs),
    )
