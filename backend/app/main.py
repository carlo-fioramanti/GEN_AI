"""Entrypoint FastAPI per AgentDebate."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import AsyncGenerator, Dict

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal, init_db
from app.models import Experiment, Run
from app.routers import (
    conversations,
    datasets,
    experiments,
    health,
    metrics,
    runs,
    system,
)
from app.services.repo_service import sync_allowed_projects

TERMINAL_STATUSES = {"completed", "failed", "cancelled"}
SERVER_RESTART_ERROR = "Interrotto per riavvio server"


def recover_interrupted_jobs(db: Session) -> Dict[str, int]:
    """Marca come `failed` eventuali Run o Experiment rimasti in stato non terminale dopo un riavvio."""
    now = datetime.now(timezone.utc)
    recovered_runs = 0
    recovered_exps = 0

    stale_runs = (
        db.execute(select(Run).where(Run.status.notin_(TERMINAL_STATUSES))).scalars().all()
    )
    for run in stale_runs:
        run.status = "failed"
        run.error = SERVER_RESTART_ERROR
        if run.ended_at is None:
            run.ended_at = now
        recovered_runs += 1

    stale_exps = (
        db.execute(select(Experiment).where(Experiment.status.notin_(TERMINAL_STATUSES)))
        .scalars()
        .all()
    )
    for exp in stale_exps:
        exp.status = "failed"
        exp.error = SERVER_RESTART_ERROR
        if exp.ended_at is None:
            exp.ended_at = now
        recovered_exps += 1

    if recovered_runs or recovered_exps:
        db.commit()
    return {"runs": recovered_runs, "experiments": recovered_exps}


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    init_db()
    with SessionLocal() as db:
        recover_interrupted_jobs(db)
        sync_allowed_projects(db)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="AgentDebate API",
        version=settings.app_version,
        description=(
            "API locale single-user per la piattaforma multi-agente AgentDebate "
            "(Chat SSE, Coding Agent, Difficulty Estimator, Patch Analyzer, Router deterministico, "
            "Dibattito, Judge, Verifica isolata, Esperimenti, Dataset, Metriche e Replay)."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Last-Event-ID", "Accept"],
    )

    app.include_router(health.router)
    app.include_router(conversations.router)
    app.include_router(runs.router)
    app.include_router(metrics.router)
    app.include_router(datasets.router)
    app.include_router(experiments.router)
    app.include_router(system.router)

    return app


app = create_app()
