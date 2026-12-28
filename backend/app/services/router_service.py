"""Router deterministico configurabile per la selezione della strategia multi-agente.

Supporta:
- Distinzione esplicita tra `configured_strategy` (A/B/C/D/E/verify_all),
  `requested_strategy` (ramo teorico), `strategy` (ramo effettivamente eseguibile)
  e `predicted_risk_level` (`low|medium|high|unknown`).
- Condizione C (`allow_verification=False` con `user_override="auto"`):
  usa esattamente le stesse decisioni di routing di D (`low->direct`, `medium/high->debate_judge`),
  ma disabilita intenzionalmente la verifica senza generare falsi fallback `verification_unavailable`.
- Condizione E (`condition_mode="simulate"`): seleziona `simulate_judge` senza dibattito.
- Distinzione tra router puramente a regole (`router_mode="rules"`), router LLM/ibrido
  (`router_mode="llm"` / `"hybrid_default"`) e controllo con router ideale (`router_mode="oracle"`).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.config import DEFAULT_ROUTER_POLICY
from app.models import RouterConfigRecord
from app.schemas import RouterPolicyConfig
from app.services.patch_analyzer import PatchAnalysisResult


RULE_HIGH_RISK_KEYWORDS = (
    "token",
    "scadut",
    "revok",
    "auth",
    "login",
    "password",
    "sicurezz",
    "security",
    "crypto",
    "hmac",
    "permess",
    "permission",
    "admin",
    "role",
    "sql injection",
    "delete",
    "drop table",
    "chmod",
    "sudo",
    "concorrenz",
    "race condition",
    "deadlock",
    "migraz",
    "payment",
    "billing",
    "secret",
)

RULE_MEDIUM_RISK_KEYWORDS = (
    "bfs",
    "dfs",
    "grafo",
    "graph",
    "cammino",
    "shortest path",
    "binary_search",
    "binary search",
    "ricerca binaria",
    "albero",
    "tree",
    "cache",
    "parser",
    "async",
    "refactor",
    "bug",
    "fix",
    "algoritm",
)


@dataclass
class RoutingDecision:
    strategy: str  # direct | debate_judge | debate_judge_verify | simulate_judge (eseguita davvero)
    requested_strategy: str  # direct | debate_judge | debate_judge_verify | simulate_judge (richiesta)
    reason: str
    signals: Dict[str, Any] = field(default_factory=dict)
    user_override: str = "auto"
    verification_requested: bool = False
    verification_fallback: bool = False
    fallback_reason: Optional[str] = None
    predicted_risk_level: str = "unknown"  # low | medium | high | unknown
    router_mode: str = "hybrid_default"
    is_oracle: bool = False


def get_router_policy(db: Session) -> RouterPolicyConfig:
    row = db.get(RouterConfigRecord, "default")
    if row is None:
        return RouterPolicyConfig(**DEFAULT_ROUTER_POLICY)
    try:
        data = json.loads(row.config_json)
        return RouterPolicyConfig(**data)
    except Exception:
        return RouterPolicyConfig(**DEFAULT_ROUTER_POLICY)


def save_router_policy(db: Session, policy: RouterPolicyConfig) -> RouterPolicyConfig:
    row = db.get(RouterConfigRecord, "default")
    encoded = json.dumps(policy.model_dump(), ensure_ascii=False)
    if row is None:
        row = RouterConfigRecord(id="default", config_json=encoded)
        db.add(row)
    else:
        row.config_json = encoded
    db.commit()
    return policy


def estimate_rules_risk(
    prompt: str,
    patch_analysis: Optional[PatchAnalysisResult],
    policy: Optional[RouterPolicyConfig] = None,
) -> Tuple[str, str, Dict[str, Any]]:
    """Router puramente a regole deterministiche (zero chiamate LLM, nessun accesso ad etichette oracolo).

    Valuta solo caratteristiche osservabili della richiesta e dell'eventuale patch.
    """
    cfg = policy or RouterPolicyConfig(**DEFAULT_ROUTER_POLICY)
    lower = (prompt or "").lower()
    has_patch = patch_analysis is not None and patch_analysis.status == "analyzed"

    matched_high = [kw for kw in RULE_HIGH_RISK_KEYWORDS if kw in lower]
    matched_medium = [kw for kw in RULE_MEDIUM_RISK_KEYWORDS if kw in lower]

    if has_patch and patch_analysis and patch_analysis.critical_files_touched:
        return (
            "high",
            f"Router a regole: patch tocca percorsi sensibili ({', '.join(patch_analysis.matched_sensitive_patterns)}).",
            {"matched_high_keywords": matched_high, "critical_files": patch_analysis.matched_sensitive_patterns},
        )
    if matched_high:
        return (
            "high",
            f"Router a regole: richiesta su dominio critico ({', '.join(matched_high[:4])}).",
            {"matched_high_keywords": matched_high[:6]},
        )
    if patch_analysis is not None and patch_analysis.status == "malformed":
        return (
            "medium",
            "Router a regole: unified diff malformato (escalation prudenziale a rischio medio).",
            {"patch_status": "malformed"},
        )
    if has_patch and patch_analysis and (
        patch_analysis.total_changed_lines >= cfg.large_diff_lines_threshold
        or patch_analysis.files_changed >= cfg.many_files_threshold
    ):
        return (
            "medium",
            f"Router a regole: patch estesa ({patch_analysis.files_changed} file, {patch_analysis.total_changed_lines} righe).",
            {
                "files_changed": patch_analysis.files_changed,
                "total_changed_lines": patch_analysis.total_changed_lines,
            },
        )
    if matched_medium:
        return (
            "medium",
            f"Router a regole: logica algoritmica o correzione strutturata ({', '.join(matched_medium[:4])}).",
            {"matched_medium_keywords": matched_medium[:6]},
        )
    return (
        "low",
        "Router a regole: task circoscritto privo di segnali critici di sicurezza o complessità strutturale.",
        {"matched_high_keywords": [], "matched_medium_keywords": []},
    )


def decide_route(
    issue_difficulty: str,
    patch_analysis: Optional[PatchAnalysisResult],
    user_override: str = "auto",
    force_verification: bool = False,
    verification_available: bool = False,
    policy: Optional[RouterPolicyConfig] = None,
    *,
    allow_verification: bool = True,
    router_mode: str = "hybrid_default",
    oracle_risk_level: Optional[str] = None,
    condition_mode: Optional[str] = None,
    frozen_risk_level: Optional[str] = None,
) -> RoutingDecision:
    """Funzione deterministica pura per decidere tra direct, debate_judge, debate_judge_verify e simulate_judge."""
    cfg = policy or RouterPolicyConfig(**DEFAULT_ROUTER_POLICY)
    difficulty = (issue_difficulty or "unknown").lower()
    override = (user_override or "auto").lower()
    is_oracle = router_mode == "oracle"

    has_patch = patch_analysis is not None and patch_analysis.status == "analyzed"
    patch_status = patch_analysis.status if patch_analysis is not None else "not_applicable"

    # Calcola il livello di rischio predetto in modo coerente per tutte le condizioni (A/B/C/D/E)
    if frozen_risk_level in {"low", "medium", "high", "unknown"}:
        predicted_risk = frozen_risk_level
    elif is_oracle:
        predicted_risk = oracle_risk_level if oracle_risk_level in {"low", "medium", "high"} else "unknown"
    elif difficulty == "high" or (has_patch and patch_analysis and patch_analysis.critical_files_touched):
        predicted_risk = "high"
    elif (
        difficulty == "medium"
        or (difficulty == "unknown" and cfg.escalate_unknown_difficulty)
        or (patch_analysis is not None and patch_analysis.status == "malformed")
        or (
            has_patch
            and patch_analysis
            and (
                patch_analysis.total_changed_lines >= cfg.large_diff_lines_threshold
                or patch_analysis.files_changed >= cfg.many_files_threshold
            )
        )
    ):
        predicted_risk = "medium"
    elif difficulty == "low":
        predicted_risk = "low"
    else:
        predicted_risk = "unknown"

    signals: Dict[str, Any] = {
        "issue_difficulty": difficulty,
        "predicted_risk_level": predicted_risk,
        "patch_status": patch_status,
        "patch_features": patch_analysis.to_dict() if has_patch and patch_analysis else None,
        "verification_available": verification_available,
        "allow_verification": allow_verification,
        "force_verification": force_verification,
        "user_override": override,
        "router_mode": router_mode,
        "is_oracle": is_oracle,
    }

    # 0. Condizione E — Simulazione delle conseguenze senza dibattito (baseline P4)
    if condition_mode == "simulate":
        return RoutingDecision(
            strategy="simulate_judge",
            requested_strategy="simulate_judge",
            reason="Condizione E (Simulazione P4): previsione delle conseguenze senza dibattito + decisione Judge.",
            signals=signals,
            user_override=override,
            predicted_risk_level=predicted_risk,
            router_mode=router_mode,
            is_oracle=is_oracle,
        )

    # 1. Override esplicito MAI (Condizione A) -> risposta diretta dal Coding Agent, nessun dibattito né Judge
    if override == "never":
        return RoutingDecision(
            strategy="direct",
            requested_strategy="direct",
            reason="Modalità 'Mai' selezionata dall'utente: risposta diretta di Agente Code senza dibattito né Judge.",
            signals=signals,
            user_override=override,
            predicted_risk_level=predicted_risk,
            router_mode=router_mode,
            is_oracle=is_oracle,
        )

    # 2. Override esplicito SEMPRE (Condizione B se force_verification=False; verify_all se force_verification=True)
    if override == "always":
        if force_verification and allow_verification:
            if verification_available:
                return RoutingDecision(
                    strategy="debate_judge_verify",
                    requested_strategy="debate_judge_verify",
                    reason="Modalità 'Sempre' con verifica aggiuntiva attiva: avvio dibattito multi-agente, verifica isolata e Judge.",
                    signals=signals,
                    user_override=override,
                    verification_requested=True,
                    predicted_risk_level=predicted_risk,
                    router_mode=router_mode,
                    is_oracle=is_oracle,
                )
            return RoutingDecision(
                strategy="debate_judge",
                requested_strategy="debate_judge_verify",
                reason=(
                    "Modalità 'Sempre' con verifica richiesta, ma ambiente di verifica isolato non disponibile: "
                    "esecuzione degradata in modo trasparente a dibattito + Judge (verification_unavailable)."
                ),
                signals=signals,
                user_override=override,
                verification_requested=True,
                verification_fallback=True,
                fallback_reason="verification_unavailable",
                predicted_risk_level=predicted_risk,
                router_mode=router_mode,
                is_oracle=is_oracle,
            )
        return RoutingDecision(
            strategy="debate_judge",
            requested_strategy="debate_judge",
            reason="Modalità 'Sempre' selezionata dall'utente: avvio dibattito tra revisori e valutazione dell'Agente Judge (senza verifica).",
            signals=signals,
            user_override=override,
            verification_requested=False,
            predicted_risk_level=predicted_risk,
            router_mode=router_mode,
            is_oracle=is_oracle,
        )

    # 3. Modalità AUTO — valutazione deterministica (Condizione C se allow_verification=False, D se True)
    if patch_analysis is not None and patch_analysis.status == "malformed" and not is_oracle and not frozen_risk_level:
        return RoutingDecision(
            strategy="debate_judge",
            requested_strategy="debate_judge",
            reason="Patch Analyzer ha rilevato un diff anomalo o malformato: percorso conservativo con dibattito e Judge.",
            signals=signals,
            user_override=override,
            predicted_risk_level="medium",
            router_mode=router_mode,
            is_oracle=is_oracle,
        )

    high_risk_reasons: List[str] = []
    if frozen_risk_level == "high":
        high_risk_reasons.append("livello di rischio congelato alto (protocollo appaiato)")
    elif is_oracle and oracle_risk_level == "high":
        high_risk_reasons.append("etichetta oracolo di rischio alto")
    else:
        if difficulty == "high":
            high_risk_reasons.append("difficoltà/rischio stimato alto")
        if has_patch and patch_analysis and patch_analysis.critical_files_touched:
            patterns = ", ".join(patch_analysis.matched_sensitive_patterns)
            high_risk_reasons.append(f"modifica a file sensibili ({patterns})")
    if force_verification and allow_verification:
        high_risk_reasons.append("verifica aggiuntiva richiesta")

    if high_risk_reasons:
        joined = " e ".join(high_risk_reasons)
        # Condizione C (adaptive_no_verify): stessa decisione di instradamento di D, MA senza verifica!
        if not allow_verification:
            return RoutingDecision(
                strategy="debate_judge",
                requested_strategy="debate_judge",
                reason=(
                    f"Alto rischio rilevato ({joined}): Condizione C (routing adattivo senza verifica) — "
                    "attivato dibattito multi-agente + Judge senza verifica."
                ),
                signals=signals,
                user_override=override,
                verification_requested=False,
                verification_fallback=False,
                fallback_reason=None,
                predicted_risk_level="high",
                router_mode=router_mode,
                is_oracle=is_oracle,
            )

        if verification_available:
            return RoutingDecision(
                strategy="debate_judge_verify",
                requested_strategy="debate_judge_verify",
                reason=f"Alto rischio rilevato ({joined}): attivati dibattito multi-agente, verifica tecnica isolata e Judge.",
                signals=signals,
                user_override=override,
                verification_requested=True,
                predicted_risk_level="high",
                router_mode=router_mode,
                is_oracle=is_oracle,
            )
        return RoutingDecision(
            strategy="debate_judge",
            requested_strategy="debate_judge_verify",
            reason=(
                f"Alto rischio rilevato ({joined}): richiesta verifica aggiuntiva, "
                "ma sandbox di verifica non abilitata — fallback trasparente a dibattito + Judge (verification_unavailable)."
            ),
            signals=signals,
            user_override=override,
            verification_requested=True,
            verification_fallback=True,
            fallback_reason="verification_unavailable",
            predicted_risk_level="high",
            router_mode=router_mode,
            is_oracle=is_oracle,
        )

    medium_reasons: List[str] = []
    if frozen_risk_level == "medium":
        medium_reasons.append("livello di rischio congelato medio (protocollo appaiato)")
    elif is_oracle and oracle_risk_level == "medium":
        medium_reasons.append("etichetta oracolo di rischio medio")
    elif not is_oracle and frozen_risk_level != "low":
        if difficulty == "medium":
            medium_reasons.append("difficoltà/rischio stimato medio")
        if difficulty == "unknown" and cfg.escalate_unknown_difficulty:
            medium_reasons.append("difficoltà non determinabile (percorso conservativo)")
        if has_patch and patch_analysis:
            if patch_analysis.total_changed_lines >= cfg.large_diff_lines_threshold:
                medium_reasons.append(
                    f"diff esteso ({patch_analysis.total_changed_lines} linee modificate >= {cfg.large_diff_lines_threshold})"
                )
            if patch_analysis.files_changed >= cfg.many_files_threshold:
                medium_reasons.append(
                    f"più file coinvolti ({patch_analysis.files_changed} >= {cfg.many_files_threshold})"
                )
            if (
                cfg.escalate_missing_tests_on_medium
                and difficulty == "medium"
                and not patch_analysis.test_files_touched
            ):
                medium_reasons.append("nessun file di test modificato nella patch")
    elif is_oracle and oracle_risk_level in {None, "unknown"} and cfg.escalate_unknown_difficulty:
        medium_reasons.append("etichetta oracolo non disponibile (percorso conservativo)")

    if medium_reasons:
        suffix = (
            " (Patch Analyzer non applicabile: richiesta senza repository)."
            if patch_status == "not_applicable"
            else "."
        )
        return RoutingDecision(
            strategy="debate_judge",
            requested_strategy="debate_judge",
            reason=f"Dibattito attivato ({'; '.join(medium_reasons)}){suffix}",
            signals=signals,
            user_override=override,
            predicted_risk_level="medium" if predicted_risk != "unknown" else "unknown",
            router_mode=router_mode,
            is_oracle=is_oracle,
        )

    no_patch_note = (
        " Patch Analyzer non applicabile (richiesta senza repository)."
        if patch_status == "not_applicable"
        else ""
    )
    return RoutingDecision(
        strategy="direct",
        requested_strategy="direct",
        reason=f"Basso rischio rilevato (livello {predicted_risk}, nessuna criticità strutturale): risposta diretta senza dibattito.{no_patch_note}",
        signals=signals,
        user_override=override,
        predicted_risk_level="low" if predicted_risk != "unknown" else "unknown",
        router_mode=router_mode,
        is_oracle=is_oracle,
    )
