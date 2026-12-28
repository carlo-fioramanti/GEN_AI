"""Test Step 3: file selection & ranking repo, nuovi file + strip proposed_file, listino prezzi .env, reset DB e Docker sandbox."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.providers.base import RepoContext
from app.providers.real_provider import OpenAICompatibleProvider
from app.services.repo_service import (
    _rank_files_by_relevance,
    build_isolated_unified_diff,
)
from app.services.verification_service import _build_pytest_command


@pytest.mark.asyncio
async def test_configurable_pricing_works_for_custom_models_and_ollama() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            content=(
                'data: {"choices":[{"delta":{"content":"Ok"}}]}\n\n'
                'data: {"choices":[],"usage":{"prompt_tokens":1000,"completion_tokens":500}}\n\n'
                "data: [DONE]\n\n"
            ).encode("utf-8"),
        )

    # 1. Modello custom (es. Gemini via OpenRouter) con prezzi configurati in .env
    gemini_settings = Settings(
        llm_provider="openai_compatible",
        llm_api_key="sk-mock",
        llm_base_url="https://mock.local/v1",
        llm_model="google/gemini-2.5-flash",
        llm_price_input_per_1m=0.30,
        llm_price_output_per_1m=2.50,
    )
    provider = OpenAICompatibleProvider(gemini_settings, transport=httpx.MockTransport(handler))
    res = await provider.run_coding_agent("ciao", [], None)
    # 1000/1e6 * 0.30 + 500/1e6 * 2.50 = 0.0003 + 0.00125 = 0.00155
    assert res.usage.cost_usd == pytest.approx(0.00155, rel=1e-6)

    # 2. Ollama locale con prezzi 0.0 -> costo 0.0 esplicito
    ollama_settings = Settings(
        llm_provider="openai_compatible",
        llm_api_key="",
        llm_base_url="http://localhost:11434/v1",
        llm_model="qwen2.5-coder:7b",
        llm_price_input_per_1m=0.0,
        llm_price_output_per_1m=0.0,
    )
    p2 = OpenAICompatibleProvider(ollama_settings, transport=httpx.MockTransport(handler))
    res2 = await p2.run_coding_agent("ciao", [], None)
    assert res2.usage.cost_usd == 0.0

    # 3. Modello sconosciuto senza prezzi configurati -> None (mai inventato)
    unknown_settings = Settings(
        llm_provider="openai_compatible",
        llm_api_key="sk-mock",
        llm_base_url="https://mock.local/v1",
        llm_model="custom-unknown-model",
    )
    p3 = OpenAICompatibleProvider(unknown_settings, transport=httpx.MockTransport(handler))
    res3 = await p3.run_coding_agent("ciao", [], None)
    assert res3.usage.cost_usd is None


@pytest.mark.asyncio
async def test_real_provider_allows_new_files_and_strips_raw_proposed_file_blocks(tmp_path: Path) -> None:
    raw_reply = (
        "Ho creato il nuovo modulo helper e aggiornato `auth.py`.\n\n"
        "```proposed_file:helpers/validators.py\n"
        "def is_non_empty(val: str) -> bool:\n"
        "    return bool(val and val.strip())\n"
        "```\n"
        "```proposed_file:.env\n"
        "SECRET=evil\n"
        "```\n"
        "```proposed_file:../outside.py\n"
        "x = 1\n"
        "```"
    )
    chunks = [raw_reply[i : i + 18] for i in range(0, len(raw_reply), 18)]
    sse_lines = "".join(
        f'data: {{"choices":[{{"delta":{{"content":{c!r}}}}}]}}\n\n'.replace("'", '"')
        for c in chunks
    )
    # Costruisci JSON valido con json.dumps
    import json

    sse_payload = "".join(
        f"data: {json.dumps({'choices': [{'delta': {'content': c}}]})}\n\n" for c in chunks
    ) + "data: [DONE]\n\n"

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            content=sse_payload.encode("utf-8"),
        )

    settings = Settings(
        llm_provider="openai_compatible",
        llm_api_key="sk-mock",
        llm_base_url="https://mock.local/v1",
        llm_model="gpt-4o-mini",
    )
    provider = OpenAICompatibleProvider(settings, transport=httpx.MockTransport(handler))
    repo_ctx = RepoContext(project_id="proj_1", project_name="demo", files={"auth.py": "x = 1\n"})

    streamed: list[str] = []

    async def on_delta(d: str) -> None:
        streamed.append(d)

    res = await provider.run_coding_agent("Crea validators.py", [], repo_ctx, on_delta=on_delta)

    # Il blocco raw proposed_file NON deve comparire nel testo pubblico né nello streaming live
    assert "proposed_file:" not in res.public_message
    assert "proposed_file:" not in "".join(streamed)
    assert "Ho creato il nuovo modulo helper" in res.public_message

    # Nuovo file consentito; .env e path traversal bloccati!
    assert "helpers/validators.py" in res.proposed_files
    assert ".env" not in res.proposed_files
    assert "../outside.py" not in res.proposed_files

    # Verifica generazione diff isolato con /dev/null per file nuovo
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "auth.py").write_text("x = 1\n", encoding="utf-8")
    diff_res = build_isolated_unified_diff(repo_dir, res.proposed_files)
    assert diff_res.status == "proposed"
    assert diff_res.files[0].path == "helpers/validators.py"
    assert diff_res.files[0].status == "added"
    assert "--- /dev/null" in diff_res.diff
    assert "+++ b/helpers/validators.py" in diff_res.diff


def test_repo_file_listing_and_relevance_ranking(client: TestClient) -> None:
    projs = client.get("/api/projects").json()
    auth_proj = next(p for p in projs if p["name"] == "demo-auth-service")

    files_resp = client.get(f"/api/projects/{auth_proj['id']}/files")
    assert files_resp.status_code == 200
    files = files_resp.json()["files"]
    assert "auth.py" in files
    assert "test_auth.py" in files

    # Ranking per rilevanza rispetto al prompt (non semplice ordine alfabetico)
    many_files = [f"aaa_module_{i}.py" for i in range(15)] + ["payments/billing_validator.py", "README.md"]
    ranked = _rank_files_by_relevance(many_files, "Correggi il bug nel billing_validator per payments")
    assert ranked[0] == "payments/billing_validator.py"


def test_reset_database_endpoint_requires_confirm_and_clears_data(client: TestClient) -> None:
    # Crea dati di prova
    client.post("/api/conversations", json={"title": "Chat da pulire"})
    client.post("/api/datasets/demo")
    assert len(client.get("/api/conversations").json()) == 1
    assert len(client.get("/api/datasets").json()) == 1

    # Senza conferma esplicita -> 400
    bad = client.post("/api/settings/reset-database", json={"confirm": False})
    assert bad.status_code == 400

    # Con conferma -> pulisce chat/dataset/run ma mantiene progetti allowlistati
    ok = client.post("/api/settings/reset-database", json={"confirm": True})
    assert ok.status_code == 200
    body = ok.json()
    assert body["status"] == "reset"
    assert body["deleted"]["conversations"] >= 1
    assert body["deleted"]["datasets"] >= 1

    assert len(client.get("/api/conversations").json()) == 0
    assert len(client.get("/api/datasets").json()) == 0
    assert len(client.get("/api/projects").json()) >= 1


def test_docker_sandbox_command_enforces_network_none_and_limits(tmp_path: Path) -> None:
    cfg = Settings(sandbox_execution_mode="docker", sandbox_docker_image="python:3.12-slim")
    cmd, display = _build_pytest_command(tmp_path, cfg, ["-q"])
    assert cmd[0] == "docker"
    assert "--network" in cmd and "none" in cmd
    assert "--memory" in cmd and "--cpus" in cmd and "--pids-limit" in cmd
    assert "docker run --network none" in display
