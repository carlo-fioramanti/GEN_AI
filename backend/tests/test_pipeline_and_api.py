"""Test end-to-end dell'API FastAPI, pipeline multi-agente, SSE, dibattito, replay e patch."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings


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


def test_health_openapi_and_projects(client: TestClient) -> None:
    h = client.get("/api/health")
    assert h.status_code == 200
    body = h.json()
    assert body["status"] == "ok"
    assert body["provider"] == "mock"
    assert body["is_demo_mode"] is True

    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    assert "/api/conversations/{conversation_id}/messages" in openapi.json()["paths"]

    projs = client.get("/api/projects")
    assert projs.status_code == 200
    names = [p["name"] for p in projs.json()]
    assert "demo-auth-service" in names


def test_scenario_1_direct_never_no_reviewers_no_judge(client: TestClient) -> None:
    conv = client.post("/api/conversations", json={"title": "Test diretto"}).json()
    send = client.post(
        f"/api/conversations/{conv['id']}/messages",
        json={"content": "Aggiungi un commento alla funzione foo", "debate_mode": "never"},
    )
    assert send.status_code == 202
    run_id = send.json()["run_id"]
    run = _wait_for_run(client, run_id)

    assert run["status"] == "completed"
    assert run["selected_strategy"] == "direct"
    assert run["total_rounds"] == 0

    timeline = client.get(f"/api/conversations/{conv['id']}/timeline").json()
    actors = {e["actor"] for e in timeline["events"]}
    types = {e["type"] for e in timeline["events"]}
    assert "reviewer_a" not in actors
    assert "reviewer_b" not in actors
    assert "judge" not in actors
    assert "judge_decision" not in types
    assert "route_selected" in types
    assert "final_response" in types


def test_scenario_2_bfs_no_repo_debate_and_replay(client: TestClient) -> None:
    conv = client.post("/api/conversations", json={"title": "BFS senza repo"}).json()
    send = client.post(
        f"/api/conversations/{conv['id']}/messages",
        json={
            "content": "Scrivi una funzione Python che trova il cammino più breve tra due nodi usando BFS.",
            "debate_mode": "auto",
        },
    )
    assert send.status_code == 202
    run_id = send.json()["run_id"]
    run = _wait_for_run(client, run_id)

    assert run["status"] == "completed"
    assert run["selected_strategy"] == "debate_judge"
    assert run["total_rounds"] == 2

    timeline = client.get(f"/api/conversations/{conv['id']}/timeline").json()
    events = timeline["events"]
    # Sequenze strettamente crescenti e univoche
    seqs = [e["seq"] for e in events]
    assert seqs == sorted(set(seqs))

    patch_evt = next(e for e in events if e["type"] == "patch_analyzed")
    assert patch_evt["payload"]["status"] == "not_applicable"
    assert not any(e["type"] == "patch_proposed" for e in events)

    # Verifica pagina Dettaglio Dibattito (single source of truth)
    debate = client.get(f"/api/runs/{run_id}/debate").json()
    assert debate["route_strategy"] == "debate_judge"
    assert len(debate["rounds"]) == 2
    assert debate["judge_decision"]["verdict"] == "approved"
    assert "BFS" in debate["final_response"]
    assert debate["patch"] is None

    # Verifica Replay offline
    replay = client.get(f"/api/runs/{run_id}/replay").json()
    assert replay["total_events"] == len(events)
    assert replay["events"][0]["type"] == "user_message"
    assert replay["events"][-1]["type"] == "run_finished"


def test_scenario_3_repo_high_risk_real_diff_and_verification_unavailable(client: TestClient) -> None:
    projs = client.get("/api/projects").json()
    auth_proj = next(p for p in projs if p["name"] == "demo-auth-service")

    conv = client.post(
        "/api/conversations",
        json={"title": "Fix token scaduto", "project_id": auth_proj["id"]},
    ).json()

    send = client.post(
        f"/api/conversations/{conv['id']}/messages",
        json={
            "content": "Correggi il bug nella validazione del token scaduto e proponi una patch",
            "debate_mode": "auto",
        },
    )
    assert send.status_code == 202
    run_id = send.json()["run_id"]
    run = _wait_for_run(client, run_id)

    assert run["status"] == "completed"
    # Con ENABLE_SANDBOX_VERIFICATION=false: richiesta debate_judge_verify ma eseguita debate_judge (fallback onesto)
    assert run["requested_strategy"] == "debate_judge_verify"
    assert run["selected_strategy"] == "debate_judge"
    assert run["fallback_reason"] == "verification_unavailable"

    # Diff reale prodotto in workspace isolato
    patch_json = client.get(f"/api/runs/{run_id}/patch").json()
    assert patch_json["status"] == "proposed"
    assert patch_json["lines_added"] > 0
    assert "auth.py" in [f["path"] for f in patch_json["files"]]

    patch_raw = client.get(f"/api/runs/{run_id}/patch?format=raw")
    assert patch_raw.status_code == 200
    assert "text/x-diff" in patch_raw.headers["content-type"]
    assert "+++ b/auth.py" in patch_raw.text

    # Verifica non disponibile (ENABLE_SANDBOX_VERIFICATION=false) -> segnalato onestamente
    debate = client.get(f"/api/runs/{run_id}/debate").json()
    assert debate["verification"]["status"] == "unavailable"
    assert debate["judge_decision"]["verdict"] == "changes_requested"


def test_sandbox_verification_runs_real_pytest_when_enabled(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENABLE_SANDBOX_VERIFICATION", "true")
    get_settings.cache_clear()

    projs = client.get("/api/projects").json()
    auth_proj = next(p for p in projs if p["name"] == "demo-auth-service")
    conv = client.post(
        "/api/conversations",
        json={"title": "Verify sandbox", "project_id": auth_proj["id"]},
    ).json()

    send = client.post(
        f"/api/conversations/{conv['id']}/messages",
        json={
            "content": "Correggi la validazione del token scaduto con test",
            "debate_mode": "auto",
        },
    )
    run_id = send.json()["run_id"]
    run = _wait_for_run(client, run_id, timeout=20.0)
    assert run["status"] == "completed"

    debate = client.get(f"/api/runs/{run_id}/debate").json()
    assert debate["verification"]["status"] == "passed"
    assert debate["verification"]["command"] == "python -m pytest -q"


def test_simulated_error_marks_run_failed_honestly(client: TestClient) -> None:
    conv = client.post("/api/conversations", json={"title": "Errore test"}).json()
    send = client.post(
        f"/api/conversations/{conv['id']}/messages",
        json={"content": "[simulate_error] verifica gestione errori", "debate_mode": "auto"},
    )
    run_id = send.json()["run_id"]
    run = _wait_for_run(client, run_id)

    assert run["status"] == "failed"
    assert run["error"] is not None
    timeline = client.get(f"/api/conversations/{conv['id']}/timeline").json()
    types = [e["type"] for e in timeline["events"]]
    assert "run_failed" in types
    assert "run_finished" not in types


def test_timeline_after_seq_resume_without_duplicates(client: TestClient) -> None:
    conv = client.post("/api/conversations", json={"title": "Resume test"}).json()
    send = client.post(
        f"/api/conversations/{conv['id']}/messages",
        json={"content": "Aggiungi un commento semplice", "debate_mode": "never"},
    )
    _wait_for_run(client, send.json()["run_id"])

    full = client.get(f"/api/conversations/{conv['id']}/timeline").json()
    mid_seq = full["events"][2]["seq"]
    partial = client.get(f"/api/conversations/{conv['id']}/timeline?after_seq={mid_seq}").json()
    assert all(e["seq"] > mid_seq for e in partial["events"])
    assert len(partial["events"]) == len(full["events"]) - 3
