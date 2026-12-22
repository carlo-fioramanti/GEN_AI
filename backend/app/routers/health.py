"""Health check & progetti allowlistati."""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.providers import get_llm_provider
from app.schemas import HealthResponse, ProjectOut
from app.services.repo_service import list_projects_out

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    settings = get_settings()
    provider = get_llm_provider(settings)
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        version=settings.app_version,
        provider=provider.name,
        model=provider.model_for_role("coding_agent"),
        is_demo_mode=provider.is_demo,
        sandbox_verification_enabled=settings.enable_sandbox_verification,
        max_debate_rounds=settings.max_debate_rounds,
    )


@router.get("/projects", response_model=List[ProjectOut])
def get_projects(db: Session = Depends(get_db)) -> List[ProjectOut]:
    return list_projects_out(db)
