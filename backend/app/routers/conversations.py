"""API per conversazioni interattive, invio messaggi (202 Accepted) e streaming SSE con resume."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timezone
from typing import AsyncGenerator, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal, get_db
from app.models import Conversation, Message, Project, Run, RunEvent
from app.providers import get_llm_provider
from app.schemas import (
    ConversationCreate,
    ConversationOut,
    ConversationUpdate,
    SendMessageRequest,
    SendMessageResponse,
    TimelineResponse,
)
from app.services.event_bus import event_bus
from app.services.experiment_service import run_to_summary
from app.services.orchestrator import orchestrator
from app.services.repo_service import resolve_authorized_repo_path

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


def _chat_mode_to_configured_strategy(debate_mode: str, force_verification: bool) -> str:
    if debate_mode == "never":
        return "direct"
    if debate_mode == "always" and force_verification:
        return "verify"
    if debate_mode == "always":
        return "always"
    return "adaptive"


def _manual_chat_runs_stmt(conversation_id: str):
    """Seleziona esclusivamente le run manuali della Chat, escludendo record ambigui o legati a esperimenti."""
    return select(Run).where(
        Run.conversation_id == conversation_id,
        Run.experiment_id.is_(None),
        Run.dataset_id.is_(None),
    )


def _build_conversation_out(db: Session, conv: Conversation) -> ConversationOut:
    project_name: Optional[str] = None
    if conv.project_id:
        proj = db.get(Project, conv.project_id)
        project_name = proj.name if proj else None

    manual_run_ids = (
        db.execute(
            select(Run.id).where(
                Run.conversation_id == conv.id,
                Run.experiment_id.is_(None),
                Run.dataset_id.is_(None),
            )
        )
        .scalars()
        .all()
    )

    last_run = (
        db.execute(
            _manual_chat_runs_stmt(conv.id)
            .order_by(Run.started_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if manual_run_ids:
        msg_count = int(
            db.execute(
                select(func.count(Message.id)).where(
                    Message.conversation_id == conv.id,
                    (Message.run_id.is_(None)) | (Message.run_id.in_(manual_run_ids)),
                )
            ).scalar_one()
            or 0
        )
    else:
        msg_count = int(
            db.execute(
                select(func.count(Message.id)).where(
                    Message.conversation_id == conv.id,
                    Message.run_id.is_(None),
                )
            ).scalar_one()
            or 0
        )
    return ConversationOut(
        id=conv.id,
        project_id=conv.project_id,
        project_name=project_name,
        title=conv.title,
        default_debate_mode=conv.default_debate_mode,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        last_strategy=last_run.selected_strategy if last_run else None,
        last_run_status=last_run.status if last_run else None,
        message_count=msg_count,
    )


@router.post("", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: ConversationCreate,
    db: Session = Depends(get_db),
) -> ConversationOut:
    if payload.project_id:
        try:
            resolve_authorized_repo_path(db, payload.project_id)
        except (ValueError, PermissionError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    conv = Conversation(
        id=f"conv_{uuid.uuid4().hex[:10]}",
        project_id=payload.project_id,
        title=(payload.title or "Nuova conversazione").strip(),
        default_debate_mode=payload.default_debate_mode,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return _build_conversation_out(db, conv)


@router.get("", response_model=List[ConversationOut])
def list_conversations(db: Session = Depends(get_db)) -> List[ConversationOut]:
    # Le conversazioni appartengono esclusivamente alla Chat interattiva (gli esperimenti non ne creano mai).
    rows = (
        db.execute(select(Conversation).order_by(Conversation.updated_at.desc()))
        .scalars()
        .all()
    )
    return [_build_conversation_out(db, conv) for conv in rows]


@router.get("/{conversation_id}", response_model=ConversationOut)
def get_conversation(conversation_id: str, db: Session = Depends(get_db)) -> ConversationOut:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversazione non trovata.")
    return _build_conversation_out(db, conv)


@router.patch("/{conversation_id}", response_model=ConversationOut)
def update_conversation(
    conversation_id: str,
    payload: ConversationUpdate,
    db: Session = Depends(get_db),
) -> ConversationOut:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversazione non trovata.")

    if payload.title is not None and payload.title.strip():
        conv.title = payload.title.strip()
    if payload.default_debate_mode is not None:
        conv.default_debate_mode = payload.default_debate_mode
    if "project_id" in payload.model_fields_set:
        if payload.project_id:
            try:
                resolve_authorized_repo_path(db, payload.project_id)
            except (ValueError, PermissionError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            conv.project_id = payload.project_id
        else:
            conv.project_id = None

    conv.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(conv)
    return _build_conversation_out(db, conv)


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: str, db: Session = Depends(get_db)) -> None:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversazione non trovata.")
    active_runs = (
        db.execute(
            select(Run.id).where(
                Run.conversation_id == conversation_id,
                Run.experiment_id.is_(None),
                Run.dataset_id.is_(None),
            )
        )
        .scalars()
        .all()
    )
    for rid in active_runs:
        orchestrator.cancel_run(rid)
    db.delete(conv)
    db.commit()


@router.get("/{conversation_id}/timeline", response_model=TimelineResponse)
def get_timeline(
    conversation_id: str,
    after_seq: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> TimelineResponse:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversazione non trovata.")

    runs = (
        db.execute(_manual_chat_runs_stmt(conversation_id).order_by(Run.started_at.asc()))
        .scalars()
        .all()
    )
    manual_run_ids = {r.id for r in runs}

    raw_events = event_bus.load_events_after(db, conversation_id, after_seq=after_seq)
    events = [evt for evt in raw_events if evt.run_id in manual_run_ids]
    last_seq = events[-1].seq if events else after_seq
    if not events and after_seq == 0 and manual_run_ids:
        max_seq = db.execute(
            select(func.coalesce(func.max(RunEvent.seq), 0)).where(
                RunEvent.conversation_id == conversation_id,
                RunEvent.run_id.in_(manual_run_ids),
            )
        ).scalar_one()
        last_seq = int(max_seq)

    return TimelineResponse(
        conversation=_build_conversation_out(db, conv),
        last_seq=last_seq,
        events=events,
        runs=[run_to_summary(r) for r in runs],
    )


@router.post(
    "/{conversation_id}/messages",
    response_model=SendMessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def send_message(
    conversation_id: str,
    payload: SendMessageRequest,
    db: Session = Depends(get_db),
) -> SendMessageResponse:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversazione non trovata.")

    settings = get_settings()
    provider = get_llm_provider(settings)
    text = payload.content.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Il messaggio non può essere vuoto.")

    if conv.title == "Nuova conversazione":
        conv.title = text[:64].strip() + ("…" if len(text) > 64 else "")
    conv.default_debate_mode = payload.debate_mode
    conv.updated_at = datetime.now(timezone.utc)

    msg_id = f"msg_{uuid.uuid4().hex[:12]}"
    run_id = f"run_{uuid.uuid4().hex[:12]}"

    db.add(
        Message(
            id=msg_id,
            conversation_id=conversation_id,
            run_id=run_id,
            actor="user",
            display_name="Tu",
            text=text,
            status="completed",
        )
    )
    db.add(
        Run(
            id=run_id,
            origin="chat",
            conversation_id=conversation_id,
            user_message_id=msg_id,
            project_id=conv.project_id,
            task_prompt=text,
            debate_mode=payload.debate_mode,
            force_verification=payload.force_verification,
            selected_files_json=(
                json.dumps(payload.selected_files, ensure_ascii=False)
                if payload.selected_files
                else None
            ),
            configured_strategy=_chat_mode_to_configured_strategy(
                payload.debate_mode, payload.force_verification
            ),
            router_mode="hybrid_default",
            status="queued",
            provider=provider.name,
            model=provider.model_for_role("coding_agent"),
            measurement_source="mock" if provider.is_demo else "provider_reported",
        )
    )
    db.commit()

    await event_bus.emit(
        conversation_id,
        run_id,
        "user_message",
        "user",
        {"message_id": msg_id, "text": text, "display_name": "Tu"},
        message_id=msg_id,
        is_demo=provider.is_demo,
    )

    orchestrator.start_run_background(run_id)
    return SendMessageResponse(message_id=msg_id, run_id=run_id, status="queued")


@router.get("/{conversation_id}/events")
async def stream_conversation_events(
    conversation_id: str,
    request: Request,
    after_seq: int = Query(default=0, ge=0),
    last_event_id: Optional[str] = Header(default=None, alias="Last-Event-ID"),
) -> StreamingResponse:
    """Streaming Server-Sent Events con replay/resume tramite `Last-Event-ID` o `after_seq`."""
    with SessionLocal() as db:
        conv = db.get(Conversation, conversation_id)
        if conv is None:
            raise HTTPException(status_code=404, detail="Conversazione non trovata.")

    start_seq = after_seq
    if last_event_id and last_event_id.isdigit():
        start_seq = max(start_seq, int(last_event_id))

    async def event_generator() -> AsyncGenerator[str, None]:
        queue = event_bus.subscribe(conversation_id)
        last_sent_seq = start_seq
        try:
            with SessionLocal() as db:
                backlog = event_bus.load_events_after(db, conversation_id, after_seq=last_sent_seq)
            for evt in backlog:
                if evt.seq > last_sent_seq:
                    last_sent_seq = evt.seq
                    data = evt.model_dump_json()
                    yield f"id: {evt.seq}\nevent: {evt.type}\ndata: {data}\n\n"

            while True:
                if await request.is_disconnected():
                    break
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=15.0)
                    # I delta effimeri (seq == 0) vivono solo in RAM: non avanzano Last-Event-ID
                    if evt.seq == 0:
                        data = evt.model_dump_json()
                        yield f"event: {evt.type}\ndata: {data}\n\n"
                        continue
                    if evt.seq <= last_sent_seq:
                        continue
                    last_sent_seq = evt.seq
                    data = evt.model_dump_json()
                    yield f"id: {evt.seq}\nevent: {evt.type}\ndata: {data}\n\n"
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            event_bus.unsubscribe(conversation_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
