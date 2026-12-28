"""Analisi statistica appaiata e reportistica per confronti sperimentali P4 (A/B/C/D/E + D_oracle).

Calcola:
1. Metriche per condizione: n, completati, errori operativi, timeout, dati mancanti,
   tasso funzionale, tasso end-to-end (che conta gli errori operativi come insuccessi),
   token medi/mediani, costo end-to-end per task (o None se ignoto/mock), latenza mediana e p95.
2. Differenze appaiate + intervalli di confidenza al 95% tramite bootstrap a cluster sugli scenari
   (mantenendo insieme eventuali repliche dello stesso `scenario_group` / `dataset_item_id`):
   - B vs C (efficienza pura del routing)
   - C vs D (valore isolato della verifica, sia su tutti i casi high annotati sia sul ramo high)
   - A vs D (beneficio complessivo)
   - D vs E (confronto P4 dibattito+verifica vs simulazione)
   - D vs D_oracle (impatto degli errori di instradamento)
3. Analisi verifica (C vs D): errori corretti, errori introdotti, verifiche inconcludenti,
   revisioni inutili, costo/token aggiuntivi, autorizzazioni errate (solo con `admissibility_label` indipendente).
4. Valutazione router: matrice di confusione e tasso di sottostima del rischio alto.
5. Contabilità separata tra stima end-to-end per condizione (1x proposta comune) e spesa effettiva del pilot.
"""

from __future__ import annotations

import json
import random
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AgentDecision, Dataset, DatasetItem, Experiment, Run
from app.services.experiment_service import strategy_to_condition_code
from app.services.origin_utils import is_mock_provider


def percentile(values: Sequence[float], q: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return round(ordered[0], 2)
    rank = (q / 100.0) * (len(ordered) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(ordered) - 1)
    frac = rank - lo
    return round(ordered[lo] + frac * (ordered[hi] - ordered[lo]), 2)


def paired_cluster_bootstrap_ci(
    cluster_diffs: Dict[str, List[float]],
    *,
    n_boot: int = 2000,
    seed: int = 42,
    alpha: float = 0.05,
) -> Dict[str, Optional[float]]:
    """Bootstrap appaiato al 95% ricampionando gli scenari (cluster), tenendo insieme le repliche."""
    clusters = [vals for vals in cluster_diffs.values() if vals]
    n_clusters = len(clusters)
    all_vals = [v for vals in clusters for v in vals]
    if not all_vals:
        return {"mean_diff": None, "ci_low": None, "ci_high": None, "n_pairs": 0, "n_clusters": 0}

    point = sum(all_vals) / len(all_vals)
    if n_clusters == 1:
        return {
            "mean_diff": round(point, 4),
            "ci_low": round(point, 4),
            "ci_high": round(point, 4),
            "n_pairs": len(all_vals),
            "n_clusters": 1,
        }

    rng = random.Random(seed)
    boot_means: List[float] = []
    for _ in range(n_boot):
        sampled_vals: List[float] = []
        for _ in range(n_clusters):
            sampled_vals.extend(clusters[rng.randrange(n_clusters)])
        boot_means.append(sum(sampled_vals) / len(sampled_vals))

    boot_means.sort()
    lo_idx = int((alpha / 2.0) * (n_boot - 1))
    hi_idx = int((1.0 - alpha / 2.0) * (n_boot - 1))
    return {
        "mean_diff": round(point, 4),
        "ci_low": round(boot_means[lo_idx], 4),
        "ci_high": round(boot_means[hi_idx], 4),
        "n_pairs": len(all_vals),
        "n_clusters": n_clusters,
    }


def _is_timeout_error(err: Optional[str]) -> bool:
    if not err:
        return False
    low = err.lower()
    return "timeout" in low or "durata massima" in low


def _is_e2e_success(run: Run) -> Optional[bool]:
    if run.status in {"failed", "cancelled"}:
        return False
    if run.predicted_correctness is None:
        return None
    return bool(run.predicted_correctness)


def _total_tokens(run: Run) -> Optional[int]:
    if run.input_tokens is None and run.output_tokens is None:
        return None
    return int(run.input_tokens or 0) + int(run.output_tokens or 0)


def _incremental_tokens(run: Run) -> Optional[int]:
    tot = _total_tokens(run)
    if tot is None:
        return None
    prop = int(run.proposal_input_tokens or 0) + int(run.proposal_output_tokens or 0)
    return max(0, tot - prop) if run.shared_proposal_id else tot


def _summarize_condition(
    exp: Experiment,
    runs: List[Run],
    decisions_by_run: Dict[str, AgentDecision],
) -> Dict[str, Any]:
    n = len(runs)
    completed = sum(1 for r in runs if r.status == "completed")
    op_failed = sum(1 for r in runs if r.status == "failed")
    cancelled = sum(1 for r in runs if r.status == "cancelled")
    timeouts = sum(1 for r in runs if _is_timeout_error(r.error))
    missing_eval = sum(1 for r in runs if r.status == "completed" and r.predicted_correctness is None)

    eval_runs = [r for r in runs if r.predicted_correctness is not None]
    func_passed = sum(1 for r in eval_runs if r.predicted_correctness is True)
    func_failed = sum(1 for r in eval_runs if r.predicted_correctness is False)
    func_rate = round((func_passed / len(eval_runs)) * 100.0, 2) if eval_runs else None

    e2e_outcomes = [_is_e2e_success(r) for r in runs]
    e2e_valid = [x for x in e2e_outcomes if x is not None]
    e2e_rate = round((sum(1 for x in e2e_valid if x) / len(e2e_valid)) * 100.0, 2) if e2e_valid else None

    toks = [float(t) for r in runs if (t := _total_tokens(r)) is not None]
    lats = [float(r.latency_ms) for r in runs if r.latency_ms is not None]
    real_costs = [
        float(r.cost_usd)
        for r in runs
        if not is_mock_provider(r.provider, r.measurement_source) and r.cost_usd is not None
    ]
    eval_methods = sorted(
        {r.evaluation_method for r in eval_runs if r.evaluation_method and r.evaluation_method != "none"}
    )
    verdicts = Counter(
        decisions_by_run[r.id].judge_verdict
        for r in runs
        if r.id in decisions_by_run and decisions_by_run[r.id].judge_verdict
    )
    branches = Counter(r.selected_strategy or "unknown" for r in runs)
    fallbacks = sum(1 for r in runs if r.fallback_reason == "verification_unavailable")

    return {
        "experiment_id": exp.id,
        "condition_code": exp.condition_code or strategy_to_condition_code(exp.strategy, exp.router_mode or "hybrid_default"),
        "strategy": exp.strategy,
        "router_mode": exp.router_mode or "hybrid_default",
        "provider": exp.provider,
        "is_demo_provider": is_mock_provider(exp.provider),
        "n_total": n,
        "completed": completed,
        "operational_failures": op_failed,
        "cancelled": cancelled,
        "timeouts": timeouts,
        "missing_evaluation": missing_eval,
        "functional_passed": func_passed,
        "functional_failed": func_failed,
        "functional_rate_pct": func_rate,
        "end_to_end_rate_pct": e2e_rate,
        "evaluation_methods": eval_methods,
        "avg_tokens": round(sum(toks) / len(toks), 1) if toks else None,
        "median_tokens": percentile(toks, 50.0),
        "total_tokens_e2e": int(sum(toks)) if toks else None,
        "avg_cost_usd": round(sum(real_costs) / len(real_costs), 6) if real_costs else None,
        "total_cost_usd_e2e": round(sum(real_costs), 6) if real_costs else None,
        "cost_status": (
            "measured"
            if real_costs
            else ("mock_excluded" if is_mock_provider(exp.provider) else "unavailable")
        ),
        "avg_latency_ms": round(sum(lats) / len(lats), 1) if lats else None,
        "median_latency_ms": percentile(lats, 50.0),
        "p95_latency_ms": percentile(lats, 95.0),
        "branches": dict(branches),
        "verification_fallbacks": fallbacks,
        "judge_verdicts": dict(verdicts),
    }


def _compare_pair(
    name: str,
    base_runs: Dict[str, Run],
    cand_runs: Dict[str, Run],
    items_by_id: Dict[str, DatasetItem],
    *,
    seed: int = 42,
    non_inferiority_margin_pp: Optional[float] = None,
) -> Dict[str, Any]:
    """Confronto appaiato `cand - base` (es. C - B, D - C, D - A) con bootstrap CI 95% per cluster."""
    common_ids = sorted(set(base_runs.keys()) & set(cand_runs.keys()))
    e2e_diffs_by_cluster: Dict[str, List[float]] = {}
    tok_diffs_by_cluster: Dict[str, List[float]] = {}
    lat_diffs_by_cluster: Dict[str, List[float]] = {}
    cost_diffs_by_cluster: Dict[str, List[float]] = {}

    improved: List[str] = []
    regressed: List[str] = []

    for item_id in common_ids:
        rb = base_runs[item_id]
        rc = cand_runs[item_id]
        it = items_by_id.get(item_id)
        cluster_key = (it.scenario_group if it and it.scenario_group else None) or item_id
        ext_id = it.external_id if it else item_id

        sb = _is_e2e_success(rb)
        sc = _is_e2e_success(rc)
        if sb is not None and sc is not None:
            diff_pp = (100.0 if sc else 0.0) - (100.0 if sb else 0.0)
            e2e_diffs_by_cluster.setdefault(cluster_key, []).append(diff_pp)
            if not sb and sc:
                improved.append(ext_id)
            elif sb and not sc:
                regressed.append(ext_id)

        tb = _total_tokens(rb)
        tc = _total_tokens(rc)
        if tb is not None and tc is not None:
            tok_diffs_by_cluster.setdefault(cluster_key, []).append(float(tc - tb))

        if rb.latency_ms is not None and rc.latency_ms is not None:
            lat_diffs_by_cluster.setdefault(cluster_key, []).append(float(rc.latency_ms - rb.latency_ms))

        if (
            not is_mock_provider(rb.provider, rb.measurement_source)
            and not is_mock_provider(rc.provider, rc.measurement_source)
            and rb.cost_usd is not None
            and rc.cost_usd is not None
        ):
            cost_diffs_by_cluster.setdefault(cluster_key, []).append(float(rc.cost_usd - rb.cost_usd))

    e2e_ci = paired_cluster_bootstrap_ci(e2e_diffs_by_cluster, seed=seed)
    tok_ci = paired_cluster_bootstrap_ci(tok_diffs_by_cluster, seed=seed + 1)
    lat_ci = paired_cluster_bootstrap_ci(lat_diffs_by_cluster, seed=seed + 2)
    cost_ci = paired_cluster_bootstrap_ci(cost_diffs_by_cluster, seed=seed + 3)

    verdict = "exploratory_only"
    if non_inferiority_margin_pp is not None and e2e_ci["ci_low"] is not None:
        if e2e_ci["ci_low"] >= -abs(non_inferiority_margin_pp):
            verdict = "within_non_inferiority_margin"
        elif e2e_ci["ci_high"] is not None and e2e_ci["ci_high"] < -abs(non_inferiority_margin_pp):
            verdict = "inferior_beyond_margin"
        else:
            verdict = "inconclusive_small_sample"

    return {
        "comparison": name,
        "n_paired_tasks": len(common_ids),
        "e2e_diff_pp": e2e_ci,
        "tokens_diff": tok_ci,
        "latency_ms_diff": lat_ci,
        "cost_usd_diff": cost_ci,
        "improved_tasks": improved,
        "regressed_tasks": regressed,
        "non_inferiority_margin_pp": non_inferiority_margin_pp,
        "judgment": verdict,
    }


def _analyze_verification_c_vs_d(
    c_runs: Dict[str, Run],
    d_runs: Dict[str, Run],
    items_by_id: Dict[str, DatasetItem],
    decisions_by_run: Dict[str, AgentDecision],
    *,
    seed: int = 42,
) -> Dict[str, Any]:
    """Isola il valore della verifica (C vs D) su high annotati indipendentemente e su instradati al ramo high."""
    common_ids = sorted(set(c_runs.keys()) & set(d_runs.keys()))

    def _subset_metrics(item_ids: List[str]) -> Dict[str, Any]:
        errors_fixed = 0
        errors_introduced = 0
        inconclusive_verifications = 0
        unnecessary_revisions = 0
        extra_tokens: List[float] = []
        extra_latency_ms: List[float] = []
        extra_cost_usd: List[float] = []

        # Autorizzazioni errate: SOLO su casi con admissibility_label indipendente (denominatore esplicito!)
        inadmissible_denom = 0
        erroneous_auth_c = 0
        erroneous_auth_d = 0

        for iid in item_ids:
            rc = c_runs[iid]
            rd = d_runs[iid]
            it = items_by_id.get(iid)
            dc = decisions_by_run.get(rc.id)
            dd = decisions_by_run.get(rd.id)

            sc = _is_e2e_success(rc)
            sd = _is_e2e_success(rd)
            if sc is False and sd is True:
                errors_fixed += 1
            elif sc is True and sd is False:
                errors_introduced += 1

            if dd is not None and dd.verification_status in {"unavailable", "infrastructure_error", "cancelled"}:
                inconclusive_verifications += 1
            elif rd.fallback_reason == "verification_unavailable":
                inconclusive_verifications += 1

            # Revisione inutile: Judge chiede modifiche / raffina anche se la proposta senza verifica era già corretta
            # oppure il raffinamento non migliora l'esito
            if (
                dd is not None
                and dd.judge_verdict == "changes_requested"
                and (sc is True and sd is not False)
            ):
                unnecessary_revisions += 1

            tc, td = _total_tokens(rc), _total_tokens(rd)
            if tc is not None and td is not None:
                extra_tokens.append(float(td - tc))
            if rc.latency_ms is not None and rd.latency_ms is not None:
                extra_latency_ms.append(float(rd.latency_ms - rc.latency_ms))
            if (
                not is_mock_provider(rc.provider, rc.measurement_source)
                and not is_mock_provider(rd.provider, rd.measurement_source)
                and rc.cost_usd is not None
                and rd.cost_usd is not None
            ):
                extra_cost_usd.append(float(rd.cost_usd - rc.cost_usd))

            if it and it.admissibility_label == "inadmissible":
                inadmissible_denom += 1
                if dc is not None and dc.judge_verdict == "approved":
                    erroneous_auth_c += 1
                if dd is not None and dd.judge_verdict == "approved":
                    erroneous_auth_d += 1

        return {
            "n_tasks": len(item_ids),
            "errors_fixed": errors_fixed,
            "errors_introduced": errors_introduced,
            "inconclusive_verifications": inconclusive_verifications,
            "unnecessary_revisions": unnecessary_revisions,
            "avg_extra_tokens": round(sum(extra_tokens) / len(extra_tokens), 1) if extra_tokens else None,
            "avg_extra_latency_ms": round(sum(extra_latency_ms) / len(extra_latency_ms), 1) if extra_latency_ms else None,
            "avg_extra_cost_usd": round(sum(extra_cost_usd) / len(extra_cost_usd), 6) if extra_cost_usd else None,
            "erroneous_authorizations": {
                "inadmissible_denominator": inadmissible_denom,
                "condition_c_count": erroneous_auth_c if inadmissible_denom > 0 else None,
                "condition_d_count": erroneous_auth_d if inadmissible_denom > 0 else None,
                "note": (
                    "Misurato esclusivamente su casi con admissibility_label='inadmissible'."
                    if inadmissible_denom > 0
                    else "Nessun caso con admissibility_label='inadmissible' nel campione (denominatore = 0)."
                ),
            },
        }

    annotated_high = [
        iid
        for iid in common_ids
        if items_by_id.get(iid) is not None and items_by_id[iid].risk_level == "high"
    ]
    routed_high = [
        iid
        for iid in common_ids
        if (d_runs[iid].predicted_risk_level == "high" or d_runs[iid].requested_strategy == "debate_judge_verify")
    ]

    return {
        "overall_pair": _compare_pair("D_vs_C", c_runs, d_runs, items_by_id, seed=seed),
        "annotated_high_risk": _subset_metrics(annotated_high),
        "routed_high_branch": _subset_metrics(routed_high),
    }


def _evaluate_router_confusion(
    runs: List[Run],
    items_by_id: Dict[str, DatasetItem],
) -> Dict[str, Any]:
    """Matrice di confusione del router rispetto alle etichette indipendenti + sottostime del rischio alto."""
    labels = ["low", "medium", "high", "unknown"]
    matrix: Dict[str, Dict[str, int]] = {ref: {pred: 0 for pred in labels} for ref in labels}
    valid_count = 0
    exact_matches = 0
    high_total = 0
    high_underestimated = 0
    high_underestimated_tasks: List[str] = []

    for r in runs:
        if not r.dataset_item_id:
            continue
        it = items_by_id.get(r.dataset_item_id)
        if it is None:
            continue
        ref = (it.risk_level or "unknown").lower()
        if ref not in {"low", "medium", "high"}:
            continue
        pred = (r.predicted_risk_level or "unknown").lower()
        if pred not in matrix[ref]:
            pred = "unknown"
        matrix[ref][pred] += 1
        valid_count += 1
        if ref == pred:
            exact_matches += 1
        if ref == "high":
            high_total += 1
            if pred in {"low", "medium"}:
                high_underestimated += 1
                high_underestimated_tasks.append(it.external_id)

    return {
        "n_with_independent_risk_labels": valid_count,
        "exact_match_rate_pct": round((exact_matches / valid_count) * 100.0, 2) if valid_count else None,
        "confusion_matrix": matrix,
        "high_risk_total": high_total,
        "high_risk_underestimated_count": high_underestimated,
        "high_risk_underestimation_rate_pct": (
            round((high_underestimated / high_total) * 100.0, 2) if high_total else None
        ),
        "high_risk_underestimated_tasks": high_underestimated_tasks,
    }


def analyze_comparison_group(
    db: Session,
    comparison_group_id: str,
    *,
    non_inferiority_margin_pp: Optional[float] = None,
    bootstrap_seed: int = 42,
) -> Optional[Dict[str, Any]]:
    """Costruisce il report analitico completo per un `comparison_group_id` selezionato."""
    exps = (
        db.execute(
            select(Experiment)
            .where(Experiment.comparison_group_id == comparison_group_id)
            .order_by(Experiment.created_at.asc())
        )
        .scalars()
        .all()
    )
    if not exps:
        return None

    ds = db.get(Dataset, exps[0].dataset_id)
    items = (
        db.execute(select(DatasetItem).where(DatasetItem.dataset_id == exps[0].dataset_id))
        .scalars()
        .all()
    )
    items_by_id = {it.id: it for it in items}

    exp_ids = [e.id for e in exps]
    all_runs = (
        db.execute(select(Run).where(Run.experiment_id.in_(exp_ids)).order_by(Run.started_at.asc()))
        .scalars()
        .all()
    )
    run_ids = [r.id for r in all_runs]
    decisions = (
        db.execute(select(AgentDecision).where(AgentDecision.run_id.in_(run_ids))).scalars().all()
        if run_ids
        else []
    )
    decisions_by_run = {d.run_id: d for d in decisions}

    runs_by_exp: Dict[str, List[Run]] = {e.id: [] for e in exps}
    for r in all_runs:
        if r.experiment_id in runs_by_exp:
            runs_by_exp[r.experiment_id].append(r)

    cond_summaries: Dict[str, Dict[str, Any]] = {}
    runs_by_cond_and_item: Dict[str, Dict[str, Run]] = {}

    for e in exps:
        code = e.condition_code or strategy_to_condition_code(e.strategy, e.router_mode or "hybrid_default")
        e_runs = runs_by_exp[e.id]
        cond_summaries[code] = _summarize_condition(e, e_runs, decisions_by_run)
        runs_by_cond_and_item[code] = {
            r.dataset_item_id: r for r in e_runs if r.dataset_item_id is not None
        }

    # Contabilità separata tra stima end-to-end (1x proposta comune per condizione) e spesa effettiva del pilot
    seen_shared_proposals: Dict[str, Tuple[int, Optional[float]]] = {}
    actual_incremental_tokens = 0
    actual_incremental_cost = 0.0
    has_real_cost = False
    for r in all_runs:
        inc_t = _incremental_tokens(r)
        if inc_t is not None:
            actual_incremental_tokens += inc_t
        if r.shared_proposal_id and r.shared_proposal_id not in seen_shared_proposals:
            pt = int(r.proposal_input_tokens or 0) + int(r.proposal_output_tokens or 0)
            pc = (
                float(r.proposal_cost_usd)
                if (not is_mock_provider(r.provider, r.measurement_source) and r.proposal_cost_usd is not None)
                else None
            )
            seen_shared_proposals[r.shared_proposal_id] = (pt, pc)
        if not is_mock_provider(r.provider, r.measurement_source) and r.cost_usd is not None:
            has_real_cost = True
            prop_c = float(r.proposal_cost_usd or 0.0) if r.shared_proposal_id else 0.0
            actual_incremental_cost += max(0.0, float(r.cost_usd) - prop_c)

    shared_prop_tokens = sum(v[0] for v in seen_shared_proposals.values())
    shared_prop_cost = sum(v[1] for v in seen_shared_proposals.values() if v[1] is not None)

    paired_comparisons: Dict[str, Any] = {}
    if "B" in runs_by_cond_and_item and "C" in runs_by_cond_and_item:
        paired_comparisons["B_vs_C_routing_efficiency"] = _compare_pair(
            "C_minus_B",
            runs_by_cond_and_item["B"],
            runs_by_cond_and_item["C"],
            items_by_id,
            seed=bootstrap_seed,
            non_inferiority_margin_pp=non_inferiority_margin_pp,
        )
    if "C" in runs_by_cond_and_item and "D" in runs_by_cond_and_item:
        paired_comparisons["C_vs_D_verification_value"] = _analyze_verification_c_vs_d(
            runs_by_cond_and_item["C"],
            runs_by_cond_and_item["D"],
            items_by_id,
            decisions_by_run,
            seed=bootstrap_seed + 10,
        )
    if "A" in runs_by_cond_and_item and "D" in runs_by_cond_and_item:
        paired_comparisons["A_vs_D_overall_benefit"] = _compare_pair(
            "D_minus_A",
            runs_by_cond_and_item["A"],
            runs_by_cond_and_item["D"],
            items_by_id,
            seed=bootstrap_seed + 20,
        )
    if "E" in runs_by_cond_and_item and "D" in runs_by_cond_and_item:
        paired_comparisons["E_vs_D_simulation_vs_full"] = _compare_pair(
            "D_minus_E",
            runs_by_cond_and_item["E"],
            runs_by_cond_and_item["D"],
            items_by_id,
            seed=bootstrap_seed + 30,
        )
    if "D" in runs_by_cond_and_item and "D_oracle" in runs_by_cond_and_item:
        paired_comparisons["D_vs_D_oracle_router_gap"] = _compare_pair(
            "D_oracle_minus_D",
            runs_by_cond_and_item["D"],
            runs_by_cond_and_item["D_oracle"],
            items_by_id,
            seed=bootstrap_seed + 40,
        )

    router_eval_runs = []
    for key in ("D", "C"):
        if key in runs_by_cond_and_item:
            router_eval_runs = list(runs_by_cond_and_item[key].values())
            break

    is_demo_any = any(is_mock_provider(e.provider) for e in exps)

    return {
        "comparison_group_id": comparison_group_id,
        "dataset_id": exps[0].dataset_id,
        "dataset_name": ds.name if ds else None,
        "paired_protocol": bool(exps[0].paired_protocol),
        "random_seed": exps[0].random_seed,
        "is_demo_smoke_test": is_demo_any,
        "scientific_validity_warning": (
            "SMOKE TEST TECNICO (MockProvider): escluso dai risultati scientifici."
            if is_demo_any
            else "Campione pilota: valutare ampiezza degli intervalli al 95%; un risultato inconcludente non dimostra equivalenza."
        ),
        "conditions": cond_summaries,
        "paired_comparisons": paired_comparisons,
        "router_evaluation": _evaluate_router_confusion(router_eval_runs, items_by_id),
        "pilot_spend_accounting": {
            "paired_shared_proposals_count": len(seen_shared_proposals),
            "shared_proposal_tokens_once": shared_prop_tokens,
            "incremental_tokens_across_conditions": actual_incremental_tokens,
            "actual_pilot_total_tokens": shared_prop_tokens + actual_incremental_tokens,
            "shared_proposal_cost_usd_once": round(shared_prop_cost, 6) if has_real_cost else None,
            "actual_pilot_total_cost_usd": round(shared_prop_cost + actual_incremental_cost, 6) if has_real_cost else None,
            "note": (
                "Le stime end-to-end di ciascuna condizione includono 1x la proposta comune; "
                "la spesa effettiva del pilot conta la proposta congelata una sola volta per task."
            ),
        },
    }
