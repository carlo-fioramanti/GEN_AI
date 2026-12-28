"""Test di accettazione automatizzati per separazione Chat vs Esperimenti,
annullamento isolato, batch falliti, record ambigui preesistenti e filtro provider Mock/Reali.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.models import Conversation, Dataset, Experiment, Message, Run
from app.services.origin_utils import classify_run_origin


def _wait_for_run(client: TestClient, run_id: str, timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = client.get(f"/api/runs/{run_id}")
        assert resp.status_code == 200
        data = resp.json()
        if data["status"] in {"completed", "failed", "cancelled"}:
            return data
        time.sleep(0.03)
    raise AssertionError(f"Run {run_id} non terminata entro {timeout}s")


def _wait_for_experiment(client: TestClient, exp_id: str, timeout: float = 20.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = client.get(f"/api/experiments/{exp_id}")
        assert resp.status_code == 200
        exp = resp.json()["experiment"]
        if exp["status"] in {"completed", "failed", "cancelled"}:
            return resp.json()
        time.sleep(0.04)
    raise AssertionError(f"Experiment {exp_id} non terminato entro {timeout}s")


def test_acceptance_chat_and_batch_interleaved_stay_strictly_isolated(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test di accettazione Sezione 1:
    1. Apri una chat e invia un messaggio manuale.
    2. Avvia un batch su Esperimenti.
    3. Continua la chat durante il batch.
    4. Ricarica Chat, Esperimenti, Replay e Metriche:
       - cronologia e conteggi Chat cambiano SOLO per messaggi manuali;
       - ogni risultato batch compare UNA sola volta nel proprio esperimento con conversation_id=None.
    """
    monkeypatch.setenv("MOCK_STREAM_DELAY_SECONDS", "0.02")
    from app.config import get_settings

    get_settings.cache_clear()

    # 1. Apri una chat e invia messaggio manuale #1
    conv = client.post("/api/conversations", json={"title": "Chat manuale isolata"}).json()
    conv_id = conv["id"]
    send1 = client.post(
        f"/api/conversations/{conv_id}/messages",
        json={"content": "Scrivi funzione BFS in Python", "debate_mode": "never"},
    )
    assert send1.status_code == 202
    run1_id = send1.json()["run_id"]
    run1 = _wait_for_run(client, run1_id)
    assert run1["status"] == "completed"
    assert run1["origin"] == "chat"

    # 2. Carica dataset demo e avvia batch Esperimenti
    ds = client.post("/api/datasets/demo").json()["dataset"]
    exp_resp = client.post(
        "/api/experiments",
        json={
            "name": "Batch concorrente isolato",
            "dataset_id": ds["id"],
            "strategy": "direct",
            "max_items": 5,
        },
    )
    assert exp_resp.status_code == 202
    exp_id = exp_resp.json()["id"]

    # 3. Continua la chat DURANTE il batch (messaggio manuale #2)
    send2 = client.post(
        f"/api/conversations/{conv_id}/messages",
        json={"content": "Aggiungi commento a funzione foo", "debate_mode": "never"},
    )
    assert send2.status_code == 202
    run2_id = send2.json()["run_id"]

    run2 = _wait_for_run(client, run2_id)
    assert run2["status"] == "completed"

    exp_detail = _wait_for_experiment(client, exp_id)
    exp = exp_detail["experiment"]
    assert exp["status"] == "completed"
    assert exp["completed_items"] == 5
    assert exp["succeeded_items"] == 5
    assert exp["failed_items"] == 0

    # 4. Ricarica Chat: SOLO 1 conversazione, 2 turni manuali (user + coding_agent + final = 6 messaggi), 2 run manuali
    convs = client.get("/api/conversations").json()
    assert len(convs) == 1
    assert convs[0]["id"] == conv_id
    assert convs[0]["message_count"] == 6

    timeline = client.get(f"/api/conversations/{conv_id}/timeline").json()
    assert len(timeline["runs"]) == 2
    assert {r["id"] for r in timeline["runs"]} == {run1_id, run2_id}
    assert all(r["origin"] == "chat" and r["experiment_id"] is None for r in timeline["runs"])
    assert all(e["run_id"] in {None, run1_id, run2_id} for e in timeline["events"])

    # 5. Ricarica Esperimento: 5 run distinte (una per item), tutte con conversation_id=None
    exp_runs = exp_detail["runs"]
    assert len(exp_runs) == 5
    item_ids = [r["dataset_item_id"] for r in exp_runs]
    assert len(set(item_ids)) == 5  # Ogni risultato batch compare esattamente una volta
    assert all(
        r["conversation_id"] is None
        and r["experiment_id"] == exp_id
        and r["origin"] == "experiment"
        for r in exp_runs
    )

    # 6. Replay filtrato per origine separa esattamente Chat (2) ed Esperimenti (5)
    chat_runs_api = client.get("/api/runs?source=chat").json()
    exp_runs_api = client.get("/api/runs?source=experiments").json()
    assert len(chat_runs_api) == 2
    assert len(exp_runs_api) == 5
    assert set(r["id"] for r in chat_runs_api).isdisjoint(r["id"] for r in exp_runs_api)

    # 7. Metriche separate per origine
    m_chat = client.get("/api/metrics/summary?source=chat").json()
    m_exp = client.get("/api/metrics/summary?source=experiments").json()
    assert m_chat["total_runs"] == 2
    assert m_chat["chat_runs"] == 2
    assert m_chat["experiment_runs"] == 0
    assert m_exp["total_runs"] == 5
    assert m_exp["experiment_runs"] == 5
    assert m_exp["chat_runs"] == 0


def test_cancelling_experiment_leaves_chat_active_and_vice_versa(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Interrompere un flusso (batch o chat) lascia completare normalmente l'altro."""
    monkeypatch.setenv("MOCK_STREAM_DELAY_SECONDS", "0.06")
    from app.config import get_settings

    get_settings.cache_clear()

    ds = client.post("/api/datasets/demo").json()["dataset"]
    conv = client.post("/api/conversations", json={"title": "Chat resiliente"}).json()
    conv_id = conv["id"]

    # Direzione 1: avvia Chat + Esperimento, annulla l'Esperimento -> Chat completa
    send_chat = client.post(
        f"/api/conversations/{conv_id}/messages",
        json={"content": "Scrivi BFS in Python", "debate_mode": "never"},
    )
    chat_run_id = send_chat.json()["run_id"]

    exp1 = client.post(
        "/api/experiments",
        json={"name": "Batch da annullare", "dataset_id": ds["id"], "strategy": "always", "max_items": 5},
    ).json()
    cancel_resp = client.post(f"/api/experiments/{exp1['id']}/cancel")
    assert cancel_resp.status_code == 200

    chat_done = _wait_for_run(client, chat_run_id)
    assert chat_done["status"] == "completed"
    exp1_done = _wait_for_experiment(client, exp1["id"])
    assert exp1_done["experiment"]["status"] in {"cancelled", "completed"}

    # Direzione 2: avvia Chat #2 + Esperimento #2, elimina la Chat #2 -> Esperimento #2 completa
    conv2 = client.post("/api/conversations", json={"title": "Chat da eliminare"}).json()
    client.post(
        f"/api/conversations/{conv2['id']}/messages",
        json={"content": "Fix auth flow", "debate_mode": "always"},
    )
    exp2 = client.post(
        "/api/experiments",
        json={"name": "Batch che sopravvive", "dataset_id": ds["id"], "strategy": "direct", "max_items": 3},
    ).json()

    del_resp = client.delete(f"/api/conversations/{conv2['id']}")
    assert del_resp.status_code == 204

    exp2_done = _wait_for_experiment(client, exp2["id"])
    assert exp2_done["experiment"]["status"] == "completed"
    assert exp2_done["experiment"]["succeeded_items"] == 3


def test_failed_and_partially_failed_batches_report_explicit_errors(client: TestClient) -> None:
    """Un batch fallito NON deve apparire come 'completed' silenziosamente; gli errori sono espliciti."""
    # Batch totalmente fallito (1/1 task con [simulate_error])
    ds_fail = client.post(
        "/api/datasets",
        json={
            "name": "Dataset errore totale",
            "format": "jsonl",
            "raw_content": '{"id":"err1","prompt":"Task che fallisce [simulate_error]","difficulty":"high"}\n',
        },
    ).json()["dataset"]

    exp_fail = client.post(
        "/api/experiments",
        json={"name": "Batch fallito", "dataset_id": ds_fail["id"], "strategy": "direct", "max_items": 1},
    ).json()
    det_fail = _wait_for_experiment(client, exp_fail["id"])
    exp = det_fail["experiment"]
    assert exp["status"] == "failed"
    assert exp["failed_items"] == 1
    assert exp["succeeded_items"] == 0
    assert exp["error"] is not None and "fallit" in exp["error"].lower()
    assert det_fail["runs"][0]["status"] == "failed"

    # Batch parzialmente fallito (1 ok + 1 errore)
    ds_partial = client.post(
        "/api/datasets",
        json={
            "name": "Dataset errore parziale",
            "format": "jsonl",
            "raw_content": (
                '{"id":"ok1","prompt":"Scrivi BFS in Python","expected_keywords":["bfs"]}\n'
                '{"id":"err2","prompt":"Altro task [simulate_error]","expected_keywords":["foo"]}\n'
            ),
        },
    ).json()["dataset"]
    exp_part = client.post(
        "/api/experiments",
        json={"name": "Batch parziale", "dataset_id": ds_partial["id"], "strategy": "direct", "max_items": 2},
    ).json()
    det_part = _wait_for_experiment(client, exp_part["id"])
    exp_p = det_part["experiment"]
    assert exp_p["status"] == "completed"
    assert exp_p["succeeded_items"] == 1
    assert exp_p["failed_items"] == 1
    assert exp_p["error"] is not None and "1/2" in exp_p["error"]

    # Le metriche end-to-end contano i fallimenti operativi nel denominatore
    summary = client.get(f"/api/metrics/summary?source=experiments&experiment_ids={exp_part['id']}").json()
    assert summary["total_runs"] == 2
    assert summary["failed_runs"] == 1
    assert summary["completed_runs"] == 1
    by_strat = client.get(f"/api/metrics/by-strategy?source=experiments&experiment_ids={exp_part['id']}").json()
    direct_row = next(r for r in by_strat["strategies"] if r["strategy"] == "direct")
    assert direct_row["end_to_end_success_rate"] == 50.0


def test_ambiguous_preexisting_records_and_provider_mode_filtering(client: TestClient) -> None:
    """Gestione esplicita senza cancellazioni distruttive di record ambigui preesistenti
    e separazione netta Mock vs Provider Reali + filtro `experiment_ids`.
    """
    conv = client.post("/api/conversations", json={"title": "Chat con record ambiguo"}).json()
    conv_id = conv["id"]
    send = client.post(
        f"/api/conversations/{conv_id}/messages",
        json={"content": "Scrivi BFS in Python", "debate_mode": "never"},
    )
    _wait_for_run(client, send.json()["run_id"])

    ds = client.post("/api/datasets/demo").json()["dataset"]
    exp = client.post(
        "/api/experiments",
        json={"name": "Exp Mock", "dataset_id": ds["id"], "strategy": "direct", "max_items": 2},
    ).json()
    _wait_for_experiment(client, exp["id"])

    # Inserisci nel DB 2 record preesistenti ambigui + 1 run reale sintetica (openai_compatible)
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        amb1 = Run(
            id="run_amb_both",
            conversation_id=conv_id,
            experiment_id=exp["id"],
            dataset_id=ds["id"],
            origin=None,  # Simula record preesistente prima della migrazione
            status="completed",
            debate_mode="auto",
            selected_strategy="direct",
            provider="mock",
            measurement_source="mock",
            input_tokens=100,
            output_tokens=50,
            latency_ms=100,
            started_at=now,
            ended_at=now,
        )
        amb2 = Run(
            id="run_amb_orphan",
            conversation_id=None,
            experiment_id=None,
            dataset_id=None,
            origin=None,
            status="completed",
            debate_mode="never",
            selected_strategy="direct",
            provider="mock",
            measurement_source="mock",
            input_tokens=80,
            output_tokens=20,
            latency_ms=80,
            started_at=now,
            ended_at=now,
        )
        real_exp = Experiment(
            id="exp_real_synthetic",
            name="Exp Real Provider",
            dataset_id=ds["id"],
            strategy="direct",
            condition_code="A",
            status="completed",
            provider="openai_compatible",
            model="gpt-4o-mini",
            total_items=1,
            completed_items=1,
            created_at=now,
            ended_at=now,
        )
        real_run = Run(
            id="run_real_1",
            conversation_id=None,
            experiment_id="exp_real_synthetic",
            dataset_id=ds["id"],
            origin="experiment",
            status="completed",
            debate_mode="never",
            selected_strategy="direct",
            provider="openai_compatible",
            model="gpt-4o-mini",
            measurement_source="provider_reported",
            input_tokens=400,
            output_tokens=200,
            cost_usd=0.0123,
            latency_ms=950,
            predicted_correctness=True,
            evaluation_method="unit_tests",
            started_at=now,
            ended_at=now,
        )
        assert classify_run_origin(amb1) == "ambiguous"
        assert classify_run_origin(amb2) == "ambiguous"
        assert classify_run_origin(real_run) == "experiment"
        db.add_all([amb1, amb2, real_exp, real_run])
        db.commit()

    # Chat timeline esclude amb1 (che ha experiment_id) e contiene solo la run manuale!
    conv_timeline = client.get(f"/api/conversations/{conv_id}/timeline").json()
    assert len(conv_timeline["runs"]) == 1
    assert all(r["id"] != "run_amb_both" for r in conv_timeline["runs"])

    # Replay distingue source=ambiguous, source=chat, source=experiments e provider_mode
    amb_runs = client.get("/api/runs?source=ambiguous").json()
    assert {r["id"] for r in amb_runs} == {"run_amb_both", "run_amb_orphan"}
    assert all(r["origin"] == "ambiguous" for r in amb_runs)

    real_only_runs = client.get("/api/runs?source=experiments&provider_mode=real").json()
    assert [r["id"] for r in real_only_runs] == ["run_real_1"]

    # Metriche summary: separa ambiguo, mock e reale senza mescolarli
    m_all = client.get("/api/metrics/summary?source=all&provider_mode=all").json()
    assert m_all["ambiguous_runs"] == 2
    assert m_all["real_runs"] == 1
    assert m_all["mock_runs"] >= 3

    m_real = client.get("/api/metrics/summary?source=experiments&provider_mode=real").json()
    assert m_real["total_runs"] == 1
    assert m_real["total_cost_usd"] == pytest.approx(0.0123, rel=1e-4)
    assert m_real["cost_measurement_source"] == "provider_reported"
    assert m_real["accuracy"] == 100.0

    m_mock = client.get("/api/metrics/summary?source=experiments&provider_mode=mock").json()
    assert m_mock["total_runs"] == 2
    assert m_mock["total_cost_usd"] is None
    assert m_mock["cost_measurement_source"] == "mock"

    # Filtro esplicito experiment_ids isola il confronto scientifico al solo esperimento selezionato
    m_scoped = client.get(
        f"/api/metrics/summary?source=experiments&experiment_ids={exp['id']}"
    ).json()
    assert m_scoped["total_runs"] == 2
    assert all(r["experiment_id"] == exp["id"] for r in m_scoped["recent_runs"])
