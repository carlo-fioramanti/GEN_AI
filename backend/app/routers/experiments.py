"""API per esecuzione e monitoraggio batch di Esperimenti e Confronti multi-strategia."""

from __future__ import annotations

from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import (
    ExperimentCompareRequest,
    ExperimentComparisonOut,
    ExperimentCreateRequest,
    ExperimentDetailOut,
    ExperimentOut,
)
from app.services.experiment_service import (
    experiment_runner,
    get_experiment_detail,
    list_comparisons,
    list_experiments,
)

router = APIRouter(prefix="/api/experiments", tags=["experiments"])


@router.get("", response_model=List[ExperimentOut])
def get_experiments(db: Session = Depends(get_db)) -> List[ExperimentOut]:
    return list_experiments(db)


@router.get("/comparisons", response_model=List[ExperimentComparisonOut])
def get_experiment_comparisons(db: Session = Depends(get_db)) -> List[ExperimentComparisonOut]:
    return list_comparisons(db)


@router.post("/compare", response_model=ExperimentComparisonOut, status_code=status.HTTP_202_ACCEPTED)
async def create_comparison(
    payload: ExperimentCompareRequest,
    db: Session = Depends(get_db),
) -> ExperimentComparisonOut:
    try:
        return experiment_runner.start_comparison(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("", response_model=ExperimentOut, status_code=status.HTTP_202_ACCEPTED)
async def create_experiment(
    payload: ExperimentCreateRequest,
    db: Session = Depends(get_db),
) -> ExperimentOut:
    try:
        return experiment_runner.start_experiment(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{experiment_id}", response_model=ExperimentDetailOut)
def get_experiment(experiment_id: str, db: Session = Depends(get_db)) -> ExperimentDetailOut:
    detail = get_experiment_detail(db, experiment_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Esperimento non trovato.")
    return detail


@router.post("/{experiment_id}/cancel")
def cancel_experiment(experiment_id: str, db: Session = Depends(get_db)) -> Dict[str, object]:
    detail = get_experiment_detail(db, experiment_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Esperimento non trovato.")
    cancelled = experiment_runner.cancel_experiment(experiment_id)
    return {"experiment_id": experiment_id, "cancelled": cancelled}
