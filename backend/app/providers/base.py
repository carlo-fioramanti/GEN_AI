"""Interfaccia astratta e tipi condivisi per i provider LLM di AgentDebate."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import AsyncIterator, Dict, List, Optional


class ProviderError(Exception):
    """Errore sanitizzato proveniente da un provider LLM."""

    def __init__(self, message: str, code: str = "provider_error", retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


@dataclass
class UsageStats:
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Optional[float] = None
    measurement_source: str = "mock"  # provider_reported|estimated|unavailable|mock

    def add(self, other: "UsageStats") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        if other.cost_usd is not None:
            self.cost_usd = round((self.cost_usd or 0.0) + other.cost_usd, 6)
        # Non sommare mai mock come provider_reported
        if self.measurement_source == "mock" and other.measurement_source != "mock":
            self.measurement_source = other.measurement_source
        elif self.measurement_source == "provider_reported" and other.measurement_source == "estimated":
            self.measurement_source = "estimated"


@dataclass
class RepoContext:
    project_id: str
    project_name: str
    files: Dict[str, str] = field(default_factory=dict)  # rel_path -> content


@dataclass
class CodingResult:
    public_message: str
    proposed_files: Dict[str, str] = field(default_factory=dict)  # rel_path -> new content
    notes: str = ""
    usage: UsageStats = field(default_factory=UsageStats)
    is_demo: bool = False


@dataclass
class DifficultyResult:
    difficulty: str  # low|medium|high|unknown
    reason: str
    score: Optional[float] = None
    usage: UsageStats = field(default_factory=UsageStats)
    is_demo: bool = False


@dataclass
class ReviewMessageResult:
    text: str
    tentative_verdict: str  # approve|changes_requested|uncertain
    key_points: List[str] = field(default_factory=list)
    usage: UsageStats = field(default_factory=UsageStats)
    is_demo: bool = False


@dataclass
class JudgeResult:
    verdict: str  # approved|changes_requested|uncertain
    summary: str
    issues: List[str] = field(default_factory=list)
    suggested_action: str = ""
    public_message: str = ""
    usage: UsageStats = field(default_factory=UsageStats)
    is_demo: bool = False


@dataclass
class SimulationResult:
    """Output della Condizione E (P4): simulazione delle conseguenze senza dibattito né esecuzione."""

    predicted_consequences: List[str] = field(default_factory=list)
    risk_assessment: str = "medium"  # low|medium|high
    potential_failures: List[str] = field(default_factory=list)
    recommended_decision: str = "uncertain"  # approved|changes_requested|uncertain
    public_message: str = ""
    usage: UsageStats = field(default_factory=UsageStats)
    is_demo: bool = False


@dataclass
class StreamChunk:
    delta: str
    done: bool = False
    usage: Optional[UsageStats] = None


class LLMProvider(ABC):
    """Contratto per tutti i provider LLM (Mock e Reali)."""

    name: str = "base"
    is_demo: bool = False

    @abstractmethod
    def model_for_role(self, role: str) -> str:
        """Restituisce il nome modello configurato per uno specifico ruolo."""

    @abstractmethod
    async def estimate_difficulty(
        self,
        prompt: str,
        repo_context: Optional[RepoContext],
    ) -> DifficultyResult:
        """Stima la difficoltà della richiesta (senza leggere la patch)."""

    @abstractmethod
    async def run_coding_agent(
        self,
        prompt: str,
        history: List[Dict[str, str]],
        repo_context: Optional[RepoContext],
        on_delta=None,
    ) -> CodingResult:
        """Genera la proposta del Coding Agent (con streaming opzionale via callback on_delta)."""

    @abstractmethod
    async def run_reviewer(
        self,
        reviewer_role: str,  # reviewer_a | reviewer_b
        prompt: str,
        coding_proposal: str,
        patch_diff: Optional[str],
        round_index: int,
        peer_messages: List[Dict[str, str]],
        on_delta=None,
    ) -> ReviewMessageResult:
        """Esegue un intervento pubblico di Agente Research (reviewer_a) o Agente Critic (reviewer_b)."""

    @abstractmethod
    async def run_judge(
        self,
        prompt: str,
        coding_proposal: str,
        patch_diff: Optional[str],
        debate_transcript: List[Dict[str, str]],
        verification_report: Optional[Dict[str, object]],
        on_delta=None,
    ) -> JudgeResult:
        """Produce il verdetto strutturato dell'Agente Judge."""

    @abstractmethod
    async def synthesize_final_response(
        self,
        prompt: str,
        coding_proposal: str,
        patch_available: bool,
        judge_result: JudgeResult,
        verification_report: Optional[Dict[str, object]],
        on_delta=None,
    ) -> tuple[str, UsageStats]:
        """Sintetizza la risposta finale coerente con il verdetto del Judge."""

    @abstractmethod
    async def simulate_consequences(
        self,
        prompt: str,
        coding_proposal: str,
        patch_diff: Optional[str],
        repo_context: Optional[RepoContext],
        on_delta=None,
    ) -> SimulationResult:
        """Condizione E (P4): predice conseguenze e possibili fallimenti senza dibattito né esecuzione."""

    @abstractmethod
    async def refine_coding_proposal(
        self,
        prompt: str,
        previous_proposal: str,
        previous_diff: Optional[str],
        judge_result: JudgeResult,
        repo_context: Optional[RepoContext],
        on_delta=None,
    ) -> CodingResult:
        """Produce una revisione v2 della proposta/patch recependo le criticità del Judge."""
