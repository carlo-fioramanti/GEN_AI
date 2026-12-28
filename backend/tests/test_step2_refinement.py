"""Test Step 2: ciclo di raffinamento Patch v2 dopo il Judge (Chat/DebateDetail on-demand ed Esperimenti)."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings


def _wait_for_run(client: TestClient, run_id: str, timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = client.get(f"/api/runs/{run_id}")
        assert resp.status_code == 200
        data = resp.json()
        if data["status"] in {"completed", "failed", "cancelled"}:
            return data
        time.sleep(0.05)
    raise AssertionError(f"Run {run_id} non terminata entro {timeout}s")


def test_explicit_refinement_v2_generates_second_isolated_diff_and_passes_sandbox(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENABLE_SANDBOX_VERIFICATION", "true")
    get_settings.cache_clear()

    projs = client.get("/api/projects").json()
    auth_proj = next(p for p in projs if p["name"] == "demo-auth-service")
    conv = client.post(
        "/api/conversations",
        json={"title": "Fix auth v2", "project_id": auth_proj["id"]},
    ).json()

    send = client.post(
        f"/api/conversations/{conv['id']}/messages",
        json={
            "content": "Correggi il bug nella validazione del token scaduto e proponi una patch",
            "debate_mode": "auto",
        },
    )
    run_id = send.json()["run_id"]
    run = _wait_for_run(client, run_id)
    assert run["status"] == "completed"

    debate_v1 = client.get(f"/api/runs/{run_id}/debate").json()
    assert debate_v1["judge_decision"]["verdict"] == "changes_requested"
    assert len(debate_v1["patches"]) == 1
    assert debate_v1["patches"][0]["revision"] == 1
    assert "hmac.compare_digest" not in debate_v1["patches"][0]["diff"]

    # Richiesta esplicita di raffinamento v2
    ref_resp = client.post(f"/api/runs/{run_id}/refine")
    assert ref_resp.status_code == 202
    assert ref_resp.json()["revision"] == 2

    # Attendi completamento revisione v2
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        r = client.get(f"/api/runs/{run_id}").json()
        if r["status"] == "completed" and r["refinement_count"] >= 1:
            break
        time.sleep(0.05)
    else:
        raise AssertionError("Refinement v2 non completato entro timeout")

    patches = client.get(f"/api/runs/{run_id}/patches").json()
    assert len(patches) == 2
    assert [p["revision"] for p in patches] == [1, 2]
    assert "hmac.compare_digest" in patches[1]["diff"]
    assert "timedelta(hours=1)" in patches[1]["diff"]

    # Export raw per singola revisione
    raw_v2 = client.get(f"/api/runs/{run_id}/patch?format=raw&revision=2")
    assert raw_v2.status_code == 200
    assert "hmac.compare_digest" in raw_v2.text

    debate_v2 = client.get(f"/api/runs/{run_id}/debate").json()
    assert debate_v2["refinement_proposal"] is not None
    assert debate_v2["verification"]["status"] == "passed"


def test_refine_rejected_when_judge_approved(client: TestClient) -> None:
    conv = client.post("/api/conversations", json={"title": "BFS ok"}).json()
    send = client.post(
        f"/api/conversations/{conv['id']}/messages",
        json={"content": "Scrivi funzione BFS su grafo non pesato", "debate_mode": "auto"},
    )
    run_id = send.json()["run_id"]
    _wait_for_run(client, run_id)

    ref_resp = client.post(f"/api/runs/{run_id}/refine")
    assert ref_resp.status_code == 400


def test_experiment_with_max_refinement_cycles_flag(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifica che max_refinement_cycles=1 negli esperimenti venga propagato e attivi v2 su changes_requested."""
    from app.providers.base import JudgeResult
    from app.providers.mock_provider import MockProvider

    original_run_judge = MockProvider.run_judge

    async def force_changes_judge(self, *args, **kwargs):
        res = await original_run_judge(self, *args, **kwargs)
        return JudgeResult(
            verdict="changes_requested",
            summary="Aggiungere controllo edge case",
            issues=["Verificare input vuoto"],
            suggested_action="Raffinare soluzione",
            public_message="Richieste modifiche",
            usage=res.usage,
            is_demo=True,
        )

    monkeypatch.setattr(MockProvider, "run_judge", force_changes_judge)

    ds = client.post("/api/datasets/demo").json()["dataset"]
    exp_resp = client.post(
        "/api/experiments",
        json={
            "name": "Exp con raffinamento v2",
            "dataset_id": ds["id"],
            "strategy": "always",
            "max_items": 1,
            "max_refinement_cycles": 1,
        },
    )
    assert exp_resp.status_code == 202
    exp_id = exp_resp.json()["id"]
    assert exp_resp.json()["max_refinement_cycles"] == 1

    deadline = time.monotonic() + 15.0
    detail = None
    while time.monotonic() < deadline:
        detail = client.get(f"/api/experiments/{exp_id}").json()
        if detail["experiment"]["status"] in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.05)

    assert detail is not None
    assert detail["experiment"]["status"] == "completed"
    assert len(detail["runs"]) == 1
    assert detail["runs"][0]["max_refinement_cycles"] == 1
    assert detail["runs"][0]["refinement_count"] == 1
    assert detail["runs"][0]["predicted_correctness"] is True
    assert detail["runs"][0]["evaluation_method"] == "unit_tests"
