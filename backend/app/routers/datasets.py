"""API CRUD e import JSON/JSONL validato per Dataset."""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import (
    DatasetDetailOut,
    DatasetDistributionSummary,
    DatasetImportRequest,
    DatasetOut,
)
from app.services.dataset_service import (
    create_demo_dataset,
    delete_dataset,
    get_dataset_detail,
    get_dataset_summary,
    import_dataset,
    list_datasets,
)

router = APIRouter(prefix="/api/datasets", tags=["datasets"])


@router.get("", response_model=List[DatasetOut])
def get_datasets(db: Session = Depends(get_db)) -> List[DatasetOut]:
    return list_datasets(db)


@router.post("", response_model=DatasetDetailOut, status_code=status.HTTP_201_CREATED)
def post_dataset(
    payload: DatasetImportRequest,
    db: Session = Depends(get_db),
) -> DatasetDetailOut:
    try:
        return import_dataset(db, payload, is_demo=False)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/demo", response_model=DatasetDetailOut, status_code=status.HTTP_201_CREATED)
def post_demo_dataset(db: Session = Depends(get_db)) -> DatasetDetailOut:
    return create_demo_dataset(db)


@router.get("/{dataset_id}", response_model=DatasetDetailOut)
def get_dataset(dataset_id: str, db: Session = Depends(get_db)) -> DatasetDetailOut:
    detail = get_dataset_detail(db, dataset_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Dataset non trovato.")
    return detail


@router.get("/{dataset_id}/summary", response_model=DatasetDistributionSummary)
def get_dataset_distribution_summary(
    dataset_id: str, db: Session = Depends(get_db)
) -> DatasetDistributionSummary:
    summary = get_dataset_summary(db, dataset_id)
    if summary is None:
        raise HTTPException(status_code=404, detail="Dataset non trovato.")
    return summary


@router.delete("/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_dataset(dataset_id: str, db: Session = Depends(get_db)) -> None:
    if not delete_dataset(db, dataset_id):
        raise HTTPException(status_code=404, detail="Dataset non trovato.")
