"""Factory per il provider LLM attivo (MockProvider di default offline, RealProvider opzionale)."""

from __future__ import annotations

from app.config import Settings, get_settings
from app.providers.base import LLMProvider
from app.providers.mock_provider import MockProvider
from app.providers.real_provider import OpenAICompatibleProvider


def get_llm_provider(settings: Settings | None = None) -> LLMProvider:
    cfg = settings or get_settings()
    if cfg.effective_provider == "openai_compatible":
        return OpenAICompatibleProvider(cfg)
    return MockProvider(cfg)
