"""Gestione dataset importati (JSON/JSONL validati) e dataset demo esplicito."""

from __future__ import annotations

import json
import uuid
from typing import List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Dataset, DatasetItem
from app.schemas import DatasetDetailOut, DatasetImportRequest, DatasetItemIn, DatasetItemOut, DatasetOut


DEMO_DATASET_ITEMS = [
    {
        "id": "demo_bfs_01",
        "prompt": "Scrivi una funzione Python che trova il cammino più breve tra due nodi in un grafo non pesato usando BFS.",
        "expected_answer": "shortest_path_bfs con deque e visited",
        "expected_keywords": ["deque", "visited", "bfs"],
        "difficulty_hint": "medium",
    },
    {
        "id": "demo_auth_02",
        "prompt": "Correggi il bug nella validazione del token scaduto e revocato nel login.",
        "expected_answer": "controllo scadenza expires_at e revoca token",
        "expected_keywords": ["token", "scadut", "login"],
        "difficulty_hint": "high",
    },
    {
        "id": "demo_doc_03",
        "prompt": "Aggiungi una docstring chiara alla funzione foo di saluto.",
        "expected_answer": "docstring chiara su funzione foo",
        "expected_keywords": ["foo", "def"],
        "difficulty_hint": "low",
    },
    {
        "id": "demo_login_04",
        "prompt": "Correggi la gestione errori di login e aggiungi controlli per credenziali non valide.",
        "expected_answer": "gestione errori autenticazione e TTL",
        "expected_keywords": ["login", "token"],
        "difficulty_hint": "medium",
    },
    {
        "id": "demo_input_05",
        "prompt": "Scrivi una funzione Python con validazione esplicita di input nulli e gestione ValueError.",
        "expected_answer": "validazione input e ValueError",
        "expected_keywords": ["def", "ValueError"],
        "difficulty_hint": "medium",
    },
]


def _dataset_to_out(ds: Dataset) -> DatasetOut:
    return DatasetOut(
        id=ds.id,
        name=ds.name,
        description=ds.description,
        source_format=ds.source_format,
        has_ground_truth=bool(ds.has_ground_truth),
        item_count=ds.item_count,
        is_demo=bool(ds.is_demo),
        created_at=ds.created_at,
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
        items.append(
            DatasetItemIn(
                id=str(row.get("id") or f"task_{idx:03d}"),
                prompt=prompt.strip(),
                expected_answer=str(row["expected_answer"]).strip()
                if row.get("expected_answer") is not None
                else None,
                expected_keywords=[str(k) for k in kws if str(k).strip()],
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

    has_gt = any(bool(it.expected_answer or it.expected_keywords) for it in items)
    dataset_id = f"ds_{uuid.uuid4().hex[:10]}"
    ds = Dataset(
        id=dataset_id,
        name=payload.name.strip(),
        description=payload.description.strip(),
        source_format="demo" if is_demo else payload.format,
        has_ground_truth=has_gt,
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
            difficulty_hint=item.difficulty_hint,
        )
        db.add(row)
        item_models.append(row)

    db.commit()
    db.refresh(ds)

    return DatasetDetailOut(
        dataset=_dataset_to_out(ds),
        items=[
            DatasetItemOut(
                id=m.id,
                external_id=m.external_id,
                prompt=m.prompt,
                expected_answer=m.expected_answer,
                expected_keywords=json.loads(m.expected_keywords_json or "[]"),
                difficulty_hint=m.difficulty_hint,
            )
            for m in item_models
        ],
    )


def create_demo_dataset(db: Session) -> DatasetDetailOut:
    """Crea un dataset demo chiaramente etichettato (con ground truth) per testare esperimenti e metriche."""
    items = [DatasetItemIn(**row) for row in DEMO_DATASET_ITEMS]
    req = DatasetImportRequest(
        name="Dataset Demo Coding (5 task con ground truth)",
        description=(
            "Dataset dimostrativo locale con 5 prompt di programmazione e parole chiave attese "
            "per verificare la sezione Esperimenti e il calcolo reale dell'accuratezza."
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
        items=[
            DatasetItemOut(
                id=m.id,
                external_id=m.external_id,
                prompt=m.prompt,
                expected_answer=m.expected_answer,
                expected_keywords=json.loads(m.expected_keywords_json or "[]"),
                difficulty_hint=m.difficulty_hint,
            )
            for m in items
        ],
    )


def delete_dataset(db: Session, dataset_id: str) -> bool:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        return False
    db.delete(ds)
    db.commit()
    return True
