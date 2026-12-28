"""Configurazione applicativa server-side per AgentDebate.

Le chiavi API e i percorsi server-side restano strettamente sul backend
e non vengono mai esposti al browser o nei log degli eventi.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Impostazioni caricate da variabili d'ambiente / file .env."""

    model_config = SettingsConfigDict(
        env_file=(str(WORKSPACE_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development")
    app_name: str = Field(default="AgentDebate")
    app_version: str = Field(default="1.0.0")
    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")

    # Provider LLM: "mock" (offline/free default) oppure "openai_compatible"
    llm_provider: str = Field(default="mock")
    llm_api_key: str = Field(default="")
    llm_base_url: str = Field(default="https://api.openai.com/v1")
    llm_model: str = Field(default="gpt-4o-mini")

    # Override opzionali del modello per singolo agente
    llm_model_coding: str = Field(default="")
    llm_model_estimator: str = Field(default="")
    llm_model_research: str = Field(default="")
    llm_model_critic: str = Field(default="")
    llm_model_judge: str = Field(default="")
    llm_model_simulator: str = Field(default="")

    # Listino prezzi configurabile (USD per 1M token) per Gemini, Claude, OpenRouter, Ollama (0.0), ecc.
    llm_price_input_per_1m: Optional[float] = Field(default=None, ge=0.0)
    llm_price_output_per_1m: Optional[float] = Field(default=None, ge=0.0)

    # Persistenza SQLite
    database_url: str = Field(default="sqlite:///./data/agentdebate.db")

    # Repository allowlist
    allowed_repos_root: str = Field(default="../demo_repositories")
    max_repo_context_files: int = Field(default=12)
    max_repo_file_bytes: int = Field(default=32_768)

    # Limiti di esecuzione e sicurezza
    max_debate_rounds: int = Field(default=2, ge=1, le=5)
    max_run_tokens: int = Field(default=12_000, ge=500, le=200_000)
    max_run_duration_seconds: int = Field(default=180, ge=10, le=600)
    max_run_cost_usd: float = Field(default=1.0, ge=0.01, le=50.0)
    llm_call_timeout_seconds: int = Field(default=45, ge=5, le=180)
    max_dataset_upload_bytes: int = Field(default=1_048_576)
    max_experiment_batch_items: int = Field(default=50)

    # Verifica tecnica isolata (solo in workspace temporaneo copiato, mai sul repo sorgente)
    enable_sandbox_verification: bool = Field(default=False)
    sandbox_execution_mode: str = Field(default="local")  # local | docker
    sandbox_docker_image: str = Field(default="python:3.12-slim")
    verification_timeout_seconds: int = Field(default=25)

    # Delay simulato nel MockProvider (in secondi, 0 nei test per rapidità)
    mock_stream_delay_seconds: float = Field(default=0.08)

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def resolved_allowed_repos_root(self) -> Path:
        raw = Path(self.allowed_repos_root)
        if not raw.is_absolute():
            raw = (BACKEND_DIR / raw).resolve()
        return raw.resolve()

    @property
    def resolved_database_url(self) -> str:
        if self.database_url.startswith("sqlite:///./"):
            rel = self.database_url.removeprefix("sqlite:///./")
            db_path = (BACKEND_DIR / rel).resolve()
            db_path.parent.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{db_path.as_posix()}"
        return self.database_url

    @property
    def effective_provider(self) -> str:
        """Usa 'openai_compatible' solo se configurato e dotato di chiave o endpoint locale."""
        provider = self.llm_provider.strip().lower()
        if provider in {"openai", "openai_compatible", "real"}:
            # Consente endpoint locali compatibili OpenAI (es. Ollama/LM Studio) anche senza chiave
            is_local = any(
                host in self.llm_base_url.lower()
                for host in ("localhost", "127.0.0.1", "0.0.0.0")
            )
            if self.llm_api_key.strip() or is_local:
                return "openai_compatible"
        return "mock"

    def model_for_role(self, role: str) -> str:
        if self.effective_provider == "mock":
            return "mock-deterministic-v1"
        mapping = {
            "coding_agent": self.llm_model_coding,
            "difficulty_estimator": self.llm_model_estimator,
            "reviewer_a": self.llm_model_research,
            "reviewer_b": self.llm_model_critic,
            "judge": self.llm_model_judge,
            "simulator_agent": self.llm_model_simulator,
        }
        return (mapping.get(role) or self.llm_model).strip() or "gpt-4o-mini"


DEFAULT_ROUTER_POLICY = {
    "large_diff_lines_threshold": 40,
    "many_files_threshold": 3,
    "sensitive_path_patterns": [
        "auth",
        "login",
        "token",
        "security",
        "crypto",
        "payment",
        "billing",
        "permission",
        "middleware",
        "database",
    ],
    "escalate_unknown_difficulty": True,
    "escalate_missing_tests_on_medium": True,
    "enable_second_debate_round": True,
}


AGENT_DISPLAY_NAMES = {
    "coding_agent": "Agente Code",
    "reviewer_a": "Agente Research",
    "reviewer_b": "Agente Critic",
    "judge": "Agente Judge",
    "simulator_agent": "Agente Simulatore",
    "difficulty_estimator": "Difficulty Estimator",
    "patch_analyzer": "Patch Analyzer",
    "router": "Router",
    "verification_tool": "Verifica Tecnica",
    "assistant": "Risposta Finale",
    "system": "Sistema",
    "user": "Tu",
}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
