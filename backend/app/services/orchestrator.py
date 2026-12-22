"""Orchestratore asincrono della pipeline multi-agente di AgentDebate.

Flusso fedele a `diagrams/diagramma_originale_utente.webp` e `diagrams/architettura_app.mmd`:
1. Richiesta utente + contesto progetto (opzionale)
2. In parallelo: Coding Agent (Agente Code) + Difficulty Estimator
3. Se repository presente e file proposti -> unified diff isolato + Patch Analyzer statico;
   altrimenti `patch_analyzed(status="not_applicable")` senza diff fittizi
4. Router deterministico attende entrambi i rami e sceglie:
   - `direct`: risposta diretta di Agente Code, nessun dibattito né Judge
   - `debate_judge`: round pubblici Agente Research ↔ Agente Critic + Agente Judge + Risposta finale
   - `debate_judge_verify`: come sopra + verifica tecnica isolata (o fallback trasparente `unavailable`)
5. Persistenza DB-first di tutti gli eventi + streaming SSE in tempo reale + cancellazione cooperativa.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import AGENT_DISPLAY_NAMES, Settings, get_settings
from app.database import SessionLocal
from app.models import (
    AgentDecision,
    AppSettingsRecord,
    Conversation,
    DatasetItem,
    Message,
    PatchArtifact,
    Run,
)
from app.providers import get_llm_provider
from app.providers.base import (
    CodingResult,
    DifficultyResult,
    ProviderError,
    RepoContext,
    UsageStats,
)
from app.services.event_bus import event_bus
from app.services.patch_analyzer import PatchAnalysisResult, analyze_unified_diff
from app.services.repo_service import (
    build_isolated_unified_diff,
    load_repo_context,
    resolve_authorized_repo_path,
)
from app.services.router_service import decide_route, get_router_policy
from app.services.verification_service import VerificationReport, run_isolated_verification


class RunCancelledException(Exception):
    """Segnala l'interruzione cooperativa della run richiesta dall'utente."""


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

    async def execute_run_inline(self, run_id: str, cancel_flag: Optional[asyncio.Event] = None) -> None:
        flag = cancel_flag or asyncio.Event()
        self._cancel_flags[run_id] = flag
        await self._execute_run_wrapper(run_id, flag)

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

    async def _execute_run_wrapper(self, run_id: str, cancel_flag: asyncio.Event) -> None:
        try:
            await self._execute_run(run_id, cancel_flag)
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
        selected_strategy: Optional[str] = None,
        total_rounds: Optional[int] = None,
        usage: Optional[UsageStats] = None,
        latency_ms: Optional[int] = None,
        error: Optional[str] = None,
        predicted_correctness: Optional[bool] = None,
        ended: bool = False,
    ) -> None:
        with SessionLocal() as db:
            run = db.get(Run, run_id)
            if run is None:
                return
            run.status = status
            if selected_strategy is not None:
                run.selected_strategy = selected_strategy
            if total_rounds is not None:
                run.total_rounds = total_rounds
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
            if ended:
                run.ended_at = datetime.now(timezone.utc)
            db.commit()

    def _save_message(
        self,
        message_id: str,
        conversation_id: str,
        run_id: str,
        actor: str,
        text: str,
        status: str = "completed",
        round_index: Optional[int] = None,
    ) -> None:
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

    def _evaluate_ground_truth(self, run_id: str, final_text: str) -> Optional[bool]:
        """Valuta la correttezza SOLO se la run deriva da un item di dataset con ground truth."""
        with SessionLocal() as db:
            run = db.get(Run, run_id)
            if run is None or not run.dataset_item_id:
                return None
            item = db.get(DatasetItem, run.dataset_item_id)
            if item is None:
                return None
            keywords: List[str] = []
            try:
                keywords = json.loads(item.expected_keywords_json or "[]")
            except json.JSONDecodeError:
                keywords = []
            expected_answer = (item.expected_answer or "").strip()
            if not keywords and not expected_answer:
                return None

            haystack = final_text.lower()
            if keywords:
                matched = sum(1 for kw in keywords if kw.strip().lower() in haystack)
                return matched >= max(1, int(len(keywords) * 0.6 + 0.4))
            return expected_answer.lower() in haystack

    async def _execute_run(self, run_id: str, cancel_flag: asyncio.Event) -> None:
        settings = get_settings()
        provider = get_llm_provider(settings)
        start_monotonic = time.monotonic()
        total_usage = UsageStats(
            input_tokens=0,
            output_tokens=0,
            cost_usd=None,
            measurement_source="mock" if provider.is_demo else "provider_reported",
        )

        # Carica metadati della run e cronologia recente
        with SessionLocal() as db:
            run = db.get(Run, run_id)
            if run is None:
                return
            conversation_id = run.conversation_id
            project_id = run.project_id
            prompt = run.task_prompt
            debate_mode = run.debate_mode
            force_verification = bool(run.force_verification)
            policy = get_router_policy(db)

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

            repo_context: Optional[RepoContext] = None
            repo_path: Optional[Path] = None
            if project_id:
                try:
                    _, repo_path = resolve_authorized_repo_path(db, project_id, settings)
                    repo_context = load_repo_context(db, project_id, settings)
                except (ValueError, PermissionError) as exc:
                    await self._fail_run(
                        conversation_id, run_id, str(exc), start_monotonic, total_usage, provider.is_demo
                    )
                    return

        try:
            self._check_limits(cancel_flag, start_monotonic, total_usage, settings)
            self._update_run_status(run_id, "coding")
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
                    "has_repository": repo_context is not None,
                    "project_name": repo_context.project_name if repo_context else None,
                },
                is_demo=provider.is_demo,
            )

            # ------------------------------------------------------------------
            # FASE 1 — Esecuzione PARALLELA: Coding Agent + Difficulty Estimator
            # ------------------------------------------------------------------
            coding_msg_id = f"msg_{uuid.uuid4().hex[:12]}"
            await event_bus.emit(
                conversation_id,
                run_id,
                "agent_started",
                "coding_agent",
                {"display_name": AGENT_DISPLAY_NAMES["coding_agent"], "message_id": coding_msg_id},
                message_id=coding_msg_id,
                is_demo=provider.is_demo,
            )
            await event_bus.emit(
                conversation_id,
                run_id,
                "agent_started",
                "difficulty_estimator",
                {"display_name": AGENT_DISPLAY_NAMES["difficulty_estimator"]},
                is_demo=provider.is_demo,
            )

            coding_delta_idx = 0

            async def on_coding_delta(delta: str) -> None:
                nonlocal coding_delta_idx
                if cancel_flag.is_set():
                    raise RunCancelledException("Esecuzione annullata dall'utente.")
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
                # Evita task orfani in caso di errore o cancellazione
                for t in (coding_task, estimator_task):
                    if not t.done():
                        t.cancel()
                await asyncio.gather(coding_task, estimator_task, return_exceptions=True)
                raise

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
            self._update_run_status(run_id, "analyzing", usage=total_usage)
            patch_artifact_id: Optional[str] = None
            patch_diff_text: Optional[str] = None
            patch_analysis: PatchAnalysisResult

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

            await event_bus.emit(
                conversation_id,
                run_id,
                "patch_analyzed",
                "patch_analyzer",
                patch_analysis.to_dict(),
                is_demo=provider.is_demo,
            )

            # ------------------------------------------------------------------
            # FASE 3 — Router deterministico (attende Difficulty + Patch Analysis)
            # ------------------------------------------------------------------
            self._check_limits(cancel_flag, start_monotonic, total_usage, settings)
            self._update_run_status(run_id, "routing", usage=total_usage)

            verification_available = bool(
                settings.enable_sandbox_verification
                and repo_path is not None
                and any(repo_path.rglob("test_*.py"))
            )
            routing = decide_route(
                issue_difficulty=difficulty_result.difficulty,
                patch_analysis=patch_analysis,
                user_override=debate_mode,
                force_verification=force_verification,
                verification_available=verification_available,
                policy=policy,
            )

            with SessionLocal() as db:
                decision_rec = AgentDecision(
                    id=f"dec_{uuid.uuid4().hex[:12]}",
                    run_id=run_id,
                    issue_difficulty=difficulty_result.difficulty,
                    difficulty_reason=difficulty_result.reason,
                    difficulty_score=difficulty_result.score,
                    patch_features_json=json.dumps(patch_analysis.to_dict(), ensure_ascii=False),
                    route_strategy=routing.strategy,
                    route_reason=routing.reason,
                    route_signals_json=json.dumps(routing.signals, ensure_ascii=False),
                )
                db.add(decision_rec)
                db.commit()

            self._update_run_status(run_id, "routing", selected_strategy=routing.strategy, usage=total_usage)

            await event_bus.emit(
                conversation_id,
                run_id,
                "route_selected",
                "router",
                {
                    "strategy": routing.strategy,
                    "reason": routing.reason,
                    "inputs": {
                        "difficulty": difficulty_result.difficulty,
                        "patch_status": patch_analysis.status,
                        "files_changed": patch_analysis.files_changed,
                        "critical_files_touched": patch_analysis.critical_files_touched,
                        "verification_available": verification_available,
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

                latency_ms = int((time.monotonic() - start_monotonic) * 1000)
                correctness = self._evaluate_ground_truth(run_id, final_text)
                self._update_run_status(
                    run_id,
                    "completed",
                    total_rounds=0,
                    usage=total_usage,
                    latency_ms=latency_ms,
                    predicted_correctness=correctness,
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
                        "latency_ms": latency_ms,
                        "input_tokens": total_usage.input_tokens,
                        "output_tokens": total_usage.output_tokens,
                        "cost_usd": total_usage.cost_usd,
                        "measurement_source": total_usage.measurement_source,
                        "total_rounds": 0,
                    },
                    is_demo=provider.is_demo,
                )
                return

            # ------------------------------------------------------------------
            # FASE 4B/C — DIBATTITO TRA REVISORI (Agente Research ↔ Agente Critic)
            # ------------------------------------------------------------------
            total_rounds = self._get_effective_max_rounds(settings, policy.enable_second_debate_round)
            self._update_run_status(run_id, "debating", total_rounds=total_rounds, usage=total_usage)

            participants = ["coding_agent", "reviewer_a", "reviewer_b", "judge"]
            debate_transcript: List[Dict[str, str]] = []

            for round_idx in range(1, total_rounds + 1):
                self._check_limits(cancel_flag, start_monotonic, total_usage, settings)
                round_title = (
                    "Proposte e prime valutazioni"
                    if round_idx == 1
                    else (
                        "Validazione e convergenza"
                        if round_idx == total_rounds
                        else f"Approfondimento tecnico (round {round_idx})"
                    )
                )
                round_participants = (
                    ["coding_agent", "reviewer_a", "reviewer_b"]
                    if round_idx == 1
                    else ["reviewer_a", "reviewer_b"]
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
                        "participants": participants if round_idx == 1 else round_participants,
                    },
                    is_demo=provider.is_demo,
                )

                # Round 1: valutazione indipendente (Reviewer B non legge preventivamente Reviewer A!)
                round_peer_snapshot = list(debate_transcript)
                round_outputs: List[Dict[str, str]] = []

                for reviewer_role in ("reviewer_a", "reviewer_b"):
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

                    rev_delta_idx = 0

                    async def _make_rev_delta_cb(mid: str, role: str, dname: str, ridx: int):
                        nonlocal rev_delta_idx

                        async def _cb(delta: str) -> None:
                            nonlocal rev_delta_idx
                            if cancel_flag.is_set():
                                raise RunCancelledException("Esecuzione annullata dall'utente.")
                            await event_bus.emit(
                                conversation_id,
                                run_id,
                                "agent_message_delta",
                                role,
                                {
                                    "message_id": mid,
                                    "display_name": dname,
                                    "round_index": ridx,
                                    "delta": delta,
                                    "index": rev_delta_idx,
                                },
                                message_id=mid,
                                is_demo=provider.is_demo,
                            )
                            rev_delta_idx += 1

                        return _cb

                    cb = await _make_rev_delta_cb(rev_msg_id, reviewer_role, rev_name, round_idx)
                    # Nel round 1 entrambi ricevono round_peer_snapshot vuoto (indipendenti);
                    # dal round 2 vedono gli interventi pubblici precedenti.
                    visible_peers = round_peer_snapshot if round_idx == 1 else list(debate_transcript)
                    rev_res = await provider.run_reviewer(
                        reviewer_role=reviewer_role,
                        prompt=prompt,
                        coding_proposal=coding_result.public_message,
                        patch_diff=patch_diff_text,
                        round_index=round_idx,
                        peer_messages=visible_peers,
                        on_delta=cb,
                    )
                    total_usage.add(rev_res.usage)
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
                    round_outputs.append(
                        {
                            "actor": reviewer_role,
                            "display_name": rev_name,
                            "round_index": str(round_idx),
                            "text": rev_res.text,
                        }
                    )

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
            # FASE 5 — VERIFICA TECNICA ISOLATA (solo ramo debate_judge_verify)
            # ------------------------------------------------------------------
            verification_report: Optional[VerificationReport] = None
            if routing.strategy == "debate_judge_verify":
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
                )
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
                    "debate_executed": True,
                    "judge_verdict": judge_res.verdict,
                    "patch_artifact_id": patch_artifact_id,
                },
                message_id=final_msg_id,
                is_demo=provider.is_demo,
            )

            latency_ms = int((time.monotonic() - start_monotonic) * 1000)
            correctness = self._evaluate_ground_truth(run_id, final_text)
            self._update_run_status(
                run_id,
                "completed",
                total_rounds=total_rounds,
                usage=total_usage,
                latency_ms=latency_ms,
                predicted_correctness=correctness,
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
                    "latency_ms": latency_ms,
                    "input_tokens": total_usage.input_tokens,
                    "output_tokens": total_usage.output_tokens,
                    "cost_usd": total_usage.cost_usd,
                    "measurement_source": total_usage.measurement_source,
                    "total_rounds": total_rounds,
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
        conversation_id: str,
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


orchestrator = RunOrchestrator()
