"""Orchestratore asincrono della pipeline multi-agente di AgentDebate.

Supporta sia:
- Run interattive di Chat (`conversation_id != None`)
- Run standalone di Esperimenti su Dataset (`conversation_id == None`, zero conversazioni fittizie!)

Inoltre:
- Registra separatamente `configured_strategy`, `requested_strategy`, `selected_strategy` e `fallback_reason`.
- Valuta i task di dataset con test unitari reali (`evaluation_method="unit_tests"`, Pass@1 in temp dir con env sanitizzato)
  distinguendoli chiaramente dal fallback `keyword_heuristic`.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import AGENT_DISPLAY_NAMES, Settings, get_settings
from app.database import SessionLocal
from app.models import (
    AgentDecision,
    AppSettingsRecord,
    Dataset,
    DatasetItem,
    Message,
    PatchArtifact,
    Run,
)
from app.providers import get_llm_provider
from app.providers.base import (
    CodingResult,
    DifficultyResult,
    JudgeResult,
    ProviderError,
    RepoContext,
    SimulationResult,
    UsageStats,
)
from app.services.event_bus import event_bus
from app.services.patch_analyzer import PatchAnalysisResult, analyze_unified_diff
from app.services.repo_service import (
    IsolatedDiffResult,
    build_isolated_unified_diff,
    load_repo_context,
    resolve_authorized_repo_path,
)
from app.services.router_service import decide_route, estimate_rules_risk, get_router_policy
from app.services.verification_service import (
    VerificationReport,
    run_dataset_unit_tests,
    run_isolated_verification,
)


class RunCancelledException(Exception):
    """Segnala l'interruzione cooperativa della run richiesta dall'utente."""


@dataclass
class FrozenTaskProposal:
    """Proposta iniziale e decisione di instradamento congelate per confronti appaiati (A/B/C/D/E)."""

    shared_proposal_id: str
    coding_result: CodingResult
    difficulty_result: DifficultyResult
    diff_result: Optional[IsolatedDiffResult]
    patch_analysis: PatchAnalysisResult
    frozen_risk_level: str
    router_mode: str
    proposal_usage: UsageStats
    proposal_latency_ms: int
    repo_context: Optional[RepoContext] = None
    repo_path: Optional[Path] = None


class RunOrchestrator:
    """Gestisce l'esecuzione in background delle run e la loro cancellazione."""

    def __init__(self) -> None:
        self._active_tasks: Dict[str, asyncio.Task[None]] = {}
        self._cancel_flags: Dict[str, asyncio.Event] = {}

    def start_run_background(self, run_id: str) -> asyncio.Task[None]:
        cancel_flag = asyncio.Event()
        self._cancel_flags[run_id] = cancel_flag
        task = asyncio.create_task(self._execute_run_wrapper(run_id, cancel_flag))
        self._active_tasks[run_id] = task
        return task

    def start_refinement_background(self, run_id: str) -> asyncio.Task[None]:
        cancel_flag = asyncio.Event()
        self._cancel_flags[run_id] = cancel_flag
        task = asyncio.create_task(self._execute_refinement_wrapper(run_id, cancel_flag))
        self._active_tasks[run_id] = task
        return task

    async def execute_run_inline(
        self,
        run_id: str,
        cancel_flag: Optional[asyncio.Event] = None,
        frozen_proposal: Optional[FrozenTaskProposal] = None,
    ) -> None:
        flag = cancel_flag or asyncio.Event()
        self._cancel_flags[run_id] = flag
        await self._execute_run_wrapper(run_id, flag, frozen_proposal=frozen_proposal)

    async def generate_frozen_proposal(
        self,
        prompt: str,
        *,
        project_id: Optional[str] = None,
        router_mode: str = "hybrid_default",
    ) -> FrozenTaskProposal:
        """Genera UNA sola volta proposta iniziale, patch diff e livello di rischio congelato per protocollo appaiato."""
        settings = get_settings()
        provider = get_llm_provider(settings)
        start_mono = time.monotonic()

        repo_context: Optional[RepoContext] = None
        repo_path: Optional[Path] = None
        with SessionLocal() as db:
            policy = get_router_policy(db)
            if project_id:
                _, repo_path = resolve_authorized_repo_path(db, project_id, settings)
                repo_context = load_repo_context(db, project_id, settings, query_hint=prompt)

        proposal_usage = UsageStats(
            input_tokens=0,
            output_tokens=0,
            cost_usd=None,
            measurement_source="mock" if provider.is_demo else "provider_reported",
        )

        if router_mode == "rules":
            coding_result = await provider.run_coding_agent(prompt, [], repo_context, on_delta=None)
            proposal_usage.add(coding_result.usage)
            difficulty_result: Optional[DifficultyResult] = None
        else:
            coding_task = asyncio.create_task(
                provider.run_coding_agent(prompt, [], repo_context, on_delta=None)
            )
            estimator_task = asyncio.create_task(provider.estimate_difficulty(prompt, repo_context))
            coding_result, difficulty_result = await asyncio.gather(coding_task, estimator_task)
            proposal_usage.add(coding_result.usage)
            proposal_usage.add(difficulty_result.usage)

        diff_result: Optional[IsolatedDiffResult] = None
        if repo_path is not None and coding_result.proposed_files:
            diff_result = await asyncio.to_thread(
                build_isolated_unified_diff, repo_path, coding_result.proposed_files
            )
            if diff_result.status == "proposed" and diff_result.diff:
                patch_analysis = analyze_unified_diff(
                    diff_result.diff,
                    sensitive_patterns=policy.sensitive_path_patterns,
                    has_repository=True,
                )
            else:
                patch_analysis = PatchAnalysisResult(status="empty")
        elif repo_path is not None:
            patch_analysis = PatchAnalysisResult(status="empty")
        else:
            patch_analysis = PatchAnalysisResult(status="not_applicable")

        if router_mode == "rules" or difficulty_result is None:
            r_lvl, r_reason, _ = estimate_rules_risk(prompt, patch_analysis, policy)
            difficulty_result = DifficultyResult(
                difficulty=r_lvl,
                reason=r_reason,
                score=None,
                usage=UsageStats(
                    input_tokens=0,
                    output_tokens=0,
                    cost_usd=None,
                    measurement_source="mock" if provider.is_demo else "provider_reported",
                ),
                is_demo=provider.is_demo,
            )

        base_route = decide_route(
            issue_difficulty=difficulty_result.difficulty,
            patch_analysis=patch_analysis,
            user_override="auto",
            force_verification=False,
            verification_available=True,
            policy=policy,
            allow_verification=True,
            router_mode=router_mode,
        )

        proposal_latency_ms = int((time.monotonic() - start_mono) * 1000)
        return FrozenTaskProposal(
            shared_proposal_id=f"prop_{uuid.uuid4().hex[:12]}",
            coding_result=coding_result,
            difficulty_result=difficulty_result,
            diff_result=diff_result,
            patch_analysis=patch_analysis,
            frozen_risk_level=base_route.predicted_risk_level,
            router_mode=router_mode,
            proposal_usage=proposal_usage,
            proposal_latency_ms=proposal_latency_ms,
            repo_context=repo_context,
            repo_path=repo_path,
        )

    async def _execute_refinement_wrapper(self, run_id: str, cancel_flag: asyncio.Event) -> None:
        try:
            await self._execute_refinement(run_id, cancel_flag)
        finally:
            self._active_tasks.pop(run_id, None)
            self._cancel_flags.pop(run_id, None)

    def cancel_run(self, run_id: str) -> bool:
        flag = self._cancel_flags.get(run_id)
        task = self._active_tasks.get(run_id)
        if flag is not None:
            flag.set()
        if task is not None and not task.done():
            task.cancel()
            return True
        return flag is not None

    def is_running(self, run_id: str) -> bool:
        task = self._active_tasks.get(run_id)
        return task is not None and not task.done()

    async def _execute_run_wrapper(
        self,
        run_id: str,
        cancel_flag: asyncio.Event,
        frozen_proposal: Optional[FrozenTaskProposal] = None,
    ) -> None:
        try:
            await self._execute_run(run_id, cancel_flag, frozen_proposal=frozen_proposal)
        finally:
            self._active_tasks.pop(run_id, None)
            self._cancel_flags.pop(run_id, None)

    def _check_limits(
        self,
        cancel_flag: asyncio.Event,
        start_monotonic: float,
        usage: UsageStats,
        settings: Settings,
    ) -> None:
        if cancel_flag.is_set():
            raise RunCancelledException("Esecuzione annullata dall'utente.")
        elapsed = time.monotonic() - start_monotonic
        if elapsed > settings.max_run_duration_seconds:
            raise ProviderError(
                f"Durata massima della run superata ({settings.max_run_duration_seconds}s).",
                code="duration_limit_exceeded",
            )
        total_tokens = usage.input_tokens + usage.output_tokens
        if total_tokens > settings.max_run_tokens:
            raise ProviderError(
                f"Budget massimo token per run superato ({total_tokens} > {settings.max_run_tokens}).",
                code="token_limit_exceeded",
            )
        if usage.cost_usd is not None and usage.cost_usd > settings.max_run_cost_usd:
            raise ProviderError(
                f"Budget massimo costo stimato superato (${usage.cost_usd:.4f} > ${settings.max_run_cost_usd:.2f}).",
                code="cost_limit_exceeded",
            )

    def _update_run_status(
        self,
        run_id: str,
        status: str,
        *,
        requested_strategy: Optional[str] = None,
        selected_strategy: Optional[str] = None,
        fallback_reason: Optional[str] = None,
        total_rounds: Optional[int] = None,
        refinement_count: Optional[int] = None,
        usage: Optional[UsageStats] = None,
        latency_ms: Optional[int] = None,
        error: Optional[str] = None,
        predicted_correctness: Optional[bool] = None,
        evaluation_method: Optional[str] = None,
        evaluation_details: Optional[Dict[str, Any]] = None,
        executed_steps: Optional[List[str]] = None,
        predicted_risk_level: Optional[str] = None,
        reference_risk_level: Optional[str] = None,
        shared_proposal_id: Optional[str] = None,
        proposal_usage: Optional[UsageStats] = None,
        proposal_latency_ms: Optional[int] = None,
        ended: bool = False,
    ) -> None:
        with SessionLocal() as db:
            run = db.get(Run, run_id)
            if run is None:
                return
            run.status = status
            if requested_strategy is not None:
                run.requested_strategy = requested_strategy
            if selected_strategy is not None:
                run.selected_strategy = selected_strategy
            if fallback_reason is not None:
                run.fallback_reason = fallback_reason
            if total_rounds is not None:
                run.total_rounds = total_rounds
            if refinement_count is not None:
                run.refinement_count = refinement_count
            if usage is not None:
                run.input_tokens = usage.input_tokens
                run.output_tokens = usage.output_tokens
                run.cost_usd = usage.cost_usd
                run.measurement_source = usage.measurement_source
            if latency_ms is not None:
                run.latency_ms = latency_ms
            if error is not None:
                run.error = error
            if predicted_correctness is not None:
                run.predicted_correctness = predicted_correctness
            if evaluation_method is not None:
                run.evaluation_method = evaluation_method
            if evaluation_details is not None:
                run.evaluation_details_json = json.dumps(evaluation_details, ensure_ascii=False)
            if executed_steps is not None:
                run.executed_steps_json = json.dumps(executed_steps, ensure_ascii=False)
            if predicted_risk_level is not None:
                run.predicted_risk_level = predicted_risk_level
            if reference_risk_level is not None:
                run.reference_risk_level = reference_risk_level
            if shared_proposal_id is not None:
                run.shared_proposal_id = shared_proposal_id
            if proposal_usage is not None:
                run.proposal_input_tokens = proposal_usage.input_tokens
                run.proposal_output_tokens = proposal_usage.output_tokens
                run.proposal_cost_usd = proposal_usage.cost_usd
            if proposal_latency_ms is not None:
                run.proposal_latency_ms = proposal_latency_ms
            if ended:
                run.ended_at = datetime.now(timezone.utc)
            db.commit()

    def _save_message(
        self,
        message_id: str,
        conversation_id: Optional[str],
        run_id: str,
        actor: str,
        text: str,
        status: str = "completed",
        round_index: Optional[int] = None,
    ) -> None:
        # Solo le run di Chat scrivono nella tabella `messages` delle conversazioni
        if conversation_id is None:
            return
        with SessionLocal() as db:
            msg = db.get(Message, message_id)
            display_name = AGENT_DISPLAY_NAMES.get(actor, actor)
            if msg is None:
                msg = Message(
                    id=message_id,
                    conversation_id=conversation_id,
                    run_id=run_id,
                    actor=actor,
                    display_name=display_name,
                    round_index=round_index,
                    text=text,
                    status=status,
                )
                db.add(msg)
            else:
                msg.text = text
                msg.status = status
                msg.round_index = round_index
            db.commit()

    def _get_effective_max_rounds(self, settings: Settings, policy_second_round: bool) -> int:
        with SessionLocal() as db:
            rec = db.get(AppSettingsRecord, "default")
            configured = rec.max_debate_rounds if rec else settings.max_debate_rounds
        capped = max(1, min(configured, settings.max_debate_rounds))
        if not policy_second_round:
            return 1
        return capped

    async def _evaluate_ground_truth(
        self,
        run_id: str,
        code_text: str,
        final_text: str,
        settings: Settings,
        is_demo_provider: bool,
    ) -> Tuple[Optional[bool], str, Optional[Dict[str, Any]]]:
        """Valuta la correttezza sui task di dataset distinguendo test unitari reali (Pass@1) da keyword."""
        with SessionLocal() as db:
            run = db.get(Run, run_id)
            if run is None or not run.dataset_item_id:
                return None, "none", None
            item = db.get(DatasetItem, run.dataset_item_id)
            if item is None:
                return None, "none", None
            ds = db.get(Dataset, item.dataset_id)
            is_demo_dataset = bool(ds and ds.is_demo)

            test_code = (item.test_code or "").strip()
            entry_point = item.entry_point
            expected_answer = (item.expected_answer or "").strip()
            try:
                keywords: List[str] = json.loads(item.expected_keywords_json or "[]")
            except json.JSONDecodeError:
                keywords = []

        # 1. Valutazione primaria: test unitari Python reali (Pass@1)
        # Eseguita quando la sandbox è abilitata OPPURE su codice deterministico del MockProvider + dataset demo
        if test_code:
            can_execute = settings.enable_sandbox_verification or (is_demo_provider and is_demo_dataset)
            if can_execute:
                # Preferisce il codice nella risposta finale; se assente (es. Judge changes_requested), usa Agente Code
                candidate = final_text if "```" in final_text else code_text
                report = await run_dataset_unit_tests(
                    generated_text=candidate,
                    test_code=test_code,
                    entry_point=entry_point,
                    timeout_seconds=min(settings.verification_timeout_seconds, 12),
                    settings=settings,
                )
                if report.status in {"passed", "failed"}:
                    return (
                        report.status == "passed",
                        "unit_tests",
                        {
                            "status": report.status,
                            "command": report.command,
                            "reason": report.reason,
                            "output": report.output[:600],
                        },
                    )
                return (
                    None,
                    "none",
                    {"status": report.status, "reason": report.reason},
                )

            # Con LLM reale e sandbox disabilitata non esegue codice non fidato silenziosamente
            if not keywords and not expected_answer:
                return (
                    None,
                    "none",
                    {
                        "status": "skipped",
                        "reason": "Abilita ENABLE_SANDBOX_VERIFICATION=true per eseguire i test unitari su codice LLM reale.",
                    },
                )

        # 2. Valutazione secondaria esplicitamente etichettata come euristica keyword
        if keywords or expected_answer:
            haystack = (final_text + "\n" + code_text).lower()
            if keywords:
                matched = [kw for kw in keywords if kw.strip().lower() in haystack]
                threshold = max(1, int(len(keywords) * 0.6 + 0.4))
                passed = len(matched) >= threshold
                return (
                    passed,
                    "keyword_heuristic",
                    {
                        "matched_keywords": matched,
                        "total_keywords": len(keywords),
                        "threshold": threshold,
                        "note": "Corrispondenza lessicale su parole chiave attese (non misura correttezza funzionale).",
                    },
                )
            passed = expected_answer.lower() in haystack
            return (
                passed,
                "keyword_heuristic",
                {"note": "Corrispondenza lessicale testuale (non misura correttezza funzionale)."},
            )

        return None, "none", None

    async def _execute_run(
        self,
        run_id: str,
        cancel_flag: asyncio.Event,
        frozen_proposal: Optional[FrozenTaskProposal] = None,
    ) -> None:
        settings = get_settings()
        provider = get_llm_provider(settings)
        start_monotonic = time.monotonic()
        executed_steps: List[str] = []
        total_usage = UsageStats(
            input_tokens=0,
            output_tokens=0,
            cost_usd=None,
            measurement_source="mock" if provider.is_demo else "provider_reported",
        )

        # Carica metadati della run e (solo se chat) la cronologia recente
        with SessionLocal() as db:
            run = db.get(Run, run_id)
            if run is None:
                return
            conversation_id = run.conversation_id
            project_id = run.project_id
            prompt = run.task_prompt
            debate_mode = run.debate_mode
            force_verification = bool(run.force_verification)
            configured_strategy = run.configured_strategy or "adaptive"
            router_mode = run.router_mode or "hybrid_default"
            max_refinement_cycles = int(run.max_refinement_cycles or 0)
            policy = get_router_policy(db)

            # ISOLAMENTO ANTI-LEAKAGE:
            # - `public_verifier_checks_code` è l'unico controllo eseguibile visibile al verificatore in-pipeline
            # - `item.test_code` NON viene caricato né passato mai alla pipeline (solo in _evaluate_ground_truth)
            # - `reference_risk_level` viene usato dal router SOLO se `router_mode == "oracle"`!
            public_verifier_checks_code: Optional[str] = None
            dataset_entry_point: Optional[str] = None
            reference_risk_level: Optional[str] = None
            has_dataset_item = False
            if run.dataset_item_id:
                ds_item = db.get(DatasetItem, run.dataset_item_id)
                if ds_item is not None:
                    has_dataset_item = True
                    public_verifier_checks_code = ds_item.verifier_checks_code
                    dataset_entry_point = ds_item.entry_point
                    if ds_item.risk_level and ds_item.risk_level != "unknown":
                        reference_risk_level = ds_item.risk_level
                    elif ds_item.difficulty_hint and ds_item.difficulty_hint != "unknown":
                        reference_risk_level = ds_item.difficulty_hint

            history: List[Dict[str, str]] = []
            if conversation_id is not None:
                history_rows = (
                    db.execute(
                        select(Message)
                        .where(Message.conversation_id == conversation_id, Message.id != run.user_message_id)
                        .order_by(Message.created_at.asc())
                    )
                    .scalars()
                    .all()
                )
                history = [{"actor": m.actor, "text": m.text} for m in history_rows[-8:]]

            selected_files: Optional[List[str]] = None
            if run.selected_files_json:
                try:
                    parsed_sf = json.loads(run.selected_files_json)
                    if isinstance(parsed_sf, list):
                        selected_files = [str(x) for x in parsed_sf if isinstance(x, str)]
                except json.JSONDecodeError:
                    selected_files = None

            repo_context: Optional[RepoContext] = frozen_proposal.repo_context if frozen_proposal else None
            repo_path: Optional[Path] = frozen_proposal.repo_path if frozen_proposal else None
            if project_id and repo_path is None:
                try:
                    _, repo_path = resolve_authorized_repo_path(db, project_id, settings)
                    repo_context = load_repo_context(
                        db,
                        project_id,
                        settings,
                        selected_files=selected_files,
                        query_hint=prompt,
                    )
                except (ValueError, PermissionError) as exc:
                    await self._fail_run(
                        conversation_id, run_id, str(exc), start_monotonic, total_usage, provider.is_demo
                    )
                    return

        allow_verification = configured_strategy not in {"direct", "always", "adaptive_no_verify", "simulate"}
        condition_mode = "simulate" if configured_strategy == "simulate" else None

        try:
            self._check_limits(cancel_flag, start_monotonic, total_usage, settings)
            self._update_run_status(
                run_id,
                "coding",
                reference_risk_level=reference_risk_level,
                shared_proposal_id=frozen_proposal.shared_proposal_id if frozen_proposal else None,
                proposal_usage=frozen_proposal.proposal_usage if frozen_proposal else None,
                proposal_latency_ms=frozen_proposal.proposal_latency_ms if frozen_proposal else None,
            )
            await event_bus.emit(
                conversation_id,
                run_id,
                "run_started",
                "system",
                {
                    "status": "coding",
                    "provider": provider.name,
                    "model": provider.model_for_role("coding_agent"),
                    "debate_mode": debate_mode,
                    "configured_strategy": configured_strategy,
                    "router_mode": router_mode,
                    "reused_frozen_proposal": frozen_proposal is not None,
                    "has_repository": repo_context is not None,
                    "project_name": repo_context.project_name if repo_context else None,
                },
                is_demo=provider.is_demo,
            )

            # ------------------------------------------------------------------
            # FASE 1 — Proposta iniziale (Agente Code) + stima difficoltà/rischio
            # ------------------------------------------------------------------
            coding_msg_id = f"msg_{uuid.uuid4().hex[:12]}"
            patch_artifact_id: Optional[str] = None
            patch_diff_text: Optional[str] = None
            patch_analysis: PatchAnalysisResult
            proposal_usage_snapshot: UsageStats
            proposal_latency_ms_snapshot: int

            if frozen_proposal is not None:
                # Protocollo appaiato: riusa la proposta iniziale congelata e riporta 1x il costo comune nell'end-to-end
                coding_result = frozen_proposal.coding_result
                difficulty_result = frozen_proposal.difficulty_result
                patch_analysis = frozen_proposal.patch_analysis
                proposal_usage_snapshot = UsageStats(
                    input_tokens=frozen_proposal.proposal_usage.input_tokens,
                    output_tokens=frozen_proposal.proposal_usage.output_tokens,
                    cost_usd=frozen_proposal.proposal_usage.cost_usd,
                    measurement_source=frozen_proposal.proposal_usage.measurement_source,
                )
                proposal_latency_ms_snapshot = frozen_proposal.proposal_latency_ms
                total_usage.add(proposal_usage_snapshot)
                executed_steps.append("coding_agent_reused")
                if router_mode != "oracle":
                    executed_steps.append(
                        "rules_router_estimator" if router_mode == "rules" else "difficulty_estimator_reused"
                    )
                else:
                    executed_steps.append("oracle_risk_lookup")

                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "difficulty_estimated",
                    "difficulty_estimator",
                    {
                        "difficulty": difficulty_result.difficulty,
                        "score": difficulty_result.score,
                        "reason": difficulty_result.reason,
                        "reused": True,
                    },
                    is_demo=difficulty_result.is_demo,
                )
                self._save_message(
                    coding_msg_id,
                    conversation_id,
                    run_id,
                    "coding_agent",
                    coding_result.public_message,
                    status="completed",
                    round_index=1,
                )
                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "agent_message_completed",
                    "coding_agent",
                    {
                        "message_id": coding_msg_id,
                        "display_name": AGENT_DISPLAY_NAMES["coding_agent"],
                        "text": coding_result.public_message,
                        "round_index": 1,
                        "notes": coding_result.notes,
                        "reused_frozen_proposal": True,
                    },
                    message_id=coding_msg_id,
                    is_demo=coding_result.is_demo,
                )
                if frozen_proposal.diff_result and frozen_proposal.diff_result.status == "proposed" and frozen_proposal.diff_result.diff:
                    diff_res = frozen_proposal.diff_result
                    patch_artifact_id = f"patch_{uuid.uuid4().hex[:12]}"
                    patch_diff_text = diff_res.diff
                    with SessionLocal() as db:
                        db.add(
                            PatchArtifact(
                                id=patch_artifact_id,
                                run_id=run_id,
                                revision=1,
                                diff=diff_res.diff,
                                files_json=json.dumps(
                                    [f.model_dump() for f in diff_res.files], ensure_ascii=False
                                ),
                                source="isolated_workspace",
                                status="proposed",
                                lines_added=diff_res.lines_added,
                                lines_removed=diff_res.lines_removed,
                            )
                        )
                        db.commit()
                    await event_bus.emit(
                        conversation_id,
                        run_id,
                        "patch_proposed",
                        "coding_agent",
                        {
                            "artifact_id": patch_artifact_id,
                            "revision": 1,
                            "files_changed": len(diff_res.files),
                            "files": [f.model_dump() for f in diff_res.files],
                            "lines_added": diff_res.lines_added,
                            "lines_removed": diff_res.lines_removed,
                            "is_demo": coding_result.is_demo,
                        },
                        is_demo=coding_result.is_demo,
                    )
                executed_steps.append("patch_analyzer")
                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "patch_analyzed",
                    "patch_analyzer",
                    patch_analysis.to_dict(),
                    is_demo=provider.is_demo,
                )
            else:
                proposal_start_mono = time.monotonic()
                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "agent_started",
                    "coding_agent",
                    {"display_name": AGENT_DISPLAY_NAMES["coding_agent"], "message_id": coding_msg_id},
                    message_id=coding_msg_id,
                    is_demo=provider.is_demo,
                )

                coding_delta_idx = 0

                async def on_coding_delta(delta: str) -> None:
                    nonlocal coding_delta_idx
                    if cancel_flag.is_set():
                        raise RunCancelledException("Esecuzione annullata dall'utente.")
                    if conversation_id is not None:
                        await event_bus.emit(
                            conversation_id,
                            run_id,
                            "agent_message_delta",
                            "coding_agent",
                            {
                                "message_id": coding_msg_id,
                                "display_name": AGENT_DISPLAY_NAMES["coding_agent"],
                                "delta": delta,
                                "index": coding_delta_idx,
                            },
                            message_id=coding_msg_id,
                            is_demo=provider.is_demo,
                        )
                    coding_delta_idx += 1

                run_llm_estimator = router_mode not in {"rules", "oracle"} and condition_mode != "simulate"
                if run_llm_estimator:
                    await event_bus.emit(
                        conversation_id,
                        run_id,
                        "agent_started",
                        "difficulty_estimator",
                        {"display_name": AGENT_DISPLAY_NAMES["difficulty_estimator"]},
                        is_demo=provider.is_demo,
                    )

                    async def _run_estimator() -> DifficultyResult:
                        res = await provider.estimate_difficulty(prompt, repo_context)
                        await event_bus.emit(
                            conversation_id,
                            run_id,
                            "difficulty_estimated",
                            "difficulty_estimator",
                            {
                                "difficulty": res.difficulty,
                                "score": res.score,
                                "reason": res.reason,
                            },
                            is_demo=res.is_demo,
                        )
                        return res

                    coding_task = asyncio.create_task(
                        provider.run_coding_agent(prompt, history, repo_context, on_delta=on_coding_delta)
                    )
                    estimator_task = asyncio.create_task(_run_estimator())

                    try:
                        coding_result, difficulty_result = await asyncio.gather(coding_task, estimator_task)
                    except BaseException:
                        for t in (coding_task, estimator_task):
                            if not t.done():
                                t.cancel()
                        await asyncio.gather(coding_task, estimator_task, return_exceptions=True)
                        raise
                    executed_steps.extend(["coding_agent", "difficulty_estimator"])
                else:
                    coding_result = await provider.run_coding_agent(
                        prompt, history, repo_context, on_delta=on_coding_delta
                    )
                    executed_steps.append("coding_agent")
                    difficulty_result = DifficultyResult(
                        difficulty="unknown",
                        reason=(
                            "Router oracolo: usa etichetta di rischio indipendente del dataset."
                            if router_mode == "oracle"
                            else "Router deterministico a regole (nessuna chiamata LLM di stima)."
                        ),
                        score=None,
                        usage=UsageStats(
                            input_tokens=0,
                            output_tokens=0,
                            cost_usd=None,
                            measurement_source="mock" if provider.is_demo else "provider_reported",
                        ),
                        is_demo=provider.is_demo,
                    )

                proposal_usage_snapshot = UsageStats(
                    input_tokens=0,
                    output_tokens=0,
                    cost_usd=None,
                    measurement_source="mock" if provider.is_demo else "provider_reported",
                )
                proposal_usage_snapshot.add(coding_result.usage)
                proposal_usage_snapshot.add(difficulty_result.usage)
                proposal_latency_ms_snapshot = int((time.monotonic() - proposal_start_mono) * 1000)

                total_usage.add(coding_result.usage)
                total_usage.add(difficulty_result.usage)
                self._check_limits(cancel_flag, start_monotonic, total_usage, settings)

                self._save_message(
                    coding_msg_id,
                    conversation_id,
                    run_id,
                    "coding_agent",
                    coding_result.public_message,
                    status="completed",
                    round_index=1,
                )
                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "agent_message_completed",
                    "coding_agent",
                    {
                        "message_id": coding_msg_id,
                        "display_name": AGENT_DISPLAY_NAMES["coding_agent"],
                        "text": coding_result.public_message,
                        "round_index": 1,
                        "notes": coding_result.notes,
                    },
                    message_id=coding_msg_id,
                    is_demo=coding_result.is_demo,
                )

                # ------------------------------------------------------------------
                # FASE 2 — Generazione Patch isolata (se repo presente) + Patch Analyzer
                # ------------------------------------------------------------------
                self._update_run_status(
                    run_id,
                    "analyzing",
                    usage=total_usage,
                    proposal_usage=proposal_usage_snapshot,
                    proposal_latency_ms=proposal_latency_ms_snapshot,
                )

                if repo_path is not None and coding_result.proposed_files:
                    diff_res = await asyncio.to_thread(
                        build_isolated_unified_diff, repo_path, coding_result.proposed_files
                    )
                    if diff_res.status == "proposed" and diff_res.diff:
                        patch_artifact_id = f"patch_{uuid.uuid4().hex[:12]}"
                        patch_diff_text = diff_res.diff
                        with SessionLocal() as db:
                            db.add(
                                PatchArtifact(
                                    id=patch_artifact_id,
                                    run_id=run_id,
                                    revision=1,
                                    diff=diff_res.diff,
                                    files_json=json.dumps(
                                        [f.model_dump() for f in diff_res.files], ensure_ascii=False
                                    ),
                                    source="isolated_workspace",
                                    status="proposed",
                                    lines_added=diff_res.lines_added,
                                    lines_removed=diff_res.lines_removed,
                                )
                            )
                            db.commit()

                        await event_bus.emit(
                            conversation_id,
                            run_id,
                            "patch_proposed",
                            "coding_agent",
                            {
                                "artifact_id": patch_artifact_id,
                                "revision": 1,
                                "files_changed": len(diff_res.files),
                                "files": [f.model_dump() for f in diff_res.files],
                                "lines_added": diff_res.lines_added,
                                "lines_removed": diff_res.lines_removed,
                                "is_demo": coding_result.is_demo,
                            },
                            is_demo=coding_result.is_demo,
                        )
                        patch_analysis = analyze_unified_diff(
                            patch_diff_text,
                            sensitive_patterns=policy.sensitive_path_patterns,
                            has_repository=True,
                        )
                    else:
                        patch_analysis = PatchAnalysisResult(status="empty")
                elif repo_path is not None:
                    patch_analysis = PatchAnalysisResult(status="empty")
                else:
                    patch_analysis = PatchAnalysisResult(status="not_applicable")

                executed_steps.append("patch_analyzer")
                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "patch_analyzed",
                    "patch_analyzer",
                    patch_analysis.to_dict(),
                    is_demo=provider.is_demo,
                )

                if router_mode == "rules":
                    r_lvl, r_reason, _ = estimate_rules_risk(prompt, patch_analysis, policy)
                    difficulty_result = DifficultyResult(
                        difficulty=r_lvl,
                        reason=r_reason,
                        score=None,
                        usage=UsageStats(
                            input_tokens=0,
                            output_tokens=0,
                            cost_usd=None,
                            measurement_source="mock" if provider.is_demo else "provider_reported",
                        ),
                        is_demo=provider.is_demo,
                    )
                    executed_steps.append("rules_router_estimator")
                    await event_bus.emit(
                        conversation_id,
                        run_id,
                        "difficulty_estimated",
                        "difficulty_estimator",
                        {
                            "difficulty": r_lvl,
                            "score": None,
                            "reason": r_reason,
                            "router_mode": "rules",
                        },
                        is_demo=provider.is_demo,
                    )
                elif router_mode == "oracle":
                    executed_steps.append("oracle_risk_lookup")
                    await event_bus.emit(
                        conversation_id,
                        run_id,
                        "difficulty_estimated",
                        "difficulty_estimator",
                        {
                            "difficulty": reference_risk_level or "unknown",
                            "score": None,
                            "reason": "Router ideale (oracolo): utilizza etichetta di rischio indipendente del dataset.",
                            "router_mode": "oracle",
                            "is_oracle": True,
                        },
                        is_demo=provider.is_demo,
                    )

            # ------------------------------------------------------------------
            # FASE 3 — Router deterministico (attende Difficulty/Rules + Patch Analysis)
            # ------------------------------------------------------------------
            self._check_limits(cancel_flag, start_monotonic, total_usage, settings)
            self._update_run_status(run_id, "routing", usage=total_usage)

            has_repo_tests = bool(repo_path is not None and any(repo_path.rglob("test_*.py")))
            has_public_checks = bool(public_verifier_checks_code and public_verifier_checks_code.strip())
            # Verifica disponibile solo se sandbox attiva e ci sono test repo OPPURE controlli pubblici / statici
            # (MAI i test finali riservati `item.test_code`!)
            verification_available = bool(
                settings.enable_sandbox_verification
                and (has_repo_tests or has_public_checks or has_dataset_item)
            )
            frozen_risk = (
                frozen_proposal.frozen_risk_level
                if (frozen_proposal is not None and router_mode != "oracle")
                else None
            )
            routing = decide_route(
                issue_difficulty=difficulty_result.difficulty,
                patch_analysis=patch_analysis,
                user_override=debate_mode,
                force_verification=force_verification,
                verification_available=verification_available,
                policy=policy,
                allow_verification=allow_verification,
                router_mode=router_mode,
                oracle_risk_level=reference_risk_level if router_mode == "oracle" else None,
                condition_mode=condition_mode,
                frozen_risk_level=frozen_risk,
            )
            executed_steps.append("router")

            with SessionLocal() as db:
                decision_rec = AgentDecision(
                    id=f"dec_{uuid.uuid4().hex[:12]}",
                    run_id=run_id,
                    issue_difficulty=(
                        reference_risk_level if router_mode == "oracle" else difficulty_result.difficulty
                    ),
                    difficulty_reason=difficulty_result.reason,
                    difficulty_score=difficulty_result.score,
                    patch_features_json=json.dumps(patch_analysis.to_dict(), ensure_ascii=False),
                    route_strategy=routing.strategy,
                    requested_strategy=routing.requested_strategy,
                    fallback_reason=routing.fallback_reason,
                    route_reason=routing.reason,
                    route_signals_json=json.dumps(routing.signals, ensure_ascii=False),
                )
                db.add(decision_rec)
                db.commit()

            self._update_run_status(
                run_id,
                "routing",
                requested_strategy=routing.requested_strategy,
                selected_strategy=routing.strategy,
                fallback_reason=routing.fallback_reason,
                predicted_risk_level=routing.predicted_risk_level,
                executed_steps=executed_steps,
                usage=total_usage,
            )

            await event_bus.emit(
                conversation_id,
                run_id,
                "route_selected",
                "router",
                {
                    "strategy": routing.strategy,
                    "requested_strategy": routing.requested_strategy,
                    "configured_strategy": configured_strategy,
                    "fallback_reason": routing.fallback_reason,
                    "predicted_risk_level": routing.predicted_risk_level,
                    "router_mode": router_mode,
                    "is_oracle": routing.is_oracle,
                    "reason": routing.reason,
                    "inputs": {
                        "difficulty": difficulty_result.difficulty,
                        "predicted_risk_level": routing.predicted_risk_level,
                        "patch_status": patch_analysis.status,
                        "files_changed": patch_analysis.files_changed,
                        "critical_files_touched": patch_analysis.critical_files_touched,
                        "verification_available": verification_available,
                        "allow_verification": allow_verification,
                    },
                    "signals": routing.signals,
                    "user_override": debate_mode,
                    "verification_fallback": routing.verification_fallback,
                },
                is_demo=provider.is_demo,
            )

            # ------------------------------------------------------------------
            # FASE 4A — RAMO DIRETTO (Nessun dibattito, nessun Judge)
            # ------------------------------------------------------------------
            if routing.strategy == "direct":
                self._update_run_status(run_id, "finalizing", total_rounds=0, usage=total_usage)
                final_msg_id = f"msg_{uuid.uuid4().hex[:12]}"
                final_text = coding_result.public_message
                executed_steps.append("final_response")
                self._save_message(
                    final_msg_id,
                    conversation_id,
                    run_id,
                    "assistant",
                    final_text,
                    status="completed",
                )
                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "final_response",
                    "assistant",
                    {
                        "message_id": final_msg_id,
                        "text": final_text,
                        "strategy": "direct",
                        "debate_executed": False,
                        "patch_artifact_id": patch_artifact_id,
                        "note": "Risposta diretta di Agente Code (nessun dibattito né valutazione del Judge).",
                    },
                    message_id=final_msg_id,
                    is_demo=provider.is_demo,
                )

                incremental_ms = int((time.monotonic() - start_monotonic) * 1000)
                latency_ms = (
                    proposal_latency_ms_snapshot + incremental_ms
                    if frozen_proposal is not None
                    else incremental_ms
                )
                correctness, eval_method, eval_details = await self._evaluate_ground_truth(
                    run_id, coding_result.public_message, final_text, settings, provider.is_demo
                )
                self._update_run_status(
                    run_id,
                    "completed",
                    total_rounds=0,
                    usage=total_usage,
                    latency_ms=latency_ms,
                    predicted_correctness=correctness,
                    evaluation_method=eval_method,
                    evaluation_details=eval_details,
                    executed_steps=executed_steps,
                    ended=True,
                )
                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "run_finished",
                    "system",
                    {
                        "status": "completed",
                        "strategy": "direct",
                        "configured_strategy": configured_strategy,
                        "executed_steps": executed_steps,
                        "latency_ms": latency_ms,
                        "input_tokens": total_usage.input_tokens,
                        "output_tokens": total_usage.output_tokens,
                        "cost_usd": total_usage.cost_usd,
                        "measurement_source": total_usage.measurement_source,
                        "total_rounds": 0,
                        "evaluation_method": eval_method,
                    },
                    is_demo=provider.is_demo,
                )
                return

            # ------------------------------------------------------------------
            # FASE 4E — CONDIZIONE E: SIMULAZIONE DELLE CONSEGUENZE SENZA DIBATTITO (P4 B1)
            # ------------------------------------------------------------------
            total_rounds = 0
            debate_transcript: List[Dict[str, str]] = []
            verification_report: Optional[VerificationReport] = None

            if routing.strategy == "simulate_judge":
                self._check_limits(cancel_flag, start_monotonic, total_usage, settings)
                self._update_run_status(run_id, "debating", total_rounds=0, usage=total_usage)
                sim_msg_id = f"msg_{uuid.uuid4().hex[:12]}"
                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "agent_started",
                    "simulator_agent",
                    {
                        "display_name": AGENT_DISPLAY_NAMES["simulator_agent"],
                        "message_id": sim_msg_id,
                    },
                    message_id=sim_msg_id,
                    is_demo=provider.is_demo,
                )
                sim_res: SimulationResult = await provider.simulate_consequences(
                    prompt=prompt,
                    coding_proposal=coding_result.public_message,
                    patch_diff=patch_diff_text,
                    repo_context=repo_context,
                    on_delta=None,
                )
                total_usage.add(sim_res.usage)
                executed_steps.append("simulator_agent")

                self._save_message(
                    sim_msg_id,
                    conversation_id,
                    run_id,
                    "simulator_agent",
                    sim_res.public_message,
                    status="completed",
                )
                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "agent_message_completed",
                    "simulator_agent",
                    {
                        "message_id": sim_msg_id,
                        "display_name": AGENT_DISPLAY_NAMES["simulator_agent"],
                        "text": sim_res.public_message,
                    },
                    message_id=sim_msg_id,
                    is_demo=sim_res.is_demo,
                )
                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "simulation_completed",
                    "simulator_agent",
                    {
                        "risk_assessment": sim_res.risk_assessment,
                        "recommended_decision": sim_res.recommended_decision,
                        "predicted_consequences": sim_res.predicted_consequences,
                        "potential_failures": sim_res.potential_failures,
                        "public_message": sim_res.public_message,
                    },
                    is_demo=sim_res.is_demo,
                )
                debate_transcript.append(
                    {
                        "actor": "simulator_agent",
                        "display_name": AGENT_DISPLAY_NAMES["simulator_agent"],
                        "round_index": "0",
                        "text": (
                            f"[Simulazione conseguenze (senza dibattito, senza esecuzione)] "
                            f"Rischio: {sim_res.risk_assessment}. Raccomandazione: {sim_res.recommended_decision}. "
                            f"{sim_res.public_message}"
                        ),
                    }
                )
            else:
                # ------------------------------------------------------------------
                # FASE 4B/C/D — DIBATTITO TRA REVISORI (Agente Research ↔ Agente Critic)
                # ------------------------------------------------------------------
                total_rounds = self._get_effective_max_rounds(settings, policy.enable_second_debate_round)
                self._update_run_status(run_id, "debating", total_rounds=total_rounds, usage=total_usage)

                async def _run_single_reviewer(
                    reviewer_role: str,
                    round_idx: int,
                    visible_peers: List[Dict[str, str]],
                ) -> Tuple[Any, Dict[str, str]]:
                    self._check_limits(cancel_flag, start_monotonic, total_usage, settings)
                    rev_msg_id = f"msg_{uuid.uuid4().hex[:12]}"
                    rev_name = AGENT_DISPLAY_NAMES[reviewer_role]
                    await event_bus.emit(
                        conversation_id,
                        run_id,
                        "agent_started",
                        reviewer_role,
                        {
                            "display_name": rev_name,
                            "message_id": rev_msg_id,
                            "round_index": round_idx,
                        },
                        message_id=rev_msg_id,
                        is_demo=provider.is_demo,
                    )

                    delta_counter = 0

                    async def _rev_delta_cb(delta: str) -> None:
                        nonlocal delta_counter
                        if cancel_flag.is_set():
                            raise RunCancelledException("Esecuzione annullata dall'utente.")
                        if conversation_id is not None:
                            await event_bus.emit(
                                conversation_id,
                                run_id,
                                "agent_message_delta",
                                reviewer_role,
                                {
                                    "message_id": rev_msg_id,
                                    "display_name": rev_name,
                                    "round_index": round_idx,
                                    "delta": delta,
                                    "index": delta_counter,
                                },
                                message_id=rev_msg_id,
                                is_demo=provider.is_demo,
                            )
                        delta_counter += 1

                    rev_res = await provider.run_reviewer(
                        reviewer_role=reviewer_role,
                        prompt=prompt,
                        coding_proposal=coding_result.public_message,
                        patch_diff=patch_diff_text,
                        round_index=round_idx,
                        peer_messages=visible_peers,
                        on_delta=_rev_delta_cb,
                    )
                    self._save_message(
                        rev_msg_id,
                        conversation_id,
                        run_id,
                        reviewer_role,
                        rev_res.text,
                        status="completed",
                        round_index=round_idx,
                    )
                    await event_bus.emit(
                        conversation_id,
                        run_id,
                        "agent_message_completed",
                        reviewer_role,
                        {
                            "message_id": rev_msg_id,
                            "display_name": rev_name,
                            "round_index": round_idx,
                            "text": rev_res.text,
                            "tentative_verdict": rev_res.tentative_verdict,
                            "key_points": rev_res.key_points,
                        },
                        message_id=rev_msg_id,
                        is_demo=rev_res.is_demo,
                    )
                    return rev_res, {
                        "actor": reviewer_role,
                        "display_name": rev_name,
                        "round_index": str(round_idx),
                        "text": rev_res.text,
                    }

                for round_idx in range(1, total_rounds + 1):
                    self._check_limits(cancel_flag, start_monotonic, total_usage, settings)
                    round_title = (
                        "Valutazioni indipendenti (parallelo)"
                        if round_idx == 1
                        else (
                            "Validazione e convergenza"
                            if round_idx == total_rounds
                            else f"Approfondimento tecnico (round {round_idx})"
                        )
                    )
                    await event_bus.emit(
                        conversation_id,
                        run_id,
                        "debate_round_started",
                        "system",
                        {
                            "round_index": round_idx,
                            "total_rounds": total_rounds,
                            "title": round_title,
                            "participants": ["reviewer_a", "reviewer_b"],
                            "parallel": round_idx == 1,
                        },
                        is_demo=provider.is_demo,
                    )

                    round_outputs: List[Dict[str, str]] = []
                    if round_idx == 1:
                        round_peer_snapshot = list(debate_transcript)
                        rev_a_task = asyncio.create_task(
                            _run_single_reviewer("reviewer_a", round_idx, round_peer_snapshot)
                        )
                        rev_b_task = asyncio.create_task(
                            _run_single_reviewer("reviewer_b", round_idx, round_peer_snapshot)
                        )
                        try:
                            (res_a, out_a), (res_b, out_b) = await asyncio.gather(rev_a_task, rev_b_task)
                        except BaseException:
                            for t in (rev_a_task, rev_b_task):
                                if not t.done():
                                    t.cancel()
                            await asyncio.gather(rev_a_task, rev_b_task, return_exceptions=True)
                            raise
                        total_usage.add(res_a.usage)
                        total_usage.add(res_b.usage)
                        executed_steps.extend(["reviewer_a_r1", "reviewer_b_r1"])
                        round_outputs.extend([out_a, out_b])
                    else:
                        for reviewer_role in ("reviewer_a", "reviewer_b"):
                            rev_res, out_item = await _run_single_reviewer(
                                reviewer_role, round_idx, list(debate_transcript)
                            )
                            total_usage.add(rev_res.usage)
                            executed_steps.append(f"{reviewer_role}_r{round_idx}")
                            round_outputs.append(out_item)

                    debate_transcript.extend(round_outputs)
                    await event_bus.emit(
                        conversation_id,
                        run_id,
                        "debate_round_completed",
                        "system",
                        {
                            "round_index": round_idx,
                            "total_rounds": total_rounds,
                            "title": round_title,
                        },
                        is_demo=provider.is_demo,
                    )

            # ------------------------------------------------------------------
            # FASE 5 — VERIFICA TECNICA ISOLATA (solo se richiesta; MAI su B, C, E!)
            # Consulta solo repo pytest oppure public_verifier_checks_code / AST statico
            # (MAI i test finali riservati `item.test_code`!)
            # ------------------------------------------------------------------
            if routing.verification_requested:
                self._check_limits(cancel_flag, start_monotonic, total_usage, settings)
                self._update_run_status(run_id, "verifying", usage=total_usage)
                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "verification_started",
                    "verification_tool",
                    {
                        "display_name": AGENT_DISPLAY_NAMES["verification_tool"],
                        "sandbox_enabled": settings.enable_sandbox_verification,
                    },
                    is_demo=provider.is_demo,
                )
                verification_report = await run_isolated_verification(
                    repo_path=repo_path,
                    proposed_files=coding_result.proposed_files,
                    settings=settings,
                    public_verifier_checks_code=public_verifier_checks_code,
                    dataset_entry_point=dataset_entry_point,
                    generated_text=coding_result.public_message,
                    allow_static_fallback=has_dataset_item,
                )
                executed_steps.append(f"verification_tool:{verification_report.status}")
                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "verification_result",
                    "verification_tool",
                    verification_report.to_dict(),
                    is_demo=provider.is_demo,
                )
                with SessionLocal() as db:
                    dec = db.execute(
                        select(AgentDecision).where(AgentDecision.run_id == run_id)
                    ).scalar_one_or_none()
                    if dec is not None:
                        dec.verification_status = verification_report.status
                        db.commit()

            # ------------------------------------------------------------------
            # FASE 6 — AGENTE JUDGE (Verdetto separato dalla risposta finale)
            # ------------------------------------------------------------------
            self._check_limits(cancel_flag, start_monotonic, total_usage, settings)
            self._update_run_status(run_id, "judging", usage=total_usage)
            judge_msg_id = f"msg_{uuid.uuid4().hex[:12]}"
            await event_bus.emit(
                conversation_id,
                run_id,
                "agent_started",
                "judge",
                {
                    "display_name": AGENT_DISPLAY_NAMES["judge"],
                    "message_id": judge_msg_id,
                    "round_index": total_rounds,
                },
                message_id=judge_msg_id,
                is_demo=provider.is_demo,
            )

            judge_delta_idx = 0

            async def on_judge_delta(delta: str) -> None:
                nonlocal judge_delta_idx
                if cancel_flag.is_set():
                    raise RunCancelledException("Esecuzione annullata dall'utente.")
                if conversation_id is not None:
                    await event_bus.emit(
                        conversation_id,
                        run_id,
                        "agent_message_delta",
                        "judge",
                        {
                            "message_id": judge_msg_id,
                            "display_name": AGENT_DISPLAY_NAMES["judge"],
                            "round_index": total_rounds,
                            "delta": delta,
                            "index": judge_delta_idx,
                        },
                        message_id=judge_msg_id,
                        is_demo=provider.is_demo,
                    )
                judge_delta_idx += 1

            judge_res = await provider.run_judge(
                prompt=prompt,
                coding_proposal=coding_result.public_message,
                patch_diff=patch_diff_text,
                debate_transcript=debate_transcript,
                verification_report=verification_report.to_dict() if verification_report else None,
                on_delta=on_judge_delta,
            )
            total_usage.add(judge_res.usage)
            executed_steps.append("judge")

            self._save_message(
                judge_msg_id,
                conversation_id,
                run_id,
                "judge",
                judge_res.public_message,
                status="completed",
                round_index=total_rounds,
            )
            await event_bus.emit(
                conversation_id,
                run_id,
                "agent_message_completed",
                "judge",
                {
                    "message_id": judge_msg_id,
                    "display_name": AGENT_DISPLAY_NAMES["judge"],
                    "round_index": total_rounds,
                    "text": judge_res.public_message,
                },
                message_id=judge_msg_id,
                is_demo=judge_res.is_demo,
            )

            with SessionLocal() as db:
                dec = db.execute(
                    select(AgentDecision).where(AgentDecision.run_id == run_id)
                ).scalar_one_or_none()
                if dec is not None:
                    dec.judge_verdict = judge_res.verdict
                    dec.judge_summary = judge_res.summary
                    dec.judge_issues_json = json.dumps(judge_res.issues, ensure_ascii=False)
                    dec.judge_suggested_action = judge_res.suggested_action
                    db.commit()

            await event_bus.emit(
                conversation_id,
                run_id,
                "judge_decision",
                "judge",
                {
                    "verdict": judge_res.verdict,
                    "summary": judge_res.summary,
                    "issues": judge_res.issues,
                    "suggested_action": judge_res.suggested_action,
                    "round_index": total_rounds,
                    "verification_included": verification_report is not None,
                },
                is_demo=judge_res.is_demo,
            )

            # ------------------------------------------------------------------
            # FASE 6B — RAFFINAMENTO AUTOMATICO PATCH v2 (se richiesto e verdict=changes_requested)
            # ------------------------------------------------------------------
            refinement_done = 0
            if judge_res.verdict == "changes_requested" and max_refinement_cycles > 0:
                self._check_limits(cancel_flag, start_monotonic, total_usage, settings)
                self._update_run_status(run_id, "refining", usage=total_usage)
                ref_msg_id = f"msg_{uuid.uuid4().hex[:12]}"
                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "refinement_started",
                    "coding_agent",
                    {"revision": 2, "trigger": "auto_experiment"},
                    is_demo=provider.is_demo,
                )
                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "agent_started",
                    "coding_agent",
                    {
                        "display_name": AGENT_DISPLAY_NAMES["coding_agent"],
                        "message_id": ref_msg_id,
                        "revision": 2,
                    },
                    message_id=ref_msg_id,
                    is_demo=provider.is_demo,
                )
                ref_delta_idx = 0

                async def on_ref_delta(delta: str) -> None:
                    nonlocal ref_delta_idx
                    if cancel_flag.is_set():
                        raise RunCancelledException("Esecuzione annullata dall'utente.")
                    if conversation_id is not None:
                        await event_bus.emit(
                            conversation_id,
                            run_id,
                            "agent_message_delta",
                            "coding_agent",
                            {
                                "message_id": ref_msg_id,
                                "display_name": f"{AGENT_DISPLAY_NAMES['coding_agent']} (v2)",
                                "revision": 2,
                                "delta": delta,
                                "index": ref_delta_idx,
                            },
                            message_id=ref_msg_id,
                            is_demo=provider.is_demo,
                        )
                    ref_delta_idx += 1

                refined = await provider.refine_coding_proposal(
                    prompt=prompt,
                    previous_proposal=coding_result.public_message,
                    previous_diff=patch_diff_text,
                    judge_result=judge_res,
                    repo_context=repo_context,
                    on_delta=on_ref_delta,
                )
                total_usage.add(refined.usage)
                refinement_done = 1
                coding_result = refined
                executed_steps.append("refinement_v2")

                self._save_message(
                    ref_msg_id,
                    conversation_id,
                    run_id,
                    "coding_agent",
                    refined.public_message,
                    status="completed",
                )
                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "agent_message_completed",
                    "coding_agent",
                    {
                        "message_id": ref_msg_id,
                        "display_name": f"{AGENT_DISPLAY_NAMES['coding_agent']} (v2)",
                        "revision": 2,
                        "text": refined.public_message,
                    },
                    message_id=ref_msg_id,
                    is_demo=refined.is_demo,
                )

                if repo_path is not None and refined.proposed_files:
                    diff_v2 = await asyncio.to_thread(
                        build_isolated_unified_diff, repo_path, refined.proposed_files
                    )
                    if diff_v2.status == "proposed" and diff_v2.diff:
                        patch_artifact_id = f"patch_{uuid.uuid4().hex[:12]}"
                        patch_diff_text = diff_v2.diff
                        with SessionLocal() as db:
                            db.add(
                                PatchArtifact(
                                    id=patch_artifact_id,
                                    run_id=run_id,
                                    revision=2,
                                    diff=diff_v2.diff,
                                    files_json=json.dumps(
                                        [f.model_dump() for f in diff_v2.files], ensure_ascii=False
                                    ),
                                    source="isolated_workspace",
                                    status="proposed",
                                    lines_added=diff_v2.lines_added,
                                    lines_removed=diff_v2.lines_removed,
                                )
                            )
                            db.commit()
                        await event_bus.emit(
                            conversation_id,
                            run_id,
                            "patch_proposed",
                            "coding_agent",
                            {
                                "artifact_id": patch_artifact_id,
                                "revision": 2,
                                "files_changed": len(diff_v2.files),
                                "files": [f.model_dump() for f in diff_v2.files],
                                "lines_added": diff_v2.lines_added,
                                "lines_removed": diff_v2.lines_removed,
                                "is_demo": refined.is_demo,
                            },
                            is_demo=refined.is_demo,
                        )

                if routing.verification_requested and settings.enable_sandbox_verification:
                    verification_report = await run_isolated_verification(
                        repo_path=repo_path,
                        proposed_files=refined.proposed_files,
                        settings=settings,
                        public_verifier_checks_code=public_verifier_checks_code,
                        dataset_entry_point=dataset_entry_point,
                        generated_text=refined.public_message,
                        allow_static_fallback=has_dataset_item,
                    )
                    executed_steps.append(f"verification_tool_v2:{verification_report.status}")
                    await event_bus.emit(
                        conversation_id,
                        run_id,
                        "verification_result",
                        "verification_tool",
                        {**verification_report.to_dict(), "revision": 2},
                        is_demo=provider.is_demo,
                    )

            # ------------------------------------------------------------------
            # FASE 7 — RISPOSTA FINALE (distinta dal verdetto, coerente con esso)
            # ------------------------------------------------------------------
            self._check_limits(cancel_flag, start_monotonic, total_usage, settings)
            self._update_run_status(run_id, "finalizing", usage=total_usage)
            final_msg_id = f"msg_{uuid.uuid4().hex[:12]}"
            final_delta_idx = 0

            async def on_final_delta(delta: str) -> None:
                nonlocal final_delta_idx
                if cancel_flag.is_set():
                    raise RunCancelledException("Esecuzione annullata dall'utente.")
                if conversation_id is not None:
                    await event_bus.emit(
                        conversation_id,
                        run_id,
                        "agent_message_delta",
                        "assistant",
                        {
                            "message_id": final_msg_id,
                            "display_name": AGENT_DISPLAY_NAMES["assistant"],
                            "delta": delta,
                            "index": final_delta_idx,
                        },
                        message_id=final_msg_id,
                        is_demo=provider.is_demo,
                    )
                final_delta_idx += 1

            final_text, final_usage = await provider.synthesize_final_response(
                prompt=prompt,
                coding_proposal=coding_result.public_message,
                patch_available=patch_artifact_id is not None,
                judge_result=judge_res,
                verification_report=verification_report.to_dict() if verification_report else None,
                on_delta=on_final_delta,
            )
            total_usage.add(final_usage)
            executed_steps.append("final_response")

            self._save_message(
                final_msg_id,
                conversation_id,
                run_id,
                "assistant",
                final_text,
                status="completed",
            )
            await event_bus.emit(
                conversation_id,
                run_id,
                "final_response",
                "assistant",
                {
                    "message_id": final_msg_id,
                    "text": final_text,
                    "strategy": routing.strategy,
                    "requested_strategy": routing.requested_strategy,
                    "debate_executed": routing.strategy != "simulate_judge",
                    "judge_verdict": judge_res.verdict,
                    "patch_artifact_id": patch_artifact_id,
                },
                message_id=final_msg_id,
                is_demo=provider.is_demo,
            )

            incremental_ms = int((time.monotonic() - start_monotonic) * 1000)
            latency_ms = (
                proposal_latency_ms_snapshot + incremental_ms
                if frozen_proposal is not None
                else incremental_ms
            )
            correctness, eval_method, eval_details = await self._evaluate_ground_truth(
                run_id, coding_result.public_message, final_text, settings, provider.is_demo
            )
            self._update_run_status(
                run_id,
                "completed",
                total_rounds=total_rounds,
                refinement_count=refinement_done,
                usage=total_usage,
                latency_ms=latency_ms,
                predicted_correctness=correctness,
                evaluation_method=eval_method,
                evaluation_details=eval_details,
                executed_steps=executed_steps,
                ended=True,
            )
            await event_bus.emit(
                conversation_id,
                run_id,
                "run_finished",
                "system",
                {
                    "status": "completed",
                    "strategy": routing.strategy,
                    "requested_strategy": routing.requested_strategy,
                    "configured_strategy": configured_strategy,
                    "executed_steps": executed_steps,
                    "fallback_reason": routing.fallback_reason,
                    "latency_ms": latency_ms,
                    "input_tokens": total_usage.input_tokens,
                    "output_tokens": total_usage.output_tokens,
                    "cost_usd": total_usage.cost_usd,
                    "measurement_source": total_usage.measurement_source,
                    "total_rounds": total_rounds,
                    "evaluation_method": eval_method,
                },
                is_demo=provider.is_demo,
            )

        except (RunCancelledException, asyncio.CancelledError):
            latency_ms = int((time.monotonic() - start_monotonic) * 1000)
            self._update_run_status(
                run_id,
                "cancelled",
                usage=total_usage,
                latency_ms=latency_ms,
                error="Esecuzione interrotta dall'utente.",
                ended=True,
            )
            await event_bus.emit(
                conversation_id,
                run_id,
                "run_cancelled",
                "system",
                {
                    "status": "cancelled",
                    "reason": "Esecuzione interrotta dall'utente.",
                    "latency_ms": latency_ms,
                },
                is_demo=provider.is_demo,
            )
        except ProviderError as exc:
            await self._fail_run(
                conversation_id, run_id, str(exc), start_monotonic, total_usage, provider.is_demo, code=exc.code
            )
        except Exception as exc:
            await self._fail_run(
                conversation_id,
                run_id,
                f"Errore interno durante l'esecuzione della pipeline: {type(exc).__name__}",
                start_monotonic,
                total_usage,
                provider.is_demo,
                code="internal_error",
            )

    async def _fail_run(
        self,
        conversation_id: Optional[str],
        run_id: str,
        error_message: str,
        start_monotonic: float,
        usage: UsageStats,
        is_demo: bool,
        code: str = "run_error",
    ) -> None:
        latency_ms = int((time.monotonic() - start_monotonic) * 1000)
        self._update_run_status(
            run_id,
            "failed",
            usage=usage,
            latency_ms=latency_ms,
            error=error_message,
            ended=True,
        )
        await event_bus.emit(
            conversation_id,
            run_id,
            "run_failed",
            "system",
            {
                "status": "failed",
                "code": code,
                "error": error_message,
                "latency_ms": latency_ms,
            },
            is_demo=is_demo,
        )

    async def _execute_refinement(self, run_id: str, cancel_flag: asyncio.Event) -> None:
        """Esegue un ciclo di raffinamento esplicito (v2+) richiesto dall'utente dopo il verdetto del Judge."""
        from app.models import RunEvent

        settings = get_settings()
        provider = get_llm_provider(settings)
        start_monotonic = time.monotonic()

        with SessionLocal() as db:
            run = db.get(Run, run_id)
            if run is None:
                return
            decision = (
                db.execute(select(AgentDecision).where(AgentDecision.run_id == run_id))
                .scalars()
                .first()
            )
            if decision is None:
                return

            conversation_id = run.conversation_id
            project_id = run.project_id
            prompt = run.task_prompt
            next_revision = int(run.refinement_count or 0) + 2
            prev_latency = int(run.latency_ms or 0)
            total_usage = UsageStats(
                input_tokens=int(run.input_tokens or 0),
                output_tokens=int(run.output_tokens or 0),
                cost_usd=run.cost_usd,
                measurement_source=run.measurement_source or ("mock" if provider.is_demo else "provider_reported"),
            )

            # Ultima proposta di Agente Code e ultima patch
            coding_evts = (
                db.execute(
                    select(RunEvent)
                    .where(
                        RunEvent.run_id == run_id,
                        RunEvent.actor == "coding_agent",
                        RunEvent.type == "agent_message_completed",
                    )
                    .order_by(RunEvent.seq.desc())
                )
                .scalars()
                .all()
            )
            prev_proposal = ""
            if coding_evts:
                try:
                    prev_proposal = str(json.loads(coding_evts[0].payload_json or "{}").get("text") or "")
                except json.JSONDecodeError:
                    prev_proposal = ""

            latest_patch = (
                db.execute(
                    select(PatchArtifact)
                    .where(PatchArtifact.run_id == run_id)
                    .order_by(PatchArtifact.revision.desc(), PatchArtifact.created_at.desc())
                )
                .scalars()
                .first()
            )
            prev_diff = latest_patch.diff if latest_patch else None

            try:
                judge_issues = json.loads(decision.judge_issues_json or "[]")
            except json.JSONDecodeError:
                judge_issues = []

            judge_res = JudgeResult(
                verdict=decision.judge_verdict or "changes_requested",
                summary=decision.judge_summary or "",
                issues=judge_issues if isinstance(judge_issues, list) else [],
                suggested_action=decision.judge_suggested_action or "",
                public_message=decision.judge_summary or "",
                is_demo=provider.is_demo,
            )

            public_verifier_checks_code: Optional[str] = None
            dataset_entry_point: Optional[str] = None
            has_dataset_item = False
            if run.dataset_item_id:
                ds_item = db.get(DatasetItem, run.dataset_item_id)
                if ds_item is not None:
                    has_dataset_item = True
                    public_verifier_checks_code = ds_item.verifier_checks_code
                    dataset_entry_point = ds_item.entry_point

            selected_files: Optional[List[str]] = None
            if run.selected_files_json:
                try:
                    parsed_sf = json.loads(run.selected_files_json)
                    if isinstance(parsed_sf, list):
                        selected_files = [str(x) for x in parsed_sf if isinstance(x, str)]
                except json.JSONDecodeError:
                    selected_files = None

            repo_context: Optional[RepoContext] = None
            repo_path: Optional[Path] = None
            if project_id:
                try:
                    _, repo_path = resolve_authorized_repo_path(db, project_id, settings)
                    repo_context = load_repo_context(
                        db,
                        project_id,
                        settings,
                        selected_files=selected_files,
                        query_hint=prompt,
                    )
                except (ValueError, PermissionError) as exc:
                    await self._fail_run(
                        conversation_id, run_id, str(exc), start_monotonic, total_usage, provider.is_demo
                    )
                    return

        try:
            self._update_run_status(run_id, "refining")
            ref_msg_id = f"msg_{uuid.uuid4().hex[:12]}"
            await event_bus.emit(
                conversation_id,
                run_id,
                "refinement_started",
                "coding_agent",
                {"revision": next_revision, "trigger": "user_requested"},
                is_demo=provider.is_demo,
            )
            await event_bus.emit(
                conversation_id,
                run_id,
                "agent_started",
                "coding_agent",
                {
                    "display_name": f"{AGENT_DISPLAY_NAMES['coding_agent']} (v{next_revision})",
                    "message_id": ref_msg_id,
                    "revision": next_revision,
                },
                message_id=ref_msg_id,
                is_demo=provider.is_demo,
            )

            ref_delta_idx = 0

            async def on_ref_delta(delta: str) -> None:
                nonlocal ref_delta_idx
                if cancel_flag.is_set():
                    raise RunCancelledException("Esecuzione annullata dall'utente.")
                if conversation_id is not None:
                    await event_bus.emit(
                        conversation_id,
                        run_id,
                        "agent_message_delta",
                        "coding_agent",
                        {
                            "message_id": ref_msg_id,
                            "display_name": f"{AGENT_DISPLAY_NAMES['coding_agent']} (v{next_revision})",
                            "revision": next_revision,
                            "delta": delta,
                            "index": ref_delta_idx,
                        },
                        message_id=ref_msg_id,
                        is_demo=provider.is_demo,
                    )
                ref_delta_idx += 1

            refined = await provider.refine_coding_proposal(
                prompt=prompt,
                previous_proposal=prev_proposal,
                previous_diff=prev_diff,
                judge_result=judge_res,
                repo_context=repo_context,
                on_delta=on_ref_delta,
            )
            total_usage.add(refined.usage)
            self._check_limits(cancel_flag, start_monotonic, total_usage, settings)

            self._save_message(
                ref_msg_id,
                conversation_id,
                run_id,
                "coding_agent",
                refined.public_message,
                status="completed",
            )
            await event_bus.emit(
                conversation_id,
                run_id,
                "agent_message_completed",
                "coding_agent",
                {
                    "message_id": ref_msg_id,
                    "display_name": f"{AGENT_DISPLAY_NAMES['coding_agent']} (v{next_revision})",
                    "revision": next_revision,
                    "text": refined.public_message,
                    "notes": refined.notes,
                },
                message_id=ref_msg_id,
                is_demo=refined.is_demo,
            )

            v2_patch_id: Optional[str] = None
            if repo_path is not None and refined.proposed_files:
                diff_v2 = await asyncio.to_thread(
                    build_isolated_unified_diff, repo_path, refined.proposed_files
                )
                if diff_v2.status == "proposed" and diff_v2.diff:
                    v2_patch_id = f"patch_{uuid.uuid4().hex[:12]}"
                    with SessionLocal() as db:
                        db.add(
                            PatchArtifact(
                                id=v2_patch_id,
                                run_id=run_id,
                                revision=next_revision,
                                diff=diff_v2.diff,
                                files_json=json.dumps(
                                    [f.model_dump() for f in diff_v2.files], ensure_ascii=False
                                ),
                                source="isolated_workspace",
                                status="proposed",
                                lines_added=diff_v2.lines_added,
                                lines_removed=diff_v2.lines_removed,
                            )
                        )
                        db.commit()
                    await event_bus.emit(
                        conversation_id,
                        run_id,
                        "patch_proposed",
                        "coding_agent",
                        {
                            "artifact_id": v2_patch_id,
                            "revision": next_revision,
                            "files_changed": len(diff_v2.files),
                            "files": [f.model_dump() for f in diff_v2.files],
                            "lines_added": diff_v2.lines_added,
                            "lines_removed": diff_v2.lines_removed,
                            "is_demo": refined.is_demo,
                        },
                        is_demo=refined.is_demo,
                    )

            # Se la verifica sandbox è abilitata, riesegue i controlli pubblici/repo sulla revisione v2 (MAI test_code riservati)
            ver_report: Optional[VerificationReport] = None
            if settings.enable_sandbox_verification and (repo_path is not None or public_verifier_checks_code or has_dataset_item):
                ver_report = await run_isolated_verification(
                    repo_path=repo_path,
                    proposed_files=refined.proposed_files,
                    settings=settings,
                    public_verifier_checks_code=public_verifier_checks_code,
                    dataset_entry_point=dataset_entry_point,
                    generated_text=refined.public_message,
                    allow_static_fallback=has_dataset_item,
                )
                await event_bus.emit(
                    conversation_id,
                    run_id,
                    "verification_result",
                    "verification_tool",
                    {**ver_report.to_dict(), "revision": next_revision},
                    is_demo=provider.is_demo,
                )
                with SessionLocal() as db:
                    dec = db.execute(
                        select(AgentDecision).where(AgentDecision.run_id == run_id)
                    ).scalar_one_or_none()
                    if dec is not None:
                        dec.verification_status = ver_report.status
                        db.commit()

            final_msg_id = f"msg_{uuid.uuid4().hex[:12]}"
            ver_suffix = ""
            if ver_report is not None:
                ver_suffix = (
                    "\n\n**Verifica tecnica (v2):** test isolati superati."
                    if ver_report.status == "passed"
                    else f"\n\n**Verifica tecnica (v2):** {ver_report.reason}"
                )
            final_text = (
                f"**Revisione v{next_revision} completata** secondo le indicazioni di Agente Judge.\n\n"
                f"{refined.public_message}{ver_suffix}"
            )
            self._save_message(
                final_msg_id,
                conversation_id,
                run_id,
                "assistant",
                final_text,
                status="completed",
            )
            await event_bus.emit(
                conversation_id,
                run_id,
                "final_response",
                "assistant",
                {
                    "message_id": final_msg_id,
                    "text": final_text,
                    "revision": next_revision,
                    "debate_executed": True,
                    "patch_artifact_id": v2_patch_id,
                },
                message_id=final_msg_id,
                is_demo=provider.is_demo,
            )

            elapsed_ms = prev_latency + int((time.monotonic() - start_monotonic) * 1000)
            correctness, eval_method, eval_details = await self._evaluate_ground_truth(
                run_id, refined.public_message, final_text, settings, provider.is_demo
            )
            self._update_run_status(
                run_id,
                "completed",
                refinement_count=next_revision - 1,
                usage=total_usage,
                latency_ms=elapsed_ms,
                predicted_correctness=correctness,
                evaluation_method=eval_method if eval_method != "none" else None,
                evaluation_details=eval_details,
                ended=True,
            )
            await event_bus.emit(
                conversation_id,
                run_id,
                "run_finished",
                "system",
                {
                    "status": "completed",
                    "revision": next_revision,
                    "latency_ms": elapsed_ms,
                    "input_tokens": total_usage.input_tokens,
                    "output_tokens": total_usage.output_tokens,
                    "cost_usd": total_usage.cost_usd,
                    "measurement_source": total_usage.measurement_source,
                },
                is_demo=provider.is_demo,
            )
        except (RunCancelledException, asyncio.CancelledError):
            self._update_run_status(run_id, "cancelled", error="Raffinamento annullato dall'utente.", ended=True)
            await event_bus.emit(
                conversation_id,
                run_id,
                "run_cancelled",
                "system",
                {"status": "cancelled", "reason": "Raffinamento annullato dall'utente."},
                is_demo=provider.is_demo,
            )
        except ProviderError as exc:
            await self._fail_run(
                conversation_id, run_id, str(exc), start_monotonic, total_usage, provider.is_demo, code=exc.code
            )
        except Exception as exc:
            await self._fail_run(
                conversation_id,
                run_id,
                f"Errore interno durante il raffinamento v2: {type(exc).__name__}",
                start_monotonic,
                total_usage,
                provider.is_demo,
                code="refinement_error",
            )


orchestrator = RunOrchestrator()
