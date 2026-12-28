"""API per esecuzione e monitoraggio batch di Esperimenti e Confronti multi-strategia."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import (
    ExperimentCompareRequest,
    ExperimentComparisonOut,
    ExperimentCreateRequest,
    ExperimentDetailOut,
    ExperimentOut,
    ProviderModeFilter,
)
from app.services.evaluation_analysis import analyze_comparison_group
from app.services.experiment_service import (
    experiment_runner,
    get_experiment_detail,
    list_comparisons,
    list_experiments,
)

router = APIRouter(prefix="/api/experiments", tags=["experiments"])


@router.get("", response_model=List[ExperimentOut])
def get_experiments(
    provider_mode: ProviderModeFilter = Query(default="all"),
    db: Session = Depends(get_db),
) -> List[ExperimentOut]:
    return list_experiments(db, provider_mode=provider_mode)


@router.get("/comparisons", response_model=List[ExperimentComparisonOut])
def get_experiment_comparisons(
    provider_mode: ProviderModeFilter = Query(default="all"),
    db: Session = Depends(get_db),
) -> List[ExperimentComparisonOut]:
    return list_comparisons(db, provider_mode=provider_mode)


@router.get("/comparisons/{comparison_group_id}/analysis")
def get_comparison_analysis(
    comparison_group_id: str,
    non_inferiority_margin_pp: Optional[float] = Query(default=None, ge=0.0, le=50.0),
    bootstrap_seed: int = Query(default=42, ge=0, le=2_147_483_647),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    report = analyze_comparison_group(
        db,
        comparison_group_id,
        non_inferiority_margin_pp=non_inferiority_margin_pp,
        bootstrap_seed=bootstrap_seed,
    )
    if report is None:
        raise HTTPException(status_code=404, detail="Gruppo di confronto non trovato.")
    return report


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
