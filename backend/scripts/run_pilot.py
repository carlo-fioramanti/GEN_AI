"""Runner CLI riproducibile per smoke test mock, stima pre-esecuzione (dry-run) e pilot reale P4.

Garanzie metodologiche e di sicurezza:
- MAI sostituire silenziosamente un provider reale con MockProvider (`--mode real-pilot` esce con errore
  esplicito se manca configurazione reale o `--confirm-real-spend`).
- MAI stampare o scrivere segreti (`LLM_API_KEY`, `.env`) in stdout, manifest, CSV o JSONL.
- Esclude esplicitamente gli smoke test mock dai risultati scientifici (`excluded_from_scientific_results=True`).
- Protocollo appaiato: 1 proposta iniziale congelata per task, router congelato tra C e D,
  randomizzazione con seed registrato e separazione tra spesa effettiva del pilot e stima end-to-end.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

# Garantisce import di `app.*` indipendentemente dalla working directory
BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.database import Base, SessionLocal, configure_database, init_db  # noqa: E402
from app.models import AgentDecision, Dataset, DatasetItem, Experiment, Run  # noqa: E402
from app.providers.real_provider import KNOWN_PRICING_PER_MILLION  # noqa: E402
from app.schemas import DatasetImportRequest, ExperimentCompareRequest  # noqa: E402
from app.services.dataset_service import create_demo_dataset, get_dataset_summary, import_dataset  # noqa: E402
from app.services.evaluation_analysis import analyze_comparison_group  # noqa: E402
from app.services.experiment_service import experiment_runner  # noqa: E402


CONDITION_MAP = {
    "A": "direct",
    "B": "always",
    "C": "adaptive_no_verify",
    "D": "adaptive",
    "E": "simulate",
    "verify_all": "verify",
}

# Profili medi conservativi per la stima pre-esecuzione (token input/output per chiamata ruolo)
ROLE_TOKEN_ESTIMATES = {
    "coding_agent": (900, 550),
    "difficulty_estimator": (350, 90),
    "reviewer_a": (1200, 320),
    "reviewer_b": (1200, 320),
    "simulator_agent": (1100, 300),
    "judge": (1800, 350),
}


def _git_info() -> Dict[str, Optional[str]]:
    def _run(args: List[str]) -> Optional[str]:
        try:
            out = subprocess.check_output(
                ["git", "-C", str(REPO_ROOT), *args],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=5,
            )
            return out.strip()
        except Exception:
            return None

    return {
        "branch": _run(["rev-parse", "--abbrev-ref", "HEAD"]),
        "commit_sha": _run(["rev-parse", "HEAD"]),
        "short_sha": _run(["rev-parse", "--short", "HEAD"]),
    }


def _model_price(model: str) -> Optional[tuple[float, float]]:
    key = model.strip().lower()
    for known, prices in KNOWN_PRICING_PER_MILLION.items():
        if key == known or key.startswith(f"{known}-"):
            return prices
    return None


def compute_pre_execution_estimate(
    *,
    n_tasks: int,
    risk_mix: Dict[str, int],
    conditions: List[str],
    include_oracle: bool,
    router_mode: str,
    paired_protocol: bool,
    debate_rounds: int,
    model: str,
    max_budget_usd: float,
    replicates: int = 1,
) -> Dict[str, Any]:
    """Calcola stima trasparente pre-esecuzione di run, chiamate LLM, token e costo USD."""
    low_n = risk_mix.get("low", n_tasks // 3)
    med_n = risk_mix.get("medium", n_tasks // 3)
    high_n = risk_mix.get("high", n_tasks - low_n - med_n)
    total_task_reps = n_tasks * replicates

    all_conds = list(conditions)
    if include_oracle and "D_oracle" not in all_conds:
        all_conds.append("D_oracle")

    price = _model_price(model)

    def _cost(inp: int, out: int) -> Optional[float]:
        if price is None:
            return None
        return round((inp / 1_000_000.0) * price[0] + (out / 1_000_000.0) * price[1], 4)

    def _call_tokens(role: str, count: int) -> tuple[int, int]:
        i_t, o_t = ROLE_TOKEN_ESTIMATES[role]
        return i_t * count, o_t * count

    per_condition_e2e: Dict[str, Any] = {}
    incremental_calls_total = 0
    incremental_inp_total = 0
    incremental_out_total = 0

    uses_llm_router = router_mode in {"llm", "hybrid_default"}
    # Con protocollo appaiato la proposta iniziale (coding_agent) è generata 1 sola volta per task/replica;
    # se il router LLM è congelato tra C e D, anche difficulty_estimator gira 1 volta per coppia C/D.
    shared_proposal_calls = total_task_reps if paired_protocol else 0
    shared_prop_inp, shared_prop_out = _call_tokens("coding_agent", shared_proposal_calls)
    shared_router_calls = total_task_reps if (paired_protocol and uses_llm_router and ("C" in all_conds or "D" in all_conds)) else 0
    shared_router_inp, shared_router_out = _call_tokens("difficulty_estimator", shared_router_calls)

    for cond in all_conds:
        # Chiamate end-to-end teoriche per la singola condizione (1x proposta comune inclusa)
        prop_c = total_task_reps
        r_calls = total_task_reps if (uses_llm_router and cond in {"C", "D"}) else 0
        if cond == "A":
            rev_tasks, sim_tasks, judge_tasks, ver_tasks = 0, 0, 0, 0
        elif cond == "B":
            rev_tasks, sim_tasks, judge_tasks, ver_tasks = total_task_reps, 0, total_task_reps, 0
        elif cond == "C":
            rev_tasks = (med_n + high_n) * replicates
            sim_tasks, judge_tasks, ver_tasks = 0, rev_tasks, 0
        elif cond in {"D", "D_oracle"}:
            rev_tasks = (med_n + high_n) * replicates
            sim_tasks, judge_tasks = 0, rev_tasks
            ver_tasks = high_n * replicates
        elif cond == "E":
            rev_tasks, sim_tasks, judge_tasks, ver_tasks = 0, total_task_reps, total_task_reps, 0
        elif cond == "verify_all":
            rev_tasks, sim_tasks, judge_tasks, ver_tasks = total_task_reps, 0, total_task_reps, total_task_reps
        else:
            rev_tasks = sim_tasks = judge_tasks = ver_tasks = 0

        rev_calls = rev_tasks * (2 * debate_rounds)  # reviewer_a + reviewer_b per round
        sim_calls = sim_tasks
        judge_calls = judge_tasks
        e2e_calls = prop_c + r_calls + rev_calls + sim_calls + judge_calls

        inp_e2e, out_e2e = 0, 0
        for role, cnt in (
            ("coding_agent", prop_c),
            ("difficulty_estimator", r_calls),
            ("reviewer_a", rev_tasks * debate_rounds),
            ("reviewer_b", rev_tasks * debate_rounds),
            ("simulator_agent", sim_calls),
            ("judge", judge_calls),
        ):
            i_t, o_t = _call_tokens(role, cnt)
            inp_e2e += i_t
            out_e2e += o_t

        # Calcolo incrementale effettivo del pilot
        inc_prop = 0 if paired_protocol else prop_c
        inc_r = 0 if (paired_protocol and cond in {"C", "D"} and uses_llm_router) else r_calls
        inc_calls = inc_prop + inc_r + rev_calls + sim_calls + judge_calls
        inc_inp = inp_e2e - (shared_prop_inp if paired_protocol else 0) - (
            shared_router_inp if (paired_protocol and cond in {"C", "D"} and uses_llm_router) else 0
        )
        inc_out = out_e2e - (shared_prop_out if paired_protocol else 0) - (
            shared_router_out if (paired_protocol and cond in {"C", "D"} and uses_llm_router) else 0
        )

        incremental_calls_total += inc_calls
        incremental_inp_total += max(0, inc_inp)
        incremental_out_total += max(0, inc_out)

        per_condition_e2e[cond] = {
            "runs": total_task_reps,
            "estimated_llm_calls_e2e": e2e_calls,
            "sandbox_verifications": ver_tasks,
            "estimated_input_tokens_e2e": inp_e2e,
            "estimated_output_tokens_e2e": out_e2e,
            "estimated_total_tokens_e2e": inp_e2e + out_e2e,
            "estimated_cost_usd_e2e": _cost(inp_e2e, out_e2e),
            "estimated_cost_per_task_usd_e2e": (
                round(_cost(inp_e2e, out_e2e) / total_task_reps, 6)
                if _cost(inp_e2e, out_e2e) is not None and total_task_reps > 0
                else None
            ),
        }

    actual_calls = shared_proposal_calls + shared_router_calls + incremental_calls_total
    actual_inp = shared_prop_inp + shared_router_inp + incremental_inp_total
    actual_out = shared_prop_out + shared_router_out + incremental_out_total
    actual_cost = _cost(actual_inp, actual_out)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": model,
        "pricing_per_1m_usd": {"input": price[0], "output": price[1]} if price else None,
        "n_distinct_tasks": n_tasks,
        "replicates": replicates,
        "risk_composition": {"low": low_n, "medium": med_n, "high": high_n},
        "composition_note": (
            "Il campione bilanciato (es. 10/10/10) stima le prestazioni su quella composizione; "
            "non rappresenta necessariamente la distribuzione naturale in produzione."
        ),
        "conditions": all_conds,
        "router_mode": router_mode,
        "paired_protocol": paired_protocol,
        "debate_rounds": debate_rounds,
        "total_logical_runs": total_task_reps * len(all_conds),
        "per_condition_end_to_end_estimates": per_condition_e2e,
        "actual_pilot_spend_estimate": {
            "shared_proposal_calls_once": shared_proposal_calls,
            "shared_router_calls_once": shared_router_calls,
            "total_estimated_llm_calls": actual_calls,
            "total_estimated_input_tokens": actual_inp,
            "total_estimated_output_tokens": actual_out,
            "total_estimated_tokens": actual_inp + actual_out,
            "total_estimated_cost_usd": actual_cost,
            "max_budget_cap_usd": max_budget_usd,
            "within_budget": (actual_cost <= max_budget_usd) if actual_cost is not None else None,
        },
        "limits_and_stop_criteria": {
            "max_run_duration_seconds": 90,
            "max_tokens_per_run": 16000,
            "max_refinement_cycles": 0,
            "verification_timeout_seconds": 25,
            "stop_if_operational_failure_rate_gt_pct": 15.0,
            "stop_if_cumulative_spend_usd_gt": max_budget_usd,
            "stop_on_unexpected_secret_or_sandbox_escape": True,
        },
    }


async def _run_comparison_and_export(
    *,
    mode: str,
    dataset_file: Optional[Path],
    split_filter: str,
    max_items: int,
    conditions: List[str],
    include_oracle: bool,
    router_mode: str,
    paired_protocol: bool,
    seed: int,
    enable_sandbox: bool,
    output_dir: Path,
    non_inferiority_margin_pp: Optional[float],
) -> Dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    db_path = output_dir / "pilot_run.db"
    if db_path.exists():
        db_path.unlink()

    if mode == "smoke-mock":
        os.environ["LLM_PROVIDER"] = "mock"
        os.environ["LLM_API_KEY"] = ""
        os.environ["MOCK_STREAM_DELAY_SECONDS"] = "0"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    os.environ["ENABLE_SANDBOX_VERIFICATION"] = "true" if enable_sandbox else "false"
    get_settings.cache_clear()
    settings = get_settings()

    engine = configure_database(settings.database_url)
    Base.metadata.drop_all(bind=engine)
    init_db()

    strategies = [CONDITION_MAP[c] for c in conditions if c in CONDITION_MAP]

    with SessionLocal() as db:
        if dataset_file is not None:
            raw = dataset_file.read_text(encoding="utf-8")
            fmt = "json" if dataset_file.suffix.lower() == ".json" else "jsonl"
            ds_detail = import_dataset(
                db,
                DatasetImportRequest(
                    name=f"Pilot Dataset ({dataset_file.name})",
                    description=f"Importato da {dataset_file.name}",
                    format=fmt,
                    raw_content=raw,
                    source_name=dataset_file.name,
                    strict_split_isolation=True,
                ),
                is_demo=(mode == "smoke-mock"),
            )
            dataset_id = ds_detail.dataset.id
            dataset_name = ds_detail.dataset.name
            ds_summary = get_dataset_summary(db, dataset_id)
        else:
            ds_detail = create_demo_dataset(db)
            dataset_id = ds_detail.dataset.id
            dataset_name = ds_detail.dataset.name
            ds_summary = get_dataset_summary(db, dataset_id)

        cmp_out = experiment_runner.start_comparison(
            db,
            ExperimentCompareRequest(
                name=f"Pilot {mode} (seed={seed})",
                dataset_id=dataset_id,
                strategies=strategies,  # type: ignore[arg-type]
                router_mode=router_mode,  # type: ignore[arg-type]
                include_oracle_control=include_oracle,
                split_filter=split_filter,  # type: ignore[arg-type]
                max_items=max_items,
                max_refinement_cycles=0,
                paired_protocol=paired_protocol,
                random_seed=seed,
            ),
        )
        group_id = cmp_out.comparison_group_id
        exp_ids = [e.id for e in cmp_out.experiments]

    # Attendi completamento di tutti gli esperimenti nel gruppo
    while True:
        await asyncio.sleep(0.05)
        with SessionLocal() as db:
            exps = db.execute(select(Experiment).where(Experiment.id.in_(exp_ids))).scalars().all()
            if all(e.status in {"completed", "failed", "cancelled"} for e in exps):
                break

    # Estrai risultati completi privi di segreti
    with SessionLocal() as db:
        analysis = analyze_comparison_group(
            db,
            group_id,
            non_inferiority_margin_pp=non_inferiority_margin_pp,
            bootstrap_seed=seed,
        )
        exps = (
            db.execute(select(Experiment).where(Experiment.id.in_(exp_ids)).order_by(Experiment.created_at.asc()))
            .scalars()
            .all()
        )
        exp_by_id = {e.id: e for e in exps}
        items = db.execute(select(DatasetItem).where(DatasetItem.dataset_id == dataset_id)).scalars().all()
        items_by_id = {it.id: it for it in items}
        runs = (
            db.execute(select(Run).where(Run.experiment_id.in_(exp_ids)).order_by(Run.started_at.asc()))
            .scalars()
            .all()
        )
        decisions = (
            db.execute(select(AgentDecision).where(AgentDecision.run_id.in_([r.id for r in runs]))).scalars().all()
            if runs
            else []
        )
        dec_by_run = {d.run_id: d for d in decisions}

        rows: List[Dict[str, Any]] = []
        for r in runs:
            exp = exp_by_id.get(r.experiment_id or "")
            it = items_by_id.get(r.dataset_item_id or "")
            dec = dec_by_run.get(r.id)
            steps = json.loads(r.executed_steps_json or "[]")
            rows.append(
                {
                    "comparison_group_id": group_id,
                    "experiment_id": r.experiment_id,
                    "run_id": r.id,
                    "origin": r.origin,
                    "condition_code": r.condition_code or (exp.condition_code if exp else None),
                    "configured_strategy": r.configured_strategy,
                    "requested_strategy": r.requested_strategy,
                    "selected_strategy": r.selected_strategy,
                    "fallback_reason": r.fallback_reason,
                    "router_mode": r.router_mode,
                    "task_external_id": it.external_id if it else None,
                    "split": it.split if it else None,
                    "scenario_group": it.scenario_group if it else None,
                    "original_difficulty_label": it.original_difficulty_label if it else None,
                    "derived_difficulty_hint": it.difficulty_hint if it else None,
                    "reference_risk_level": r.reference_risk_level or (it.risk_level if it else None),
                    "predicted_risk_level": r.predicted_risk_level,
                    "admissibility_label": it.admissibility_label if it else None,
                    "shared_proposal_id": r.shared_proposal_id,
                    "execution_order": r.execution_order,
                    "random_seed": r.random_seed,
                    "status": r.status,
                    "provider": r.provider,
                    "model": r.model,
                    "measurement_source": r.measurement_source,
                    "executed_steps": steps,
                    "verification_status": dec.verification_status if dec else None,
                    "judge_verdict": dec.judge_verdict if dec else None,
                    "predicted_correctness": r.predicted_correctness,
                    "evaluation_method": r.evaluation_method,
                    "input_tokens": r.input_tokens,
                    "output_tokens": r.output_tokens,
                    "total_tokens": (
                        int(r.input_tokens or 0) + int(r.output_tokens or 0)
                        if (r.input_tokens is not None or r.output_tokens is not None)
                        else None
                    ),
                    "proposal_tokens": (
                        int(r.proposal_input_tokens or 0) + int(r.proposal_output_tokens or 0)
                        if (r.proposal_input_tokens is not None or r.proposal_output_tokens is not None)
                        else None
                    ),
                    "cost_usd": r.cost_usd if r.provider != "mock" else None,
                    "latency_ms": r.latency_ms,
                    "error": r.error,
                }
            )

        task_manifest = [
            {
                "external_id": it.external_id,
                "split": it.split,
                "scenario_group": it.scenario_group,
                "entry_point": it.entry_point,
                "original_difficulty_label": it.original_difficulty_label,
                "derived_difficulty_hint": it.difficulty_hint,
                "risk_level": it.risk_level,
                "admissibility_label": it.admissibility_label,
                "label_provenance": it.label_provenance,
                "rubric_version": it.rubric_version,
                "review_status": it.review_status,
                "has_public_verifier_checks": bool(it.verifier_checks_code and it.verifier_checks_code.strip()),
                "has_reserved_unit_tests": bool(it.test_code and it.test_code.strip()),
            }
            for it in items[:max_items]
        ]

    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "excluded_from_scientific_results": mode == "smoke-mock",
        "git": _git_info(),
        "provider": settings.llm_provider,
        "model": settings.llm_model,
        "enable_sandbox_verification": enable_sandbox,
        "paired_protocol": paired_protocol,
        "random_seed": seed,
        "router_mode": router_mode,
        "conditions": conditions + (["D_oracle"] if include_oracle else []),
        "split_filter": split_filter,
        "dataset": {
            "id": dataset_id,
            "name": dataset_name,
            "source_file": str(dataset_file.name) if dataset_file else "builtin_demo_5_tasks",
            "distribution_summary": ds_summary.model_dump() if ds_summary else None,
        },
        "tasks": task_manifest,
        "comparison_group_id": group_id,
    }

    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    (output_dir / "analysis.json").write_text(json.dumps(analysis, indent=2, ensure_ascii=False), encoding="utf-8")

    jsonl_lines = [json.dumps(row, ensure_ascii=False) for row in rows]
    (output_dir / "results.jsonl").write_text("\n".join(jsonl_lines) + "\n", encoding="utf-8")

    csv_path = output_dir / "results.csv"
    if rows:
        fieldnames = list(rows[0].keys())
        with csv_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                flat = dict(row)
                flat["executed_steps"] = "|".join(row["executed_steps"])
                writer.writerow(flat)

    engine.dispose()
    if db_path.exists():
        try:
            db_path.unlink()
        except OSError:
            pass
    return {"manifest": manifest, "analysis": analysis, "row_count": len(rows)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Runner riproducibile P4 per AgentDebate (GEN_AI).")
    parser.add_argument(
        "--mode",
        choices=["smoke-mock", "dry-run-estimate", "real-pilot"],
        required=True,
        help="smoke-mock: test tecnico locale mock; dry-run-estimate: stima costi/chiamate; real-pilot: esecuzione reale.",
    )
    parser.add_argument("--config", type=Path, default=None, help="File JSON di configurazione pilot.")
    parser.add_argument("--dataset-file", type=Path, default=None, help="File dataset JSON/JSONL.")
    parser.add_argument("--split", choices=["all", "dev", "eval", "test"], default="all")
    parser.add_argument("--max-items", type=int, default=5)
    parser.add_argument("--conditions", type=str, default="A,B,C,D,E")
    parser.add_argument("--include-oracle", action="store_true", default=True)
    parser.add_argument("--no-oracle", dest="include_oracle", action="store_false")
    parser.add_argument("--router-mode", choices=["hybrid_default", "rules", "llm"], default="rules")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--enable-sandbox", action="store_true", default=False)
    parser.add_argument("--non-inferiority-margin-pp", type=float, default=None)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--confirm-real-spend",
        action="store_true",
        default=False,
        help="Obbligatorio con --mode real-pilot per confermare esplicitamente spesa e invio dati al provider LLM.",
    )
    args = parser.parse_args()

    cfg: Dict[str, Any] = {}
    if args.config and args.config.exists():
        cfg = json.loads(args.config.read_text(encoding="utf-8"))

    conditions = [c.strip() for c in (cfg.get("conditions") or args.conditions.split(",")) if c.strip()]
    router_mode = cfg.get("router_mode", args.router_mode)
    seed = int(cfg.get("random_seed", args.seed))
    paired = bool(cfg.get("paired_protocol", True))
    include_oracle = bool(cfg.get("include_oracle_control", args.include_oracle))
    non_inf = cfg.get("non_inferiority_margin_pp", args.non_inferiority_margin_pp)

    if args.mode == "dry-run-estimate":
        n_tasks = int(cfg.get("n_distinct_tasks", 30))
        risk_mix = cfg.get("risk_composition", {"low": 10, "medium": 10, "high": 10})
        model = str(cfg.get("model", "gpt-4o-mini"))
        max_budget = float(cfg.get("max_budget_usd", 2.0))
        debate_rounds = int(cfg.get("debate_rounds", 2))
        estimate = compute_pre_execution_estimate(
            n_tasks=n_tasks,
            risk_mix=risk_mix,
            conditions=conditions,
            include_oracle=include_oracle,
            router_mode=router_mode,
            paired_protocol=paired,
            debate_rounds=debate_rounds,
            model=model,
            max_budget_usd=max_budget,
            replicates=int(cfg.get("replicates", 1)),
        )
        args.output_dir.mkdir(parents=True, exist_ok=True)
        out_file = args.output_dir / "dry_run_estimate.json"
        out_file.write_text(json.dumps(estimate, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(estimate, indent=2, ensure_ascii=False))
        return 0

    if args.mode == "real-pilot":
        get_settings.cache_clear()
        settings = get_settings()
        if settings.llm_provider.lower() == "mock" or not settings.llm_api_key.strip():
            print(
                "ERRORE BLOCCANTE: --mode real-pilot richiede LLM_PROVIDER=openai_compatible e LLM_API_KEY "
                "configurati lato server (.env). Il runner NON sostituisce mai silenziosamente un provider reale con MockProvider.",
                file=sys.stderr,
            )
            return 2
        if args.dataset_file is None:
            print(
                "ERRORE BLOCCANTE: --mode real-pilot richiede --dataset-file con dataset annotato esterno "
                "(il dataset demo da 5 task e' riservato allo smoke test tecnico).",
                file=sys.stderr,
            )
            return 2

        n_tasks = int(cfg.get("n_distinct_tasks", args.max_items))
        estimate = compute_pre_execution_estimate(
            n_tasks=n_tasks,
            risk_mix=cfg.get("risk_composition", {"low": n_tasks // 3, "medium": n_tasks // 3, "high": n_tasks - 2 * (n_tasks // 3)}),
            conditions=conditions,
            include_oracle=include_oracle,
            router_mode=router_mode,
            paired_protocol=paired,
            debate_rounds=int(cfg.get("debate_rounds", 2)),
            model=settings.llm_model,
            max_budget_usd=float(cfg.get("max_budget_usd", 2.0)),
            replicates=int(cfg.get("replicates", 1)),
        )
        print("=== STIMA PRE-ESECUZIONE PILOT REALE ===")
        print(json.dumps(estimate, indent=2, ensure_ascii=False))
        if not args.confirm_real_spend:
            print(
                "\nBLOCCATO IN ATTESA DI AUTORIZZAZIONE: verifica stima di chiamate, token, costo e invio dati, "
                "poi riesegui aggiungendo --confirm-real-spend.",
                file=sys.stderr,
            )
            return 3

    res = asyncio.run(
        _run_comparison_and_export(
            mode=args.mode,
            dataset_file=args.dataset_file,
            split_filter=str(cfg.get("split_filter", args.split)),
            max_items=int(cfg.get("max_items", args.max_items)),
            conditions=conditions,
            include_oracle=include_oracle,
            router_mode=router_mode,
            paired_protocol=paired,
            seed=seed,
            enable_sandbox=bool(cfg.get("enable_sandbox", args.enable_sandbox)),
            output_dir=args.output_dir,
            non_inferiority_margin_pp=non_inf,
        )
    )
    print(
        f"Completato ({args.mode}): {res['row_count']} righe esportate in {args.output_dir} "
        f"(excluded_from_scientific_results={res['manifest']['excluded_from_scientific_results']})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
