"""API per dashboard metriche calcolate esclusivamente su dati persistiti (con separazione Esperimenti/Chat)."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import (
    MetricsByStrategyResponse,
    MetricsSourceFilter,
    MetricsSummaryResponse,
)
from app.services.metrics_service import get_metrics_by_strategy, get_metrics_summary

router = APIRouter(prefix="/api/metrics", tags=["metrics"])


@router.get("/summary", response_model=MetricsSummaryResponse)
def metrics_summary(
    source: MetricsSourceFilter = Query(default="all"),
    dataset_id: Optional[str] = Query(default=None),
    strategy: Optional[str] = Query(default=None),
    days: Optional[int] = Query(default=None, ge=1, le=365),
    db: Session = Depends(get_db),
) -> MetricsSummaryResponse:
    return get_metrics_summary(
        db,
        source=source,
        dataset_id=dataset_id,
        strategy=strategy,
        days=days,
    )


@router.get("/by-strategy", response_model=MetricsByStrategyResponse)
def metrics_by_strategy(
    source: MetricsSourceFilter = Query(default="all"),
    dataset_id: Optional[str] = Query(default=None),
    strategy: Optional[str] = Query(default=None),
    days: Optional[int] = Query(default=None, ge=1, le=365),
    db: Session = Depends(get_db),
) -> MetricsByStrategyResponse:
    return get_metrics_by_strategy(
        db,
        source=source,
        dataset_id=dataset_id,
        strategy=strategy,
        days=days,
    )
