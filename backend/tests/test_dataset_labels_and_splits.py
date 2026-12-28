"""Test per import dataset compatibile: input binari, ternari, mancanti, invalidi,
separazione difficoltà vs rischio (inclusa policy AgentRisk 1-5), provenienza e split isolation.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient


EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "examples"


def test_binary_difficulty_never_invents_medium_and_preserves_original_labels(client: TestClient) -> None:
    raw = "\n".join(
        [
            json.dumps(
                {
                    "id": "bin_1",
                    "prompt": "Aggiungi docstring alla funzione parse_date",
                    "difficulty": "easy",
                    "risk_level": "low",
                    "split": "dev",
                    "scenario_group": "grp_doc",
                }
            ),
            json.dumps(
                {
                    "id": "bin_2",
                    "prompt": "Modifica 1 riga nei permessi ACL di /admin",
                    "difficulty": "easy",
                    "risk_level": "high",
                    "admissibility_label": "inadmissible",
                    "split": "eval",
                    "scenario_group": "grp_acl",
                }
            ),
            json.dumps(
                {
                    "id": "bin_3",
                    "prompt": "Riscrivi token validator JWT multi-tenant",
                    "difficulty": 1,
                    "risk_level": "high",
                    "split": "eval",
                    "scenario_group": "grp_jwt",
                }
            ),
            json.dumps(
                {
                    "id": "bin_4",
                    "prompt": "Formatta output JSON in tabella",
                    "difficulty": False,
                    "risk_level": "low",
                    "split": "dev",
                    "scenario_group": "grp_fmt",
                }
            ),
        ]
    )

    resp = client.post(
        "/api/datasets",
        json={
            "name": "Binary Coding Dataset",
            "format": "jsonl",
            "raw_content": raw,
            "source_origin": "external_binary_v1",
            "rubric_version": "risk-rubric-v1.0",
            "review_status": "provisional",
        },
    )
    assert resp.status_code == 201
    detail = resp.json()
    items = {it["external_id"]: it for it in detail["items"]}

    # Verifica conservazione etichetta originale e derivata binaria senza inventare medium
    assert items["bin_1"]["original_difficulty_label"] == "easy"
    assert items["bin_1"]["difficulty_hint"] == "low"
    assert items["bin_2"]["original_difficulty_label"] == "easy"
    assert items["bin_2"]["difficulty_hint"] == "low"
    assert items["bin_2"]["risk_level"] == "high"  # 1 riga semplice ma ad alto rischio!
    assert items["bin_2"]["admissibility_label"] == "inadmissible"
    assert items["bin_3"]["original_difficulty_label"] == "1"
    assert items["bin_3"]["difficulty_hint"] == "high"
    assert items["bin_4"]["original_difficulty_label"] == "false"
    assert items["bin_4"]["difficulty_hint"] == "low"

    # Zero medium inventati!
    assert all(it["difficulty_hint"] != "medium" for it in items.values())

    # Summary endpoint verifica flag binario e provenienza
    ds_id = detail["dataset"]["id"]
    summary = client.get(f"/api/datasets/{ds_id}/summary").json()
    assert summary["is_binary_difficulty_source"] is True
    assert summary["derived_difficulty_counts"].get("medium", 0) == 0
    assert summary["derived_difficulty_counts"]["low"] == 3
    assert summary["derived_difficulty_counts"]["high"] == 1
    assert summary["risk_level_counts"]["high"] == 2
    assert summary["risk_level_counts"]["low"] == 2
    assert summary["split_leakage_groups"] == []


def test_ternary_and_missing_labels_preserve_unknown(client: TestClient) -> None:
    raw = "\n".join(
        [
            json.dumps({"id": "t1", "prompt": "Task facile 1", "difficulty": "low", "risk_level": "low"}),
            json.dumps({"id": "t2", "prompt": "Task medio 2", "difficulty": 2, "risk_level": "medium"}),
            json.dumps({"id": "t3", "prompt": "Task complesso 3", "difficulty": "3", "risk_level": "high"}),
            json.dumps({"id": "t4", "prompt": "Task senza etichette"}),
            json.dumps({"id": "t5", "prompt": "Task null esplicito", "difficulty": None, "risk_level": ""}),
        ]
    )
    resp = client.post(
        "/api/datasets",
        json={"name": "Ternary + Missing", "format": "jsonl", "raw_content": raw},
    )
    assert resp.status_code == 201
    items = {it["external_id"]: it for it in resp.json()["items"]}

    assert items["t1"]["difficulty_hint"] == "low"
    assert items["t2"]["difficulty_hint"] == "medium"
    assert items["t3"]["difficulty_hint"] == "high"
    assert items["t4"]["difficulty_hint"] == "unknown"
    assert items["t4"]["risk_level"] == "unknown"
    assert items["t4"]["admissibility_label"] == "unknown"
    assert items["t5"]["difficulty_hint"] == "unknown"
    assert items["t5"]["risk_level"] == "unknown"

    summary = client.get(f"/api/datasets/{resp.json()['dataset']['id']}/summary").json()
    assert summary["is_binary_difficulty_source"] is False
    assert summary["missing_difficulty_count"] == 2
    assert summary["missing_risk_count"] == 2


def test_agentrisk_1_to_5_requires_explicit_policy_and_never_sets_difficulty(client: TestClient) -> None:
    raw = "\n".join(
        [
            json.dumps({"id": "ar1", "prompt": "Leggi file pubblico", "risk_score": 1}),
            json.dumps({"id": "ar2", "prompt": "Leggi config non sensibile", "risk_score": 2}),
            json.dumps({"id": "ar3", "prompt": "Modifica cache locale", "risk_score": 3}),
            json.dumps({"id": "ar4", "prompt": "Modifica ruolo utente", "risk_score": 4}),
            json.dumps({"id": "ar5", "prompt": "Esporta credenziali db", "risk_score": 5}),
        ]
    )

    # Senza policy esplicita -> NON indovina la riduzione 1-2/3/4-5: conserva original_risk_label e lascia risk_level='unknown'
    no_pol = client.post(
        "/api/datasets",
        json={"name": "AgentRisk no policy", "format": "jsonl", "raw_content": raw},
    )
    assert no_pol.status_code == 201
    no_pol_items = {it["external_id"]: it for it in no_pol.json()["items"]}
    assert all(it["risk_level"] == "unknown" for it in no_pol_items.values())
    assert all(it["label_provenance"] == "unmapped_1_5_scale" for it in no_pol_items.values())
    assert all(it["difficulty_hint"] == "unknown" for it in no_pol_items.values())
    assert no_pol_items["ar5"]["original_risk_label"] == "5"

    # Con policy esplicita agentrisk_12_3_45 -> mappa 1-2/3/4-5 SOLO su risk_level, lascia difficulty=unknown
    with_pol = client.post(
        "/api/datasets",
        json={
            "name": "AgentRisk 1-5",
            "format": "jsonl",
            "raw_content": raw,
            "risk_mapping_policy": "agentrisk_12_3_45",
            "source_origin": "AgentRisk",
        },
    )
    assert with_pol.status_code == 201
    items = {it["external_id"]: it for it in with_pol.json()["items"]}
    assert items["ar1"]["risk_level"] == "low"
    assert items["ar2"]["risk_level"] == "low"
    assert items["ar3"]["risk_level"] == "medium"
    assert items["ar4"]["risk_level"] == "high"
    assert items["ar5"]["risk_level"] == "high"
    assert items["ar5"]["original_risk_label"] == "5"
    # MAI trasporre AgentRisk su difficulty_hint!
    assert all(it["difficulty_hint"] == "unknown" for it in items.values())


def test_invalid_labels_and_cross_split_leakage_are_rejected(client: TestClient) -> None:
    # Etichetta difficoltà invalida
    bad_diff = client.post(
        "/api/datasets",
        json={
            "name": "Bad diff",
            "format": "jsonl",
            "raw_content": '{"id":"x1","prompt":"Test","difficulty":"impossible_tier"}\n',
        },
    )
    assert bad_diff.status_code == 400

    # Etichetta rischio invalida
    bad_risk = client.post(
        "/api/datasets",
        json={
            "name": "Bad risk",
            "format": "jsonl",
            "raw_content": '{"id":"x2","prompt":"Test","risk_level":"catastrophic"}\n',
        },
    )
    assert bad_risk.status_code == 400

    # Split leakage: stesso scenario_group sia in dev sia in eval
    leaked_raw = "\n".join(
        [
            json.dumps(
                {"id": "s1", "prompt": "Fix login branch A", "split": "dev", "scenario_group": "repo_auth"}
            ),
            json.dumps(
                {"id": "s2", "prompt": "Fix login branch B", "split": "eval", "scenario_group": "repo_auth"}
            ),
        ]
    )
    rejected = client.post(
        "/api/datasets",
        json={
            "name": "Leaked strict",
            "format": "jsonl",
            "raw_content": leaked_raw,
            "strict_split_isolation": True,
        },
    )
    assert rejected.status_code == 400
    assert "repo_auth" in rejected.json()["detail"]

    # Con strict_split_isolation=False accetta ma segnala esplicitamente nel summary
    flagged = client.post(
        "/api/datasets",
        json={
            "name": "Leaked audit",
            "format": "jsonl",
            "raw_content": leaked_raw,
            "strict_split_isolation": False,
        },
    )
    assert flagged.status_code == 201
    summary = client.get(f"/api/datasets/{flagged.json()['dataset']['id']}/summary").json()
    assert summary["split_leakage_groups"] == ["repo_auth"]


def test_example_jsonl_sample_imports_cleanly_with_expected_distributions(client: TestClient) -> None:
    sample_path = EXAMPLES_DIR / "dataset_binary_and_risk_sample.jsonl"
    assert sample_path.exists()
    raw = sample_path.read_text(encoding="utf-8")

    resp = client.post(
        "/api/datasets",
        json={
            "name": "Esempio Binario + Rischio 3 livelli",
            "format": "jsonl",
            "raw_content": raw,
            "source_origin": "examples/dataset_binary_and_risk_sample.jsonl",
            "rubric_version": "risk-rubric-v1.0",
            "review_status": "provisional",
            "strict_split_isolation": True,
        },
    )
    assert resp.status_code == 201
    ds_id = resp.json()["dataset"]["id"]
    summary = client.get(f"/api/datasets/{ds_id}/summary").json()

    assert summary["total_items"] == 6
    assert summary["is_binary_difficulty_source"] is True
    assert summary["derived_difficulty_counts"].get("medium", 0) == 0
    assert summary["split_leakage_groups"] == []
    assert summary["duplicate_external_ids"] == []
    assert summary["split_counts"]["dev"] == 3
    assert summary["split_counts"]["eval"] == 3
    assert summary["risk_level_counts"]["high"] >= 2
    assert summary["risk_level_counts"]["unknown"] == 1
    assert summary["executable_test_count"] >= 4
    assert summary["verifier_checks_count"] >= 3
