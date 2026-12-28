"""Test per Step 1: delta SSE in-memory, Round 1 parallelo, startup recovery, DebateDetail pulito e migrazione SQLite."""

from __future__ import annotations

import asyncio
import sqlite3
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal, create_db_engine, ensure_schema_compatibility
from app.main import SERVER_RESTART_ERROR, recover_interrupted_jobs
from app.models import Dataset, Experiment, Run, RunEvent
from app.services.event_bus import event_bus


def _wait_for_run(client: TestClient, run_id: str, timeout: float = 10.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = client.get(f"/api/runs/{run_id}")
        assert resp.status_code == 200
        data = resp.json()
        if data["status"] in {"completed", "failed", "cancelled"}:
            return data
        time.sleep(0.05)
    raise AssertionError(f"Run {run_id} non terminata entro {timeout}s")


@pytest.mark.asyncio
async def test_sse_deltas_stay_in_memory_only_and_never_hit_sqlite(client: TestClient) -> None:
    conv = client.post("/api/conversations", json={"title": "Delta RAM test"}).json()
    conv_id = conv["id"]

    queue = event_bus.subscribe(conv_id)
    try:
        # Emetti un delta effimero -> deve arrivare in RAM al subscriber ma NON finire su SQLite
        delta_evt = await event_bus.emit(
            conv_id,
            "run_dummy",
            "agent_message_delta",
            "coding_agent",
            {"message_id": "m1", "delta": "ciao "},
            message_id="m1",
            is_demo=True,
        )
        assert delta_evt.seq == 0
        received = queue.get_nowait()
        assert received.type == "agent_message_delta"
        assert received.payload["delta"] == "ciao "
    finally:
        event_bus.unsubscribe(conv_id, queue)

    # Verifica che una run completa NON salvi alcun agent_message_delta su DB
    send = client.post(
        f"/api/conversations/{conv_id}/messages",
        json={
            "content": "Scrivi una funzione Python BFS per il cammino più breve.",
            "debate_mode": "auto",
        },
    )
    run_id = send.json()["run_id"]
    run = _wait_for_run(client, run_id)
    assert run["status"] == "completed"

    with SessionLocal() as db:
        deltas_in_db = (
            db.execute(
                select(RunEvent).where(
                    RunEvent.run_id == run_id,
                    RunEvent.type == "agent_message_delta",
                )
            )
            .scalars()
            .all()
        )
        completed_in_db = (
            db.execute(
                select(RunEvent).where(
                    RunEvent.run_id == run_id,
                    RunEvent.type == "agent_message_completed",
                )
            )
            .scalars()
            .all()
        )
    assert len(deltas_in_db) == 0
    assert len(completed_in_db) >= 4  # coding_agent + reviewers + judge


def test_debate_detail_separates_4_blocks_and_never_duplicates_judge(client: TestClient) -> None:
    conv = client.post("/api/conversations", json={"title": "Debate 4 blocchi"}).json()
    send = client.post(
        f"/api/conversations/{conv['id']}/messages",
        json={
            "content": "Scrivi una funzione Python BFS per il cammino più breve.",
            "debate_mode": "auto",
        },
    )
    run_id = send.json()["run_id"]
    run = _wait_for_run(client, run_id)
    assert run["status"] == "completed"

    debate = client.get(f"/api/runs/{run_id}/debate").json()
    # Blocco 1: Proposta iniziale separata
    assert debate["initial_proposal"] is not None
    assert debate["initial_proposal"]["actor"] == "coding_agent"

    # Blocco 2: Round 1..N contengono SOLO reviewer_a e reviewer_b (niente coding_agent, niente judge!)
    assert len(debate["rounds"]) == 2
    for rnd in debate["rounds"]:
        round_actors = {m["actor"] for m in rnd["messages"]}
        assert "coding_agent" not in round_actors
        assert "judge" not in round_actors
        assert round_actors == {"reviewer_a", "reviewer_b"}

    # Blocco 4: Verdetto Judge + Risposta finale
    assert debate["judge_decision"] is not None
    assert debate["final_response"] is not None
    assert debate["last_event_seq"] > 0


def test_round_1_executes_reviewers_in_parallel(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifica che al Round 1 reviewer_a e reviewer_b vengano eseguiti in parallelo con asyncio.gather."""
    from app.providers.mock_provider import MockProvider

    original_run_reviewer = MockProvider.run_reviewer
    active_round1 = 0
    max_concurrent_round1 = 0

    async def tracked_run_reviewer(self, *args, **kwargs):
        nonlocal active_round1, max_concurrent_round1
        round_idx = kwargs.get("round_index", args[4] if len(args) > 4 else 1)
        if round_idx == 1:
            active_round1 += 1
            max_concurrent_round1 = max(max_concurrent_round1, active_round1)
            await asyncio.sleep(0.08)
            try:
                return await original_run_reviewer(self, *args, **kwargs)
            finally:
                active_round1 -= 1
        return await original_run_reviewer(self, *args, **kwargs)

    monkeypatch.setattr(MockProvider, "run_reviewer", tracked_run_reviewer)

    conv = client.post("/api/conversations", json={"title": "Parallel R1"}).json()
    send = client.post(
        f"/api/conversations/{conv['id']}/messages",
        json={"content": "Scrivi BFS su grafo non pesato", "debate_mode": "always"},
    )
    run = _wait_for_run(client, send.json()["run_id"])
    assert run["status"] == "completed"
    assert max_concurrent_round1 == 2


def test_startup_recovery_marks_stale_runs_and_experiments_failed(client: TestClient) -> None:
    with SessionLocal() as db:
        ds = Dataset(
            id="ds_rec",
            name="DS recovery",
            description="",
            source_format="jsonl",
            has_ground_truth=False,
            has_executable_tests=False,
            item_count=1,
            is_demo=False,
        )
        db.add(ds)
        exp = Experiment(
            id="exp_stale",
            name="Stale exp",
            dataset_id="ds_rec",
            strategy="adaptive",
            max_items=1,
            status="running",
            completed_items=0,
            total_items=1,
            provider="mock",
            model="mock-deterministic-v1",
        )
        run = Run(
            id="run_stale",
            conversation_id=None,
            user_message_id=None,
            experiment_id="exp_stale",
            dataset_id="ds_rec",
            task_prompt="stale task",
            debate_mode="auto",
            force_verification=False,
            configured_strategy="adaptive",
            status="debating",
            provider="mock",
            model="mock-deterministic-v1",
            measurement_source="mock",
        )
        db.add_all([exp, run])
        db.commit()

        counts = recover_interrupted_jobs(db)
        assert counts["runs"] == 1
        assert counts["experiments"] == 1

        refreshed_run = db.get(Run, "run_stale")
        refreshed_exp = db.get(Experiment, "exp_stale")
        assert refreshed_run is not None and refreshed_run.status == "failed"
        assert refreshed_run.error == SERVER_RESTART_ERROR
        assert refreshed_run.ended_at is not None
        assert refreshed_exp is not None and refreshed_exp.status == "failed"
        assert refreshed_exp.error == SERVER_RESTART_ERROR
        assert refreshed_exp.ended_at is not None


def test_sqlite_migration_self_heals_legacy_v1_foreign_keys(tmp_path: Path) -> None:
    """Verifica che database migrati con FK corrotte verso runs_legacy_v1 vengano riparati automaticamente."""
    db_path = tmp_path / "broken_legacy.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE conversations (
            id VARCHAR(64) PRIMARY KEY, project_id VARCHAR(64), title VARCHAR(200) NOT NULL,
            default_debate_mode VARCHAR(20) NOT NULL, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL
        );
        CREATE TABLE runs_legacy_v1 (id VARCHAR(64) PRIMARY KEY);
        CREATE TABLE runs (
            id VARCHAR(64) PRIMARY KEY, conversation_id VARCHAR(64), user_message_id VARCHAR(64),
            project_id VARCHAR(64), experiment_id VARCHAR(64), dataset_id VARCHAR(64), dataset_item_id VARCHAR(64),
            task_prompt TEXT NOT NULL, debate_mode VARCHAR(24) NOT NULL, force_verification BOOLEAN NOT NULL,
            configured_strategy VARCHAR(32) NOT NULL DEFAULT 'adaptive', requested_strategy VARCHAR(32),
            selected_strategy VARCHAR(32), fallback_reason VARCHAR(80), status VARCHAR(24) NOT NULL,
            provider VARCHAR(40) NOT NULL, model VARCHAR(120) NOT NULL, measurement_source VARCHAR(32) NOT NULL,
            input_tokens INTEGER, output_tokens INTEGER, cost_usd FLOAT, latency_ms INTEGER,
            total_rounds INTEGER NOT NULL DEFAULT 0, ground_truth TEXT, predicted_correctness BOOLEAN,
            evaluation_method VARCHAR(32) NOT NULL DEFAULT 'none', evaluation_details_json TEXT,
            error TEXT, started_at DATETIME NOT NULL, ended_at DATETIME
        );
        CREATE TABLE agent_decisions (
            id VARCHAR(64) PRIMARY KEY, run_id VARCHAR(64) NOT NULL, issue_difficulty VARCHAR(24),
            difficulty_reason TEXT, difficulty_score FLOAT, patch_features_json TEXT,
            route_strategy VARCHAR(32), requested_strategy VARCHAR(32), fallback_reason VARCHAR(80),
            route_reason TEXT, route_signals_json TEXT, judge_verdict VARCHAR(32), judge_summary TEXT,
            judge_issues_json TEXT, judge_suggested_action TEXT, verification_status VARCHAR(32),
            metadata_json TEXT NOT NULL, created_at DATETIME NOT NULL,
            FOREIGN KEY(run_id) REFERENCES "runs_legacy_v1" (id) ON DELETE CASCADE
        );
        CREATE TABLE patch_artifacts (
            id VARCHAR(64) PRIMARY KEY, run_id VARCHAR(64) NOT NULL, diff TEXT NOT NULL,
            files_json TEXT NOT NULL, source VARCHAR(32) NOT NULL, status VARCHAR(32) NOT NULL,
            lines_added INTEGER NOT NULL, lines_removed INTEGER NOT NULL, created_at DATETIME NOT NULL,
            FOREIGN KEY(run_id) REFERENCES "runs_legacy_v1" (id) ON DELETE CASCADE
        );
        """
    )
    conn.commit()
    conn.close()

    eng = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        ensure_schema_compatibility(eng)
    finally:
        eng.dispose()

    conn2 = sqlite3.connect(db_path)
    tables = dict(conn2.execute("SELECT name, sql FROM sqlite_master WHERE type='table'").fetchall())
    conn2.close()

    assert "runs_legacy_v1" not in tables
    assert "runs_legacy_v1" not in tables["agent_decisions"]
    assert "runs_legacy_v1" not in tables["patch_artifacts"]
    assert "REFERENCES runs (id)" in tables["agent_decisions"]
    assert "REFERENCES runs (id)" in tables["patch_artifacts"]
