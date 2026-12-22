"""Test per Dataset, Esperimenti batch, Metriche oneste (senza KPI inventati), Agenti, Router e Impostazioni."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient


def _wait_for_experiment(client: TestClient, exp_id: str, timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = client.get(f"/api/experiments/{exp_id}")
        assert resp.status_code == 200
        exp = resp.json()["experiment"]
        if exp["status"] in {"completed", "failed", "cancelled"}:
            return resp.json()
        time.sleep(0.05)
    raise AssertionError(f"Experiment {exp_id} non terminato entro {timeout}s")


def test_metrics_never_invent_accuracy_or_cost_without_ground_truth(client: TestClient) -> None:
    # 1. Database vuoto: nessun numero finto
    empty = client.get("/api/metrics/summary").json()
    assert empty["total_runs"] == 0
    assert empty["accuracy"] is None
    assert empty["accuracy_sample_size"] == 0
    assert empty["total_cost_usd"] is None

    # 2. Chat normale con MockProvider: accuracy resta None e costo reale resta None (mock != USD reale)
    conv = client.post("/api/conversations", json={"title": "Chat normale"}).json()
    send = client.post(
        f"/api/conversations/{conv['id']}/messages",
        json={"content": "Scrivi BFS in Python", "debate_mode": "never"},
    )
    run_id = send.json()["run_id"]
    for _ in range(100):
        if client.get(f"/api/runs/{run_id}").json()["status"] == "completed":
            break
        time.sleep(0.03)

    summary = client.get("/api/metrics/summary").json()
    assert summary["total_runs"] == 1
    assert summary["accuracy"] is None
    assert summary["accuracy_sample_size"] == 0
    assert summary["total_cost_usd"] is None
    assert summary["cost_measurement_source"] == "mock"

    by_strat = client.get("/api/metrics/by-strategy").json()
    assert by_strat["has_ground_truth"] is False


def test_dataset_import_validation_and_experiment_real_accuracy(client: TestClient) -> None:
    # JSONL non valido -> 400
    bad = client.post(
        "/api/datasets",
        json={"name": "Bad", "format": "jsonl", "raw_content": "{not valid json"},
    )
    assert bad.status_code == 400

    # Import JSONL valido
    good = client.post(
        "/api/datasets",
        json={
            "name": "Mini Benchmark",
            "format": "jsonl",
            "raw_content": (
                '{"id":"t1","prompt":"Scrivi funzione BFS in Python","expected_answer":"BFS","expected_keywords":["bfs","deque"]}\n'
                '{"id":"t2","prompt":"Aggiungi commento a funzione foo","expected_answer":"foo","expected_keywords":["foo"]}\n'
            ),
        },
    )
    assert good.status_code == 201
    ds_id = good.json()["dataset"]["id"]
    assert good.json()["dataset"]["has_ground_truth"] is True
    assert good.json()["dataset"]["item_count"] == 2

    # Lancia esperimento controllato sul dataset
    exp_resp = client.post(
        "/api/experiments",
        json={"name": "Confronto adattivo", "dataset_id": ds_id, "strategy": "adaptive", "max_items": 2},
    )
    assert exp_resp.status_code == 202
    exp_id = exp_resp.json()["id"]

    detail = _wait_for_experiment(client, exp_id)
    assert detail["experiment"]["status"] == "completed"
    assert detail["experiment"]["completed_items"] == 2
    assert detail["experiment"]["evaluated_items"] == 2
    assert detail["experiment"]["accuracy"] is not None

    # Ora le metriche filtrate su questo dataset hanno accuracy reale calcolata su sample_size=2
    summary = client.get(f"/api/metrics/summary?dataset_id={ds_id}").json()
    assert summary["accuracy_sample_size"] == 2
    assert summary["accuracy"] is not None
    assert summary["datasets_count"] == 1


def test_agents_router_config_and_settings_endpoints(client: TestClient) -> None:
    agents = client.get("/api/agents")
    assert agents.status_code == 200
    display_names = {a["display_name"] for a in agents.json()}
    assert {"Agente Code", "Agente Research", "Agente Critic", "Agente Judge"}.issubset(display_names)

    # Aggiorna soglie router e verifica persistenza
    upd = client.put(
        "/api/router/config",
        json={
            "large_diff_lines_threshold": 60,
            "many_files_threshold": 4,
            "sensitive_path_patterns": ["auth", "billing"],
            "escalate_unknown_difficulty": True,
            "escalate_missing_tests_on_medium": False,
            "enable_second_debate_round": True,
        },
    )
    assert upd.status_code == 200
    cfg = client.get("/api/router/config").json()
    assert cfg["policy"]["large_diff_lines_threshold"] == 60
    assert cfg["policy"]["sensitive_path_patterns"] == ["auth", "billing"]

    # Aggiorna impostazioni utente
    s_upd = client.put("/api/settings", json={"default_debate_mode": "always", "max_debate_rounds": 1})
    assert s_upd.status_code == 200
    assert s_upd.json()["default_debate_mode"] == "always"
    assert s_upd.json()["max_debate_rounds"] == 1
