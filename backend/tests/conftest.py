"""Fixture condivise per i test backend con SQLite isolato per ogni test."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.database import Base, configure_database, init_db
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_agentdebate.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("MOCK_STREAM_DELAY_SECONDS", "0")
    monkeypatch.setenv("ENABLE_SANDBOX_VERIFICATION", "false")

    get_settings.cache_clear()
    engine = configure_database(f"sqlite:///{db_file.as_posix()}")
    Base.metadata.drop_all(bind=engine)
    init_db()

    app = create_app()
    with TestClient(app) as test_client:
        yield test_client

    engine.dispose()
    get_settings.cache_clear()
