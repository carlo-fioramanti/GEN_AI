"""Entrypoint FastAPI per AgentDebate."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import SessionLocal, init_db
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


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    init_db()
    with SessionLocal() as db:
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
