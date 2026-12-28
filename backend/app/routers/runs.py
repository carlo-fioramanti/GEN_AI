"""API per singole run (sia Chat sia Esperimenti): stato, annullamento, patch diff, dibattito e replay."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import AGENT_DISPLAY_NAMES
from app.database import get_db
from app.models import (
    AgentDecision,
    Conversation,
    Experiment,
    PatchArtifact,
    Project,
    Run,
    RunEvent,
)
from app.schemas import (
    DebateDetailResponse,
    DebateRoundMessageOut,
    DebateRoundOut,
    JudgeVerdictOut,
    MetricsSourceFilter,
    PatchArtifactOut,
    PatchFileSummary,
    ProviderModeFilter,
    RefineRunResponse,
    ReplayResponse,
    RunSummaryOut,
    SimulationOut,
    VerificationOut,
)
from app.services.event_bus import run_event_to_schema
from app.services.experiment_service import run_to_summary
from app.services.orchestrator import orchestrator
from app.services.origin_utils import classify_run_origin, is_mock_provider

router = APIRouter(prefix="/api/runs", tags=["runs"])


def _patch_to_out(patch: PatchArtifact) -> PatchArtifactOut:
    try:
        files_raw = json.loads(patch.files_json or "[]")
    except json.JSONDecodeError:
        files_raw = []
    return PatchArtifactOut(
        id=patch.id,
        run_id=patch.run_id,
        revision=int(patch.revision or 1),
        status=patch.status,
        source=patch.source,
        diff=patch.diff,
        files=[PatchFileSummary(**f) for f in files_raw],
        lines_added=patch.lines_added,
        lines_removed=patch.lines_removed,
        created_at=patch.created_at,
    )


def _resolve_run_context(db: Session, run: Run) -> tuple[str, Optional[str], Optional[str]]:
    conv_title: Optional[str] = None
    exp_name: Optional[str] = None
    if run.conversation_id:
        conv = db.get(Conversation, run.conversation_id)
        conv_title = conv.title if conv else "Chat"
    if run.experiment_id:
        exp = db.get(Experiment, run.experiment_id)
        exp_name = exp.name if exp else "Esperimento"

    if exp_name:
        return f"Esperimento: {exp_name}", conv_title, exp_name
    if conv_title:
        return f"Chat: {conv_title}", conv_title, None
    return "Esecuzione", None, None


@router.get("", response_model=List[RunSummaryOut])
def list_runs(
    limit: int = Query(default=40, ge=1, le=200),
    source: MetricsSourceFilter = Query(default="all"),
    provider_mode: ProviderModeFilter = Query(default="all"),
    experiment_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> List[RunSummaryOut]:
    stmt = select(Run).order_by(Run.started_at.desc())
    if experiment_id:
        stmt = stmt.where(Run.experiment_id == experiment_id)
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
        mock_flag = is_mock_provider(r.provider, r.measurement_source)
        if provider_mode == "real" and mock_flag:
            continue
        if provider_mode == "mock" and not mock_flag:
            continue
        filtered.append(r)
        if len(filtered) >= limit:
            break
    return [run_to_summary(r) for r in filtered]


@router.get("/{run_id}", response_model=RunSummaryOut)
def get_run(run_id: str, db: Session = Depends(get_db)) -> RunSummaryOut:
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run non trovata.")
    return run_to_summary(run)


@router.post("/{run_id}/cancel")
def cancel_run(run_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run non trovata.")
    if run.status in {"completed", "failed", "cancelled"}:
        return {"run_id": run_id, "status": run.status, "cancelled": False}
    signalled = orchestrator.cancel_run(run_id)
    if not signalled:
        run.status = "cancelled"
        run.error = "Esecuzione interrotta dall'utente."
        db.commit()
    return {"run_id": run_id, "status": "cancelling" if signalled else "cancelled", "cancelled": True}


@router.post("/{run_id}/refine", response_model=RefineRunResponse, status_code=status.HTTP_202_ACCEPTED)
async def refine_run(run_id: str, db: Session = Depends(get_db)) -> RefineRunResponse:
    """Richiede ad Agente Code una revisione v2 della proposta/patch secondo il verdetto del Judge."""
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run non trovata.")
    if orchestrator.is_running(run_id) or run.status not in {"completed"}:
        raise HTTPException(
            status_code=409,
            detail="La run deve essere completata prima di avviare il raffinamento v2.",
        )
    decision = (
        db.execute(select(AgentDecision).where(AgentDecision.run_id == run_id))
        .scalars()
        .first()
    )
    if decision is None or decision.judge_verdict != "changes_requested":
        raise HTTPException(
            status_code=400,
            detail="Il raffinamento v2 è disponibile quando Agente Judge restituisce 'changes_requested'.",
        )

    next_rev = int(run.refinement_count or 0) + 2
    orchestrator.start_refinement_background(run_id)
    return RefineRunResponse(run_id=run_id, status="refining", revision=next_rev)


@router.get("/{run_id}/patches", response_model=List[PatchArtifactOut])
def get_run_patches(run_id: str, db: Session = Depends(get_db)) -> List[PatchArtifactOut]:
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run non trovata.")
    rows = (
        db.execute(
            select(PatchArtifact)
            .where(PatchArtifact.run_id == run_id)
            .order_by(PatchArtifact.revision.asc(), PatchArtifact.created_at.asc())
        )
        .scalars()
        .all()
    )
    return [_patch_to_out(p) for p in rows]


@router.get("/{run_id}/patch")
def get_run_patch(
    run_id: str,
    format: str = Query(default="json"),
    revision: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
):
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run non trovata.")
    stmt = select(PatchArtifact).where(PatchArtifact.run_id == run_id)
    if revision is not None:
        stmt = stmt.where(PatchArtifact.revision == revision)
    stmt = stmt.order_by(PatchArtifact.revision.desc(), PatchArtifact.created_at.desc()).limit(1)
    patch = db.execute(stmt).scalars().first()
    if patch is None:
        if format == "raw":
            raise HTTPException(status_code=404, detail="Nessuna patch prodotta per questa run.")
        return PatchArtifactOut(
            id="none",
            run_id=run_id,
            revision=1,
            status="not_applicable" if not run.project_id else "empty",
            source="none",
            diff="",
            files=[],
            lines_added=0,
            lines_removed=0,
            created_at=run.started_at,
        )

    if format == "raw":
        suffix = f"_v{patch.revision}" if (patch.revision or 1) > 1 else ""
        return PlainTextResponse(
            content=patch.diff,
            media_type="text/x-diff; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{run_id}{suffix}.diff"'},
        )
    return _patch_to_out(patch)


@router.get("/{run_id}/debate", response_model=DebateDetailResponse)
def get_run_debate(run_id: str, db: Session = Depends(get_db)) -> DebateDetailResponse:
    """Ricostruisce la vista Dibattito dagli eventi persistiti (sia per Chat sia per Esperimenti)."""
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run non trovata.")

    context_label, conv_title, exp_name = _resolve_run_context(db, run)
    project_name: Optional[str] = None
    if run.project_id:
        proj = db.get(Project, run.project_id)
        project_name = proj.name if proj else None

    decision = (
        db.execute(select(AgentDecision).where(AgentDecision.run_id == run_id))
        .scalars()
        .first()
    )
    patches_rows = (
        db.execute(
            select(PatchArtifact)
            .where(PatchArtifact.run_id == run_id)
            .order_by(PatchArtifact.revision.asc(), PatchArtifact.created_at.asc())
        )
        .scalars()
        .all()
    )
    patches_out = [_patch_to_out(p) for p in patches_rows]
    latest_patch_out = patches_out[-1] if patches_out else None
    event_rows = (
        db.execute(
            select(RunEvent)
            .where(RunEvent.run_id == run_id)
            .order_by(RunEvent.seq.asc())
        )
        .scalars()
        .all()
    )
    events = [run_event_to_schema(e) for e in event_rows]

    initial_proposal: Optional[DebateRoundMessageOut] = None
    refinement_proposal: Optional[DebateRoundMessageOut] = None
    simulation: Optional[SimulationOut] = None
    rounds_map: Dict[int, DebateRoundOut] = {}
    participants_seen: List[str] = []
    participant_status: Dict[str, str] = {}
    verification: Optional[VerificationOut] = None
    judge_decision: Optional[JudgeVerdictOut] = None
    final_response: Optional[str] = None

    for evt in events:
        etype = evt.type
        p = evt.payload

        if etype == "agent_started" and evt.actor in {
            "coding_agent",
            "reviewer_a",
            "reviewer_b",
            "simulator_agent",
            "judge",
        }:
            if evt.actor not in participants_seen:
                participants_seen.append(evt.actor)
            participant_status[evt.actor] = "running"

        elif etype == "debate_round_started":
            ridx = int(p.get("round_index", 1))
            rev_participants = [
                a for a in (p.get("participants") or []) if a in {"reviewer_a", "reviewer_b"}
            ] or ["reviewer_a", "reviewer_b"]
            rounds_map.setdefault(
                ridx,
                DebateRoundOut(
                    round_index=ridx,
                    title=str(p.get("title") or f"Round {ridx}"),
                    status="in_progress",
                    participants=rev_participants,
                    messages=[],
                ),
            )

        elif etype == "debate_round_completed":
            ridx = int(p.get("round_index", 1))
            if ridx in rounds_map:
                rounds_map[ridx].status = "completed"

        elif etype in {"agent_message_completed", "reviewer_message"} and evt.actor in {
            "coding_agent",
            "reviewer_a",
            "reviewer_b",
            "simulator_agent",
            "judge",
        }:
            if evt.actor not in participants_seen:
                participants_seen.append(evt.actor)
            participant_status[evt.actor] = "completed"

            msg_obj = DebateRoundMessageOut(
                event_id=evt.id,
                message_id=evt.message_id,
                actor=evt.actor,
                display_name=str(p.get("display_name") or AGENT_DISPLAY_NAMES.get(evt.actor, evt.actor)),
                text=str(p.get("text") or ""),
                timestamp=evt.timestamp,
                is_demo=evt.is_demo,
            )

            # Blocco 1: proposta iniziale di Agente Code; eventuali revisioni v2+ in refinement_proposal
            if evt.actor == "coding_agent":
                rev = int(p.get("revision") or 1)
                if rev > 1 or initial_proposal is not None:
                    refinement_proposal = msg_obj
                else:
                    initial_proposal = msg_obj
                continue

            # Blocco 4: il verdetto del Judge è reso nella JudgeVerdictCard (nessuna duplicazione nell'ultimo round)
            if evt.actor == "judge":
                continue

            # Condizione E (Simulazione): resa nella card SimulationOut, non nei round di dibattito
            if evt.actor == "simulator_agent":
                continue

            # Blocco 2: Round 1..N riservati esclusivamente al confronto Research <-> Critic
            ridx = int(p.get("round_index") or 1)
            if ridx not in rounds_map:
                default_title = (
                    "Valutazioni indipendenti" if ridx == 1 else f"Round {ridx}"
                )
                rounds_map[ridx] = DebateRoundOut(
                    round_index=ridx,
                    title=default_title,
                    status="completed" if run.status == "completed" else "in_progress",
                    participants=[evt.actor],
                    messages=[],
                )
            rounds_map[ridx].messages.append(msg_obj)
            if evt.actor not in rounds_map[ridx].participants:
                rounds_map[ridx].participants.append(evt.actor)

        elif etype == "simulation_completed":
            if "simulator_agent" not in participants_seen:
                participants_seen.append("simulator_agent")
            participant_status["simulator_agent"] = "completed"
            simulation = SimulationOut(
                risk_assessment=str(p.get("risk_assessment") or "medium"),
                recommended_decision=str(p.get("recommended_decision") or "uncertain"),
                predicted_consequences=list(p.get("predicted_consequences") or []),
                potential_failures=list(p.get("potential_failures") or []),
                public_message=str(p.get("public_message") or ""),
                timestamp=evt.timestamp,
            )

        elif etype == "verification_result":
            verification = VerificationOut(
                status=str(p.get("status") or "unavailable"),
                command=p.get("command"),
                checks=list(p.get("checks") or []),
                reason=p.get("reason"),
                output=p.get("output"),
                evidence_verdict=p.get("evidence_verdict"),
                evidence_scope=p.get("evidence_scope"),
                provenance=list(p.get("provenance") or []),
            )

        elif etype == "judge_decision":
            if "judge" not in participants_seen:
                participants_seen.append("judge")
            participant_status["judge"] = "completed"
            judge_decision = JudgeVerdictOut(
                verdict=str(p.get("verdict") or "uncertain"),
                summary=str(p.get("summary") or ""),
                issues=list(p.get("issues") or []),
                suggested_action=p.get("suggested_action"),
                timestamp=evt.timestamp,
            )

        elif etype == "final_response":
            final_response = str(p.get("text") or "")

    ordered_rounds = [rounds_map[k] for k in sorted(rounds_map.keys())]
    participants_list = [
        {
            "id": actor,
            "display_name": AGENT_DISPLAY_NAMES.get(actor, actor),
            "status": participant_status.get(actor, "completed"),
        }
        for actor in participants_seen
    ]

    route_signals: Dict[str, Any] = {}
    if decision and decision.route_signals_json:
        try:
            route_signals = json.loads(decision.route_signals_json)
        except json.JSONDecodeError:
            route_signals = {}

    if run.conversation_id:
        last_event_seq = int(
            db.execute(
                select(func.coalesce(func.max(RunEvent.seq), 0)).where(
                    RunEvent.conversation_id == run.conversation_id
                )
            ).scalar_one()
        )
    else:
        last_event_seq = events[-1].seq if events else 0

    return DebateDetailResponse(
        run=run_to_summary(run),
        origin=classify_run_origin(run),
        context_label=context_label,
        conversation_title=conv_title,
        experiment_name=exp_name,
        project_name=project_name,
        issue_difficulty=decision.issue_difficulty if decision else None,
        difficulty_reason=decision.difficulty_reason if decision else None,
        route_strategy=decision.route_strategy if decision else run.selected_strategy,
        requested_strategy=decision.requested_strategy if decision else run.requested_strategy,
        fallback_reason=decision.fallback_reason if decision else run.fallback_reason,
        route_reason=decision.route_reason if decision else None,
        route_signals=route_signals,
        participants=participants_list,
        initial_proposal=initial_proposal,
        refinement_proposal=refinement_proposal,
        simulation=simulation,
        rounds=ordered_rounds,
        verification=verification,
        judge_decision=judge_decision,
        final_response=final_response,
        patch=latest_patch_out,
        patches=patches_out,
        last_event_seq=last_event_seq,
    )


@router.get("/{run_id}/replay", response_model=ReplayResponse)
def get_run_replay(run_id: str, db: Session = Depends(get_db)) -> ReplayResponse:
    """Restituisce la sequenza esatta degli eventi persistiti per riproduzione storica offline."""
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run non trovata.")
    context_label, _, _ = _resolve_run_context(db, run)
    rows = (
        db.execute(
            select(RunEvent).where(RunEvent.run_id == run_id).order_by(RunEvent.seq.asc())
        )
        .scalars()
        .all()
    )
    events = [run_event_to_schema(r) for r in rows]
    return ReplayResponse(
        run=run_to_summary(run),
        origin=classify_run_origin(run),
        conversation_title=context_label,
        total_events=len(events),
        events=events,
    )
