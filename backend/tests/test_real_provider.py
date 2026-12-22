"""Test unitari offline per OpenAICompatibleProvider (nessuna chiamata API reale o a pagamento)."""

from __future__ import annotations

import json

import httpx
import pytest

from app.config import Settings
from app.providers.base import ProviderError
from app.providers.real_provider import OpenAICompatibleProvider


def _make_settings() -> Settings:
    return Settings(
        llm_provider="openai_compatible",
        llm_api_key="sk-test-secret-key-999",
        llm_base_url="https://mock-llm.local/v1",
        llm_model="gpt-4o-mini",
        llm_call_timeout_seconds=10,
    )


@pytest.mark.asyncio
async def test_real_provider_streaming_and_usage_parsing() -> None:
    sse_payload = (
        'data: {"choices":[{"delta":{"content":"Ciao "}}]}\n\n'
        'data: {"choices":[{"delta":{"content":"mondo!"}}]}\n\n'
        'data: {"choices":[],"usage":{"prompt_tokens":100,"completion_tokens":50}}\n\n'
        "data: [DONE]\n\n"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer sk-test-secret-key-999"
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            content=sse_payload.encode("utf-8"),
        )

    provider = OpenAICompatibleProvider(_make_settings(), transport=httpx.MockTransport(handler))
    deltas: list[str] = []

    async def on_delta(d: str) -> None:
        deltas.append(d)

    res = await provider.run_coding_agent("Scrivi hello", [], None, on_delta=on_delta)
    assert res.public_message == "Ciao mondo!"
    assert deltas == ["Ciao ", "mondo!"]
    assert res.usage.measurement_source == "provider_reported"
    assert res.usage.input_tokens == 100
    assert res.usage.output_tokens == 50
    assert res.usage.cost_usd is not None and res.usage.cost_usd > 0
    assert res.is_demo is False


@pytest.mark.asyncio
async def test_real_provider_difficulty_and_judge_json_parsing() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        sys_prompt = body["messages"][0]["content"]
        if "Difficulty Estimator" in sys_prompt:
            content = '{"difficulty":"high","score":0.9,"reason":"Area sicurezza"}'
        else:
            content = (
                '{"verdict":"approved","summary":"Tutto coerente","issues":[],'
                '"suggested_action":"Procedi","public_message":"Soluzione approvata."}'
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": 40, "completion_tokens": 20},
            },
        )

    provider = OpenAICompatibleProvider(_make_settings(), transport=httpx.MockTransport(handler))
    diff = await provider.estimate_difficulty("Fix auth", None)
    assert diff.difficulty == "high"
    assert diff.score == 0.9

    judge = await provider.run_judge("Fix auth", "proposta", None, [], None)
    assert judge.verdict == "approved"
    assert judge.summary == "Tutto coerente"


@pytest.mark.asyncio
async def test_real_provider_sanitizes_secret_on_network_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection failed with Bearer sk-test-secret-key-999")

    provider = OpenAICompatibleProvider(_make_settings(), transport=httpx.MockTransport(handler))
    with pytest.raises(ProviderError) as exc_info:
        await provider.run_coding_agent("test", [], None)

    assert "sk-test-secret-key-999" not in str(exc_info.value)
    assert "[REDACTED]" in str(exc_info.value)
