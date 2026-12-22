"""API per singole run: stato, annullamento, patch diff, vista dibattito e replay."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import AGENT_DISPLAY_NAMES
from app.database import get_db
from app.models import AgentDecision, Conversation, PatchArtifact, Project, Run, RunEvent
from app.schemas import (
    DebateDetailResponse,
    DebateRoundMessageOut,
    DebateRoundOut,
    JudgeVerdictOut,
    PatchArtifactOut,
    PatchFileSummary,
    ReplayResponse,
    RunSummaryOut,
    VerificationOut,
)
from app.services.event_bus import run_event_to_schema
from app.services.experiment_service import run_to_summary
from app.services.orchestrator import orchestrator

router = APIRouter(prefix="/api/runs", tags=["runs"])


def _patch_to_out(patch: PatchArtifact) -> PatchArtifactOut:
    try:
        files_raw = json.loads(patch.files_json or "[]")
    except json.JSONDecodeError:
        files_raw = []
    return PatchArtifactOut(
        id=patch.id,
        run_id=patch.run_id,
        status=patch.status,
        source=patch.source,
        diff=patch.diff,
        files=[PatchFileSummary(**f) for f in files_raw],
        lines_added=patch.lines_added,
        lines_removed=patch.lines_removed,
        created_at=patch.created_at,
    )


@router.get("", response_model=List[RunSummaryOut])
def list_runs(
    limit: int = Query(default=40, ge=1, le=200),
    db: Session = Depends(get_db),
) -> List[RunSummaryOut]:
    rows = db.execute(select(Run).order_by(Run.started_at.desc()).limit(limit)).scalars().all()
    return [run_to_summary(r) for r in rows]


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


@router.get("/{run_id}/patch")
def get_run_patch(
    run_id: str,
    format: str = Query(default="json"),
    db: Session = Depends(get_db),
):
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run non trovata.")
    patch = (
        db.execute(select(PatchArtifact).where(PatchArtifact.run_id == run_id).limit(1))
        .scalars()
        .first()
    )
    if patch is None:
        if format == "raw":
            raise HTTPException(status_code=404, detail="Nessuna patch prodotta per questa run.")
        return PatchArtifactOut(
            id="none",
            run_id=run_id,
            status="not_applicable" if not run.project_id else "empty",
            source="none",
            diff="",
            files=[],
            lines_added=0,
            lines_removed=0,
            created_at=run.started_at,
        )

    if format == "raw":
        return PlainTextResponse(
            content=patch.diff,
            media_type="text/x-diff; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{run_id}.diff"'},
        )
    return _patch_to_out(patch)


@router.get("/{run_id}/debate", response_model=DebateDetailResponse)
def get_run_debate(run_id: str, db: Session = Depends(get_db)) -> DebateDetailResponse:
    """Ricostruisce la vista Dibattito direttamente dagli stessi eventi persistiti della chat."""
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run non trovata.")

    conv = db.get(Conversation, run.conversation_id)
    project_name: Optional[str] = None
    if run.project_id:
        proj = db.get(Project, run.project_id)
        project_name = proj.name if proj else None

    decision = (
        db.execute(select(AgentDecision).where(AgentDecision.run_id == run_id))
        .scalars()
        .first()
    )
    patch = (
        db.execute(select(PatchArtifact).where(PatchArtifact.run_id == run_id))
        .scalars()
        .first()
    )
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

    # Organizza round reali a partire dagli eventi persistiti
    rounds_map: Dict[int, DebateRoundOut] = {}
    participants_seen: List[str] = []
    participant_status: Dict[str, str] = {}
    verification: Optional[VerificationOut] = None
    judge_decision: Optional[JudgeVerdictOut] = None
    final_response: Optional[str] = None

    for evt in events:
        etype = evt.type
        p = evt.payload

        if etype == "agent_started" and evt.actor in {"coding_agent", "reviewer_a", "reviewer_b", "judge"}:
            if evt.actor not in participants_seen:
                participants_seen.append(evt.actor)
            participant_status[evt.actor] = "running"

        elif etype == "debate_round_started":
            ridx = int(p.get("round_index", 1))
            rounds_map.setdefault(
                ridx,
                DebateRoundOut(
                    round_index=ridx,
                    title=str(p.get("title") or f"Round {ridx}"),
                    status="in_progress",
                    participants=list(p.get("participants") or []),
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
            "judge",
        }:
            if evt.actor not in participants_seen:
                participants_seen.append(evt.actor)
            participant_status[evt.actor] = "completed"
            ridx = int(p.get("round_index") or 1)
            if ridx not in rounds_map:
                default_title = (
                    "Proposta iniziale"
                    if run.selected_strategy == "direct"
                    else ("Proposte e prime valutazioni" if ridx == 1 else f"Round {ridx}")
                )
                rounds_map[ridx] = DebateRoundOut(
                    round_index=ridx,
                    title=default_title,
                    status="completed" if run.status == "completed" else "in_progress",
                    participants=[evt.actor],
                    messages=[],
                )
            rounds_map[ridx].messages.append(
                DebateRoundMessageOut(
                    event_id=evt.id,
                    message_id=evt.message_id,
                    actor=evt.actor,
                    display_name=str(p.get("display_name") or AGENT_DISPLAY_NAMES.get(evt.actor, evt.actor)),
                    text=str(p.get("text") or ""),
                    timestamp=evt.timestamp,
                    is_demo=evt.is_demo,
                )
            )
            if evt.actor not in rounds_map[ridx].participants:
                rounds_map[ridx].participants.append(evt.actor)

        elif etype == "verification_result":
            verification = VerificationOut(
                status=str(p.get("status") or "unavailable"),
                command=p.get("command"),
                checks=list(p.get("checks") or []),
                reason=p.get("reason"),
                output=p.get("output"),
            )

        elif etype == "judge_decision":
            judge_decision = JudgeVerdictOut(
                verdict=str(p.get("verdict") or "uncertain"),
                summary=str(p.get("summary") or ""),
                issues=list(p.get("issues") or []),
                suggested_action=p.get("suggested_action"),
                timestamp=evt.timestamp,
            )

        elif etype == "final_response":
            final_response = str(p.get("text") or "")

    # Ordina i round cronologicamente per indice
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

    return DebateDetailResponse(
        run=run_to_summary(run),
        conversation_title=conv.title if conv else "Conversazione",
        project_name=project_name,
        issue_difficulty=decision.issue_difficulty if decision else None,
        difficulty_reason=decision.difficulty_reason if decision else None,
        route_strategy=decision.route_strategy if decision else run.selected_strategy,
        route_reason=decision.route_reason if decision else None,
        route_signals=route_signals,
        participants=participants_list,
        rounds=ordered_rounds,
        verification=verification,
        judge_decision=judge_decision,
        final_response=final_response,
        patch=_patch_to_out(patch) if patch else None,
    )


@router.get("/{run_id}/replay", response_model=ReplayResponse)
def get_run_replay(run_id: str, db: Session = Depends(get_db)) -> ReplayResponse:
    """Restituisce la sequenza esatta degli eventi persistiti per riproduzione storica offline."""
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run non trovata.")
    conv = db.get(Conversation, run.conversation_id)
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
        conversation_title=conv.title if conv else "Conversazione",
        total_events=len(events),
        events=events,
    )
