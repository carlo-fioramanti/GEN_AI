"""Event bus in-process con persistenza DB-first e streaming SSE ordinato per seq.

Ogni evento viene scritto su SQLite (con sequenza monotona per conversazione)
PRIMA di essere recapitato ai subscriber SSE attivi, garantendo coerenza,
replay completo e riconnessione tramite Last-Event-ID / after_seq senza duplicati.
"""

from __future__ import annotations

import asyncio
import json
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Conversation, RunEvent
from app.schemas import RunEventOut


class ConversationEventBus:
    """Gestisce persistenza ordinata degli eventi e fan-out SSE asincrono."""

    def __init__(self) -> None:
        self._seq_lock = threading.Lock()
        self._subscribers: Dict[str, Set[asyncio.Queue[RunEventOut]]] = {}

    def subscribe(self, conversation_id: str) -> asyncio.Queue[RunEventOut]:
        queue: asyncio.Queue[RunEventOut] = asyncio.Queue(maxsize=500)
        self._subscribers.setdefault(conversation_id, set()).add(queue)
        return queue

    def unsubscribe(self, conversation_id: str, queue: asyncio.Queue[RunEventOut]) -> None:
        subs = self._subscribers.get(conversation_id)
        if not subs:
            return
        subs.discard(queue)
        if not subs:
            self._subscribers.pop(conversation_id, None)

    def _persist_event(
        self,
        conversation_id: str,
        run_id: str,
        event_type: str,
        actor: str,
        payload: Dict[str, Any],
        message_id: Optional[str] = None,
        is_demo: bool = False,
        db: Optional[Session] = None,
    ) -> RunEventOut:
        own_session = db is None
        session = db or SessionLocal()
        try:
            with self._seq_lock:
                max_seq = session.execute(
                    select(func.coalesce(func.max(RunEvent.seq), 0)).where(
                        RunEvent.conversation_id == conversation_id
                    )
                ).scalar_one()
                next_seq = int(max_seq) + 1
                now = datetime.now(timezone.utc)
                event_id = f"evt_{uuid.uuid4().hex[:12]}"

                record = RunEvent(
                    id=event_id,
                    conversation_id=conversation_id,
                    run_id=run_id,
                    seq=next_seq,
                    type=event_type,
                    actor=actor,
                    message_id=message_id,
                    payload_json=json.dumps(payload, ensure_ascii=False),
                    is_demo=is_demo,
                    timestamp=now,
                )
                session.add(record)

                conv = session.get(Conversation, conversation_id)
                if conv is not None:
                    conv.updated_at = now

                session.commit()

                return RunEventOut(
                    id=event_id,
                    conversation_id=conversation_id,
                    run_id=run_id,
                    seq=next_seq,
                    type=event_type,
                    actor=actor,
                    message_id=message_id,
                    timestamp=now,
                    payload=payload,
                    is_demo=is_demo,
                )
        finally:
            if own_session:
                session.close()

    async def emit(
        self,
        conversation_id: str,
        run_id: str,
        event_type: str,
        actor: str,
        payload: Dict[str, Any],
        message_id: Optional[str] = None,
        is_demo: bool = False,
        db: Optional[Session] = None,
    ) -> RunEventOut:
        """Persiste l'evento su DB e lo trasmette a tutti i listener SSE della conversazione."""
        event = self._persist_event(
            conversation_id=conversation_id,
            run_id=run_id,
            event_type=event_type,
            actor=actor,
            payload=payload,
            message_id=message_id,
            is_demo=is_demo,
            db=db,
        )
        subscribers = list(self._subscribers.get(conversation_id, ()))
        for queue in subscribers:
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                # Se un client è troppo lento, scarta il vecchio buffer; recupererà via after_seq
                try:
                    queue.get_nowait()
                    queue.put_nowait(event)
                except asyncio.QueueEmpty:
                    pass
        return event

    def load_events_after(
        self,
        db: Session,
        conversation_id: str,
        after_seq: int = 0,
    ) -> List[RunEventOut]:
        rows = (
            db.execute(
                select(RunEvent)
                .where(RunEvent.conversation_id == conversation_id, RunEvent.seq > after_seq)
                .order_by(RunEvent.seq.asc())
            )
            .scalars()
            .all()
        )
        return [run_event_to_schema(r) for r in rows]


def run_event_to_schema(row: RunEvent) -> RunEventOut:
    try:
        payload = json.loads(row.payload_json or "{}")
    except json.JSONDecodeError:
        payload = {}
    ts = row.timestamp
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return RunEventOut(
        id=row.id,
        conversation_id=row.conversation_id,
        run_id=row.run_id,
        seq=row.seq,
        type=row.type,
        actor=row.actor,
        message_id=row.message_id,
        timestamp=ts,
        payload=payload,
        is_demo=bool(row.is_demo),
    )


event_bus = ConversationEventBus()
