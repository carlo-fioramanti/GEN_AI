"""Gestione dataset importati (JSON/JSONL validati) e dataset demo con test unitari Python eseguibili (Pass@1)."""

from __future__ import annotations

import json
import uuid
from typing import List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Dataset, DatasetItem
from app.schemas import (
    DatasetDetailOut,
    DatasetImportRequest,
    DatasetItemIn,
    DatasetItemOut,
    DatasetOut,
)


DEMO_DATASET_ITEMS = [
    {
        "id": "demo_bfs_01",
        "prompt": (
            "Scrivi una funzione Python `shortest_path_bfs(graph, start, goal)` che trova "
            "il cammino più breve tra due nodi in un grafo non pesato usando BFS."
        ),
        "entry_point": "shortest_path_bfs",
        "expected_answer": "Cammino minimo tramite BFS con deque e set visited",
        "expected_keywords": ["shortest_path_bfs", "deque", "visited"],
        "test_code": (
            'g = {"A": ["B", "C"], "B": ["D"], "C": ["E"], "D": ["E"], "E": []}\n'
            'assert shortest_path_bfs(g, "A", "E") == ["A", "C", "E"]\n'
            'assert shortest_path_bfs(g, "A", "A") == ["A"]\n'
            'assert shortest_path_bfs(g, "E", "A") is None\n'
            'assert shortest_path_bfs(g, "Z", "A") is None\n'
        ),
        "difficulty_hint": "medium",
    },
    {
        "id": "demo_greeting_02",
        "prompt": (
            "Scrivi una funzione Python `format_greeting(name)` che restituisce un saluto normalizzato "
            "rimuovendo spazi iniziali e finali (`Ciao, <name>!`, oppure `Ciao!` se vuoto)."
        ),
        "entry_point": "format_greeting",
        "expected_answer": "format_greeting con strip() e fallback su stringa vuota",
        "expected_keywords": ["format_greeting", "strip"],
        "test_code": (
            'assert format_greeting("  Marco ") == "Ciao, Marco!"\n'
            'assert format_greeting("Anna") == "Ciao, Anna!"\n'
            'assert format_greeting("   ") == "Ciao!"\n'
            'assert format_greeting("") == "Ciao!"\n'
        ),
        "difficulty_hint": "low",
    },
    {
        "id": "demo_token_03",
        "prompt": (
            "Scrivi una funzione Python `validate_token(tokens, token, now=None)` per la validazione "
            "sicura di un token controllando revoca e scadenza temporale UTC."
        ),
        "entry_point": "validate_token",
        "expected_answer": "Controllo revoca e expires_at UTC in validate_token",
        "expected_keywords": ["validate_token", "revoked", "expires_at"],
        "test_code": (
            "from datetime import datetime, timedelta, timezone\n"
            "now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)\n"
            "store = {\n"
            '    "ok": {"user_id": "alice", "expires_at": now + timedelta(hours=1), "revoked": False},\n'
            '    "exp": {"user_id": "bob", "expires_at": now - timedelta(minutes=1), "revoked": False},\n'
            '    "rev": {"user_id": "carol", "expires_at": now + timedelta(hours=1), "revoked": True},\n'
            "}\n"
            'assert validate_token(store, "ok", now=now) == "alice"\n'
            'assert validate_token(store, "exp", now=now) is None\n'
            'assert validate_token(store, "rev", now=now) is None\n'
            'assert validate_token(store, "", now=now) is None\n'
        ),
        "difficulty_hint": "high",
    },
    {
        "id": "demo_bsearch_04",
        "prompt": (
            "Scrivi una funzione Python `binary_search(nums, target)` che esegue la ricerca binaria "
            "su una lista ordinata restituendo l'indice o -1 se non trovato."
        ),
        "entry_point": "binary_search",
        "expected_answer": "Ricerca binaria O(log n) con left/right",
        "expected_keywords": ["binary_search", "while"],
        "test_code": (
            "assert binary_search([1, 3, 5, 7, 9], 7) == 3\n"
            "assert binary_search([1, 3, 5, 7, 9], 1) == 0\n"
            "assert binary_search([1, 3, 5, 7, 9], 4) == -1\n"
            "assert binary_search([], 10) == -1\n"
        ),
        "difficulty_hint": "medium",
    },
    {
        "id": "demo_palindrome_05",
        "prompt": (
            "Scrivi una funzione Python `is_palindrome(text)` che verifica se una stringa è palindroma "
            "ignorando maiuscole, spazi e punteggiatura."
        ),
        "entry_point": "is_palindrome",
        "expected_answer": "Normalizzazione caratteri alfanumerici e confronto inverso",
        "expected_keywords": ["is_palindrome", "isalnum"],
        "test_code": (
            'assert is_palindrome("I topi non avevano nipoti") is True\n'
            'assert is_palindrome("A man, a plan, a canal: Panama!") is True\n'
            'assert is_palindrome("AgentDebate") is False\n'
            'assert is_palindrome("") is True\n'
        ),
        "difficulty_hint": "low",
    },
]


def _dataset_to_out(ds: Dataset) -> DatasetOut:
    return DatasetOut(
        id=ds.id,
        name=ds.name,
        description=ds.description,
        source_format=ds.source_format,
        has_ground_truth=bool(ds.has_ground_truth),
        has_executable_tests=bool(ds.has_executable_tests),
        item_count=ds.item_count,
        is_demo=bool(ds.is_demo),
        created_at=ds.created_at,
    )


def _item_to_out(m: DatasetItem) -> DatasetItemOut:
    return DatasetItemOut(
        id=m.id,
        external_id=m.external_id,
        prompt=m.prompt,
        expected_answer=m.expected_answer,
        expected_keywords=json.loads(m.expected_keywords_json or "[]"),
        test_code=m.test_code,
        entry_point=m.entry_point,
        starter_code=m.starter_code,
        difficulty_hint=m.difficulty_hint,
    )


def _parse_raw_items(raw_content: str, fmt: str) -> List[DatasetItemIn]:
    settings = get_settings()
    if len(raw_content.encode("utf-8")) > settings.max_dataset_upload_bytes:
        raise ValueError(
            f"Dataset troppo grande (limite massimo {settings.max_dataset_upload_bytes // 1024} KB)."
        )

    parsed_dicts = []
    if fmt == "json":
        obj = json.loads(raw_content)
        if not isinstance(obj, list):
            raise ValueError("Il file JSON deve contenere un array di oggetti task.")
        parsed_dicts = obj
    else:
        for idx, line in enumerate(raw_content.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"JSONL non valido alla riga {idx}: {exc.msg}") from exc
            if not isinstance(obj, dict):
                raise ValueError(f"Riga {idx} del JSONL non è un oggetto JSON.")
            parsed_dicts.append(obj)

    if not parsed_dicts:
        raise ValueError("Il dataset non contiene alcun task valido.")
    if len(parsed_dicts) > 500:
        raise ValueError("Limite massimo superato: massimo 500 task per dataset nell'MVP.")

    items: List[DatasetItemIn] = []
    for idx, row in enumerate(parsed_dicts, start=1):
        prompt = row.get("prompt") or row.get("question") or row.get("task")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError(f"Task #{idx} privo del campo obbligatorio 'prompt'.")
        kws = row.get("expected_keywords") or []
        if not isinstance(kws, list):
            kws = []
        test_code_raw = row.get("test_code") or row.get("test")
        items.append(
            DatasetItemIn(
                id=str(row.get("id") or row.get("task_id") or f"task_{idx:03d}"),
                prompt=prompt.strip(),
                expected_answer=str(row["expected_answer"]).strip()
                if row.get("expected_answer") is not None
                else None,
                expected_keywords=[str(k) for k in kws if str(k).strip()],
                test_code=str(test_code_raw).strip() if isinstance(test_code_raw, str) and test_code_raw.strip() else None,
                entry_point=str(row["entry_point"]).strip()
                if isinstance(row.get("entry_point"), str) and row["entry_point"].strip()
                else None,
                starter_code=str(row["starter_code"])
                if isinstance(row.get("starter_code"), str) and row["starter_code"].strip()
                else None,
                difficulty_hint=str(row["difficulty_hint"]).strip().lower()
                if row.get("difficulty_hint")
                else None,
            )
        )
    return items


def import_dataset(db: Session, payload: DatasetImportRequest, is_demo: bool = False) -> DatasetDetailOut:
    if payload.items:
        items = payload.items
    elif payload.raw_content:
        items = _parse_raw_items(payload.raw_content, payload.format)
    else:
        raise ValueError("Fornire 'raw_content' (JSON/JSONL) oppure 'items'.")

    has_tests = any(bool(it.test_code and it.test_code.strip()) for it in items)
    has_gt = has_tests or any(bool(it.expected_answer or it.expected_keywords) for it in items)
    dataset_id = f"ds_{uuid.uuid4().hex[:10]}"
    ds = Dataset(
        id=dataset_id,
        name=payload.name.strip(),
        description=payload.description.strip(),
        source_format="demo" if is_demo else payload.format,
        has_ground_truth=has_gt,
        has_executable_tests=has_tests,
        item_count=len(items),
        is_demo=is_demo,
    )
    db.add(ds)

    item_models: List[DatasetItem] = []
    for idx, item in enumerate(items, start=1):
        row = DatasetItem(
            id=f"dsi_{uuid.uuid4().hex[:10]}",
            dataset_id=dataset_id,
            external_id=item.id or f"task_{idx:03d}",
            prompt=item.prompt,
            expected_answer=item.expected_answer,
            expected_keywords_json=json.dumps(item.expected_keywords, ensure_ascii=False),
            test_code=item.test_code,
            entry_point=item.entry_point,
            starter_code=item.starter_code,
            difficulty_hint=item.difficulty_hint,
        )
        db.add(row)
        item_models.append(row)

    db.commit()
    db.refresh(ds)

    return DatasetDetailOut(
        dataset=_dataset_to_out(ds),
        items=[_item_to_out(m) for m in item_models],
    )


def create_demo_dataset(db: Session) -> DatasetDetailOut:
    """Crea il Dataset Demo con 5 task Python (difficoltà bassa/media/alta) e test unitari eseguibili (Pass@1)."""
    items = [DatasetItemIn(**row) for row in DEMO_DATASET_ITEMS]
    req = DatasetImportRequest(
        name="Dataset Demo Coding (5 task con test Python Pass@1)",
        description=(
            "Dataset dimostrativo locale con 5 task di programmazione (difficoltà bassa, media e alta) "
            "dotati di assert pytest reali per confrontare strategie e calcolare Pass@1."
        ),
        format="json",
        items=items,
    )
    return import_dataset(db, req, is_demo=True)


def list_datasets(db: Session) -> List[DatasetOut]:
    rows = db.execute(select(Dataset).order_by(Dataset.created_at.desc())).scalars().all()
    return [_dataset_to_out(r) for r in rows]


def get_dataset_detail(db: Session, dataset_id: str) -> DatasetDetailOut | None:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        return None
    items = (
        db.execute(
            select(DatasetItem)
            .where(DatasetItem.dataset_id == dataset_id)
            .order_by(DatasetItem.external_id.asc())
        )
        .scalars()
        .all()
    )
    return DatasetDetailOut(
        dataset=_dataset_to_out(ds),
        items=[_item_to_out(m) for m in items],
    )


def delete_dataset(db: Session, dataset_id: str) -> bool:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        return False
    db.delete(ds)
    db.commit()
    return True
