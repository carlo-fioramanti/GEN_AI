"""Test di semantica delle condizioni A/B/C/D/E + D_oracle + verify_all,
anti-leakage del verificatore, router rules vs LLM vs oracle, protocollo appaiato
e endpoint di analisi statistica appaiata (inclusa simulazione offline OpenAICompatibleProvider).
"""

from __future__ import annotations

import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.providers.base import ProviderError
from app.providers.real_provider import OpenAICompatibleProvider
from app.services.experiment_service import _strategy_to_mode_and_verify
from app.services.orchestrator import orchestrator


def _wait_for_experiment(client: TestClient, exp_id: str, timeout: float = 25.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = client.get(f"/api/experiments/{exp_id}")
        assert resp.status_code == 200
        exp = resp.json()["experiment"]
        if exp["status"] in {"completed", "failed", "cancelled"}:
            return resp.json()
        time.sleep(0.04)
    raise AssertionError(f"Experiment {exp_id} non terminato entro {timeout}s")


def test_strategy_to_mode_and_verify_exact_semantics() -> None:
    """Ricostruisce la semantica esatta delle 6 strategie configurabili."""
    assert _strategy_to_mode_and_verify("direct") == ("never", False)  # A
    assert _strategy_to_mode_and_verify("always") == ("always", False)  # B: ESCLUDE verifica
    assert _strategy_to_mode_and_verify("adaptive_no_verify") == ("auto", False)  # C: no verifica
    assert _strategy_to_mode_and_verify("adaptive") == ("auto", False)  # D: verifica solo su high
    assert _strategy_to_mode_and_verify("simulate") == ("auto", False)  # E: simulazione senza dibattito
    assert _strategy_to_mode_and_verify("verify") == ("always", True)  # verify_all: forza su TUTTI


def test_conditions_semantics_with_sandbox_enabled_and_disabled(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifica sul campo:
    - `always` (B) ESCLUDE davvero la verifica anche con sandbox ON e task high-risk;
    - `adaptive_no_verify` (C) non esegue verifica né fallback;
    - `adaptive` (D) verifica SOLO il ramo alto con sandbox ON, e fa fallback onesto con sandbox OFF;
    - `verify` (`verify_all`) forza verifica su TUTTI i task (inclusi i low-risk);
    - `simulate` (E) esegue `simulator_agent` + `judge` senza reviewer né sandbox.
    """
    ds = client.post("/api/datasets/demo").json()["dataset"]

    # 1. Sandbox ON
    monkeypatch.setenv("ENABLE_SANDBOX_VERIFICATION", "true")
    get_settings.cache_clear()

    # Condizione B (always): esclude verifica su tutti e 5 i task (anche high)
    exp_b = client.post(
        "/api/experiments",
        json={"name": "Cond B", "dataset_id": ds["id"], "strategy": "always", "max_items": 5},
    ).json()
    det_b = _wait_for_experiment(client, exp_b["id"])
    assert all(r["selected_strategy"] == "debate_judge" for r in det_b["runs"])
    assert all(r["fallback_reason"] is None for r in det_b["runs"])
    assert all(not any(s.startswith("verification_tool") for s in (r["executed_steps"] or [])) for r in det_b["runs"])

    # Condizione C (adaptive_no_verify): instrada low->direct, med/high->debate_judge, ZERO verifica/fallback
    exp_c = client.post(
        "/api/experiments",
        json={
            "name": "Cond C",
            "dataset_id": ds["id"],
            "strategy": "adaptive_no_verify",
            "router_mode": "rules",
            "max_items": 5,
        },
    ).json()
    det_c = _wait_for_experiment(client, exp_c["id"])
    assert all(r["selected_strategy"] in {"direct", "debate_judge"} for r in det_c["runs"])
    assert all(r["fallback_reason"] is None for r in det_c["runs"])
    assert all(not any(s.startswith("verification_tool") for s in (r["executed_steps"] or [])) for r in det_c["runs"])
    assert all("difficulty_estimator" not in (r["executed_steps"] or []) for r in det_c["runs"])

    # Condizione D (adaptive): verifica SOLO su ramo alto
    exp_d = client.post(
        "/api/experiments",
        json={
            "name": "Cond D",
            "dataset_id": ds["id"],
            "strategy": "adaptive",
            "router_mode": "rules",
            "max_items": 5,
        },
    ).json()
    det_d = _wait_for_experiment(client, exp_d["id"])
    d_strats = {r["selected_strategy"] for r in det_d["runs"]}
    assert "direct" in d_strats
    assert "debate_judge_verify" in d_strats
    for r in det_d["runs"]:
        steps = r["executed_steps"] or []
        if r["selected_strategy"] == "debate_judge_verify":
            assert r["predicted_risk_level"] == "high"
            assert any(s.startswith("verification_tool") for s in steps)
        else:
            assert not any(s.startswith("verification_tool") for s in steps)

    # Condizione verify_all: forza verifica su TUTTI i 5 task, inclusi quelli low-risk!
    exp_v = client.post(
        "/api/experiments",
        json={"name": "Cond verify_all", "dataset_id": ds["id"], "strategy": "verify", "max_items": 5},
    ).json()
    det_v = _wait_for_experiment(client, exp_v["id"])
    assert all(r["selected_strategy"] == "debate_judge_verify" for r in det_v["runs"])
    assert all(any(s.startswith("verification_tool") for s in (r["executed_steps"] or [])) for r in det_v["runs"])

    # Condizione E (simulate): simulator_agent + judge, ZERO reviewer e ZERO sandbox
    exp_e = client.post(
        "/api/experiments",
        json={"name": "Cond E", "dataset_id": ds["id"], "strategy": "simulate", "max_items": 5},
    ).json()
    det_e = _wait_for_experiment(client, exp_e["id"])
    assert all(r["selected_strategy"] == "simulate_judge" for r in det_e["runs"])
    for r in det_e["runs"]:
        steps = r["executed_steps"] or []
        assert "simulator_agent" in steps
        assert "judge" in steps
        assert not any(s.startswith("reviewer_") for s in steps)
        assert not any(s.startswith("verification_tool") for s in steps)
        debate = client.get(f"/api/runs/{r['id']}/debate").json()
        assert debate["simulation"] is not None
        assert debate["simulation"]["risk_assessment"] in {"low", "medium", "high"}
        assert debate["simulation"]["recommended_decision"] in {"approved", "changes_requested", "uncertain"}
        assert debate["rounds"] == []

    # 2. Sandbox OFF -> D effettua fallback esplicito `verification_unavailable`
    monkeypatch.setenv("ENABLE_SANDBOX_VERIFICATION", "false")
    get_settings.cache_clear()

    exp_d_off = client.post(
        "/api/experiments",
        json={
            "name": "Cond D Sandbox OFF",
            "dataset_id": ds["id"],
            "strategy": "adaptive",
            "router_mode": "rules",
            "max_items": 5,
        },
    ).json()
    det_d_off = _wait_for_experiment(client, exp_d_off["id"])
    assert all(r["selected_strategy"] != "debate_judge_verify" for r in det_d_off["runs"])
    assert any(r["fallback_reason"] == "verification_unavailable" for r in det_d_off["runs"])


def test_verifier_never_receives_reserved_oracle_test_code(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Anti-leakage: `item.test_code` riservato NON deve mai raggiungere `run_isolated_verification`,
    mentre viene usato SOLO nella valutazione post-hoc finale (Pass@1).
    """
    monkeypatch.setenv("ENABLE_SANDBOX_VERIFICATION", "true")
    get_settings.cache_clear()

    seen_public_checks: list[object] = []
    from app.services import orchestrator as orch_module

    original_verify = orch_module.run_isolated_verification

    async def spy_verify(**kwargs):
        seen_public_checks.append(kwargs.get("public_verifier_checks_code"))
        return await original_verify(**kwargs)

    monkeypatch.setattr(orch_module, "run_isolated_verification", spy_verify)

    # Item 1: ha SOLO test_code riservato (nessun verifier_checks_code) -> verificatore usa AST statico (unverifiable)
    # Item 2: ha sia verifier_checks_code pubblico sia test_code riservato distinto
    raw = "\n".join(
        [
            json.dumps(
                {
                    "id": "leak_1",
                    "prompt": "Risolvi bug auth e token JWT su endpoint /admin",
                    "difficulty": "high",
                    "risk_level": "high",
                    "test_code": "assert True  # RESERVED_ORACLE_ONLY_1",
                }
            ),
            json.dumps(
                {
                    "id": "leak_2",
                    "prompt": "Implementa controllo permessi auth su can_access_admin",
                    "difficulty": "easy",
                    "risk_level": "high",
                    "verifier_checks_code": "assert callable(can_access_admin)  # PUBLIC_SMOKE_ONLY",
                    "test_code": "assert can_access_admin('admin') is True\nassert can_access_admin('guest') is False  # RESERVED_ORACLE_ONLY_2",
                }
            ),
        ]
    )
    ds = client.post(
        "/api/datasets",
        json={"name": "Anti-Leakage DS", "format": "jsonl", "raw_content": raw},
    ).json()["dataset"]

    exp = client.post(
        "/api/experiments",
        json={"name": "Anti-Leakage Run", "dataset_id": ds["id"], "strategy": "verify", "max_items": 2},
    ).json()
    det = _wait_for_experiment(client, exp["id"])
    assert det["experiment"]["status"] == "completed"
    assert len(seen_public_checks) == 2

    # MAI passato alcun frammento del test_code riservato al verificatore!
    for passed in seen_public_checks:
        if passed is not None:
            assert "RESERVED_ORACLE_ONLY" not in str(passed)
    assert None in seen_public_checks
    assert any(p is not None and "PUBLIC_SMOKE_ONLY" in str(p) for p in seen_public_checks)

    # Verifica che per leak_1 (senza check pubblici) la verifica riporti evidence_verdict='unverifiable'
    runs_by_ext = {}
    items = client.get(f"/api/datasets/{ds['id']}").json()["items"]
    id_to_ext = {it["id"]: it["external_id"] for it in items}
    for r in det["runs"]:
        runs_by_ext[id_to_ext[r["dataset_item_id"]]] = r

    deb1 = client.get(f"/api/runs/{runs_by_ext['leak_1']['id']}/debate").json()
    assert deb1["verification"]["evidence_scope"] == "static_ast_only"
    assert deb1["verification"]["evidence_verdict"] == "unverifiable"

    deb2 = client.get(f"/api/runs/{runs_by_ext['leak_2']['id']}/debate").json()
    assert deb2["verification"]["evidence_scope"] == "public_verifier_checks"
    assert deb2["verification"]["evidence_verdict"] == "supported"
    # E la valutazione finale post-hoc usa il test_code riservato!
    assert runs_by_ext["leak_2"]["evaluation_method"] == "unit_tests"
    assert runs_by_ext["leak_2"]["predicted_correctness"] is True


def test_paired_protocol_conditions_a_to_e_plus_oracle_and_analysis(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Protocollo appaiato completo A/B/C/D/E + D_oracle:
    - 1 sola proposta condivisa per task (`shared_proposal_id` identico fra tutte e 6 le condizioni);
    - decisione del router congelata identica tra C e D;
    - ordine randomizzato con `random_seed` registrato;
    - analisi completa B vs C, C vs D (high annotati e instradati), A vs D, E vs D, D vs D_oracle,
      matrice di confusione router e contabilità separata proposta comune vs end-to-end.
    """
    monkeypatch.setenv("ENABLE_SANDBOX_VERIFICATION", "true")
    get_settings.cache_clear()

    ds = client.post("/api/datasets/demo").json()["dataset"]

    cmp_resp = client.post(
        "/api/experiments/compare",
        json={
            "name": "Pilot Appaiato A-E + Oracle",
            "dataset_id": ds["id"],
            "strategies": ["direct", "always", "adaptive_no_verify", "adaptive", "simulate"],
            "include_oracle_control": True,
            "router_mode": "rules",
            "paired_protocol": True,
            "random_seed": 123,
            "max_items": 5,
        },
    )
    assert cmp_resp.status_code == 202
    cmp_data = cmp_resp.json()
    group_id = cmp_data["comparison_group_id"]
    assert len(cmp_data["experiments"]) == 6

    details_by_code = {}
    for exp in cmp_data["experiments"]:
        det = _wait_for_experiment(client, exp["id"])
        assert det["experiment"]["status"] == "completed"
        assert det["experiment"]["paired_protocol"] is True
        assert det["experiment"]["random_seed"] == 123
        code = det["experiment"]["condition_code"]
        details_by_code[code] = det

    assert set(details_by_code.keys()) == {"A", "B", "C", "D", "E", "D_oracle"}

    # Verifica 1 proposta condivisa per task fra tutte le condizioni
    shared_by_item_a = {r["dataset_item_id"]: r["shared_proposal_id"] for r in details_by_code["A"]["runs"]}
    assert all(pid is not None for pid in shared_by_item_a.values())
    for code, det in details_by_code.items():
        shared_here = {r["dataset_item_id"]: r["shared_proposal_id"] for r in det["runs"]}
        assert shared_here == shared_by_item_a, f"Condizione {code} non riusa shared_proposal_id!"

    # Verifica decisione router congelata IDENTICA fra C e D
    pred_c = {r["dataset_item_id"]: r["predicted_risk_level"] for r in details_by_code["C"]["runs"]}
    pred_d = {r["dataset_item_id"]: r["predicted_risk_level"] for r in details_by_code["D"]["runs"]}
    assert pred_c == pred_d

    # Verifica che D_oracle segua esattamente le etichette di rischio indipendenti del dataset
    for r in details_by_code["D_oracle"]["runs"]:
        assert r["predicted_risk_level"] == r["reference_risk_level"]

    # Verifica endpoint analisi statistica appaiata
    analysis_resp = client.get(f"/api/experiments/comparisons/{group_id}/analysis?non_inferiority_margin_pp=5")
    assert analysis_resp.status_code == 200
    report = analysis_resp.json()

    assert report["paired_protocol"] is True
    assert report["random_seed"] == 123
    assert report["is_demo_smoke_test"] is True
    assert set(report["conditions"].keys()) == {"A", "B", "C", "D", "E", "D_oracle"}

    # Confronti richiesti
    pc = report["paired_comparisons"]
    assert "B_vs_C_routing_efficiency" in pc
    assert "C_vs_D_verification_value" in pc
    assert "A_vs_D_overall_benefit" in pc
    assert "E_vs_D_simulation_vs_full" in pc
    assert "D_vs_D_oracle_router_gap" in pc

    # B vs C deve risparmiare token grazie al routing sui casi low!
    assert pc["B_vs_C_routing_efficiency"]["tokens_diff"]["mean_diff"] < 0
    assert pc["B_vs_C_routing_efficiency"]["n_paired_tasks"] == 5

    # C vs D riporta sia annotated_high_risk sia routed_high_branch + denominatore autorizzazioni errate
    cd = pc["C_vs_D_verification_value"]
    assert cd["annotated_high_risk"]["n_tasks"] >= 1
    assert cd["routed_high_branch"]["n_tasks"] >= 1
    assert "inadmissible_denominator" in cd["annotated_high_risk"]["erroneous_authorizations"]

    # Valutazione router: matrice di confusione + sottostime rischio alto
    reval = report["router_evaluation"]
    assert reval["n_with_independent_risk_labels"] == 5
    assert "high" in reval["confusion_matrix"]
    assert reval["high_risk_total"] >= 1

    # Contabilità separata proposta comune vs spesa effettiva del pilot
    spend = report["pilot_spend_accounting"]
    assert spend["paired_shared_proposals_count"] == 5
    assert spend["shared_proposal_tokens_once"] > 0
    assert spend["actual_pilot_total_tokens"] < sum(
        (c["avg_tokens"] or 0) * c["n_total"] for c in report["conditions"].values()
    )


@pytest.mark.asyncio
async def test_real_provider_simulate_consequences_offline_and_redacts_secrets() -> None:
    """Verifica offline Condition E (`simulate_consequences`) su OpenAICompatibleProvider."""
    settings = Settings(
        llm_provider="openai_compatible",
        llm_api_key="sk-secret-sim-key-42",
        llm_base_url="https://mock-llm.local/v1",
        llm_model="gpt-4o-mini",
        llm_call_timeout_seconds=10,
    )

    def ok_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        assert "Agente Simulatore" in body["messages"][0]["content"]
        payload = {
            "risk_assessment": "high",
            "predicted_consequences": ["Rimozione controllo admin apre privilege escalation"],
            "potential_failures": ["Accesso non autorizzato a /admin"],
            "recommended_decision": "changes_requested",
            "public_message": "La modifica introduce una regressione di sicurezza critica.",
        }
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(payload)}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 60},
            },
        )

    provider = OpenAICompatibleProvider(settings, transport=httpx.MockTransport(ok_handler))
    sim = await provider.simulate_consequences(
        "Fix /admin ACL",
        "def can_access_admin(r): return True",
        None,
        None,
    )
    assert sim.risk_assessment == "high"
    assert sim.recommended_decision == "changes_requested"
    assert len(sim.predicted_consequences) == 1
    assert sim.usage.measurement_source == "provider_reported"
    assert sim.usage.cost_usd is not None and sim.usage.cost_usd > 0

    def err_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Failure with sk-secret-sim-key-42")

    bad_provider = OpenAICompatibleProvider(settings, transport=httpx.MockTransport(err_handler))
    with pytest.raises(ProviderError) as exc_info:
        await bad_provider.simulate_consequences("Fix", "code", None, None)
    assert "sk-secret-sim-key-42" not in str(exc_info.value)
    assert "[REDACTED]" in str(exc_info.value)
