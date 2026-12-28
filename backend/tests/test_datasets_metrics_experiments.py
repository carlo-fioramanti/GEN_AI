"""Test per disaccoppiamento Chat/Esperimenti, Pass@1 reale su test unitari, bucketing Metriche e confronti multi-strategia."""

from __future__ import annotations

import os
import time

import pytest
from fastapi.testclient import TestClient

from app.services.verification_service import build_sanitized_env


def _wait_for_experiment(client: TestClient, exp_id: str, timeout: float = 20.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = client.get(f"/api/experiments/{exp_id}")
        assert resp.status_code == 200
        exp = resp.json()["experiment"]
        if exp["status"] in {"completed", "failed", "cancelled"}:
            return resp.json()
        time.sleep(0.05)
    raise AssertionError(f"Experiment {exp_id} non terminato entro {timeout}s")


def test_sanitized_env_strips_api_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", "sk-secret-value")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-secret")
    env = build_sanitized_env()
    assert "LLM_API_KEY" not in env
    assert "OPENAI_API_KEY" not in env


def test_metrics_never_invent_accuracy_or_cost_and_separate_chat_from_experiments(
    client: TestClient,
) -> None:
    empty = client.get("/api/metrics/summary").json()
    assert empty["total_runs"] == 0
    assert empty["accuracy"] is None
    assert empty["accuracy_sample_size"] == 0
    assert empty["total_cost_usd"] is None

    # Chat interattiva normale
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

    # Filtro source=chat vede la chat; source=experiments vede 0 run!
    chat_sum = client.get("/api/metrics/summary?source=chat").json()
    assert chat_sum["total_runs"] == 1
    assert chat_sum["chat_runs"] == 1
    assert chat_sum["experiment_runs"] == 0
    assert chat_sum["accuracy"] is None
    assert chat_sum["total_cost_usd"] is None
    assert chat_sum["cost_measurement_source"] == "mock"

    exp_sum = client.get("/api/metrics/summary?source=experiments").json()
    assert exp_sum["total_runs"] == 0


def test_experiments_do_not_pollute_chat_and_keep_adaptive_bucket_intact(client: TestClient) -> None:
    # Carica il Dataset Demo con 5 task dotati di test unitari Python (difficoltà low/medium/high)
    ds_resp = client.post("/api/datasets/demo")
    assert ds_resp.status_code == 201
    ds = ds_resp.json()["dataset"]
    assert ds["has_executable_tests"] is True
    assert ds["item_count"] == 5

    # Lancia un esperimento con politica Adaptiva su tutti e 5 i task
    exp_resp = client.post(
        "/api/experiments",
        json={"name": "Test Adaptiva Pass@1", "dataset_id": ds["id"], "strategy": "adaptive", "max_items": 5},
    )
    assert exp_resp.status_code == 202
    exp_id = exp_resp.json()["id"]

    detail = _wait_for_experiment(client, exp_id)
    exp = detail["experiment"]
    assert exp["status"] == "completed"
    assert exp["completed_items"] == 5
    assert exp["evaluated_items"] == 5
    # Deve aver eseguito i test unitari reali (Pass@1), non keyword heuristic!
    assert exp["evaluation_method"] == "unit_tests"
    assert exp["accuracy"] == 100.0

    # Verifica disaccoppiamento: ZERO conversazioni create nella Chat!
    convs = client.get("/api/conversations").json()
    assert len(convs) == 0
    assert all(r["conversation_id"] is None for r in detail["runs"])

    # Verifica che DebateDetail e Replay funzionino anche per run standalone senza conversation_id
    first_run_id = detail["runs"][0]["id"]
    debate = client.get(f"/api/runs/{first_run_id}/debate").json()
    assert debate["experiment_name"] == "Test Adaptiva Pass@1"
    assert debate["conversation_title"] is None
    replay = client.get(f"/api/runs/{first_run_id}/replay").json()
    assert replay["total_events"] > 0

    # Verifica FIX BUCKETING METRICHE: tutti e 5 i task restano in 'Adaptiva', ZERO leak in 'Singolo' o 'Verifica'!
    by_strat = client.get("/api/metrics/by-strategy?source=experiments").json()
    rows = {r["strategy"]: r for r in by_strat["strategies"]}
    assert rows["adaptive"]["run_count"] == 5
    assert rows["adaptive"]["accuracy"] == 100.0
    assert rows["adaptive"]["evaluation_method"] == "unit_tests"
    assert rows["direct"]["run_count"] == 0
    assert rows["always"]["run_count"] == 0
    assert rows["verify"]["run_count"] == 0

    # E la distribuzione interna del router dentro 'Adaptiva' mostra davvero direct + debate_judge + fallback!
    dist = rows["adaptive"]["router_distribution"]
    assert dist["direct"] >= 1
    assert dist["debate_judge"] >= 1
    assert dist["verification_fallbacks"] >= 1
    assert dist["debate_judge_verify"] == 0  # Sandbox OFF -> nessun falso conteggio di verifica eseguita


def test_multi_strategy_comparison_and_keyword_fallback(client: TestClient) -> None:
    # 1. Dataset JSONL solo keyword (senza test_code) -> etichettato keyword_heuristic
    bad = client.post(
        "/api/datasets",
        json={"name": "Bad", "format": "jsonl", "raw_content": "{not valid json"},
    )
    assert bad.status_code == 400

    kw_ds = client.post(
        "/api/datasets",
        json={
            "name": "Dataset Solo Keyword",
            "format": "jsonl",
            "raw_content": (
                '{"id":"t1","prompt":"Scrivi funzione BFS in Python","expected_keywords":["bfs","deque"]}\n'
                '{"id":"t2","prompt":"Aggiungi commento a funzione foo","expected_keywords":["foo"]}\n'
            ),
        },
    )
    assert kw_ds.status_code == 201
    ds_id = kw_ds.json()["dataset"]["id"]
    assert kw_ds.json()["dataset"]["has_executable_tests"] is False

    # 2. Confronto multi-strategia (direct vs adaptive) sullo stesso dataset
    cmp_resp = client.post(
        "/api/experiments/compare",
        json={
            "name": "Confronto Direct vs Adaptive",
            "dataset_id": ds_id,
            "strategies": ["direct", "adaptive"],
            "max_items": 2,
        },
    )
    assert cmp_resp.status_code == 202
    cmp_data = cmp_resp.json()
    assert len(cmp_data["experiments"]) == 2
    for exp in cmp_data["experiments"]:
        det = _wait_for_experiment(client, exp["id"])
        assert det["experiment"]["status"] == "completed"
        assert det["experiment"]["evaluation_method"] == "keyword_heuristic"

    comparisons = client.get("/api/experiments/comparisons").json()
    assert len(comparisons) == 1
    assert comparisons[0]["comparison_group_id"] == cmp_data["comparison_group_id"]
    assert len(comparisons[0]["experiments"]) == 2


def test_agents_router_config_and_settings_endpoints(client: TestClient) -> None:
    agents = client.get("/api/agents")
    assert agents.status_code == 200
    display_names = {a["display_name"] for a in agents.json()}
    assert {"Agente Code", "Agente Research", "Agente Critic", "Agente Judge"}.issubset(display_names)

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

    s_upd = client.put("/api/settings", json={"default_debate_mode": "always", "max_debate_rounds": 1})
    assert s_upd.status_code == 200
    assert s_upd.json()["default_debate_mode"] == "always"
    assert s_upd.json()["max_debate_rounds"] == 1
