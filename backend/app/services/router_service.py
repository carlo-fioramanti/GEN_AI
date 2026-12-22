"""Router deterministico configurabile per la selezione della strategia multi-agente.

Input:
- `issue_difficulty` (low|medium|high|unknown)
- `patch_analysis` (PatchAnalysisResult | None)
- `user_override` (auto|always|never)
- `force_verification` (bool)
- `verification_available` (bool)
- `policy` (RouterPolicyConfig)

Output:
- `strategy`: direct | debate_judge | debate_judge_verify
- `reason`: motivazione leggibile e non sensibile
- `signals`: dizionario trasparente dei segnali valutati
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.config import DEFAULT_ROUTER_POLICY
from app.models import RouterConfigRecord
from app.schemas import RouterPolicyConfig
from app.services.patch_analyzer import PatchAnalysisResult


@dataclass
class RoutingDecision:
    strategy: str  # direct | debate_judge | debate_judge_verify
    reason: str
    signals: Dict[str, Any] = field(default_factory=dict)
    user_override: str = "auto"
    verification_requested: bool = False
    verification_fallback: bool = False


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


def decide_route(
    issue_difficulty: str,
    patch_analysis: Optional[PatchAnalysisResult],
    user_override: str = "auto",
    force_verification: bool = False,
    verification_available: bool = False,
    policy: Optional[RouterPolicyConfig] = None,
) -> RoutingDecision:
    """Funzione deterministica pura per decidere tra direct, debate_judge e debate_judge_verify."""
    cfg = policy or RouterPolicyConfig(**DEFAULT_ROUTER_POLICY)
    difficulty = (issue_difficulty or "unknown").lower()
    override = (user_override or "auto").lower()

    has_patch = patch_analysis is not None and patch_analysis.status == "analyzed"
    patch_status = patch_analysis.status if patch_analysis is not None else "not_applicable"

    signals: Dict[str, Any] = {
        "issue_difficulty": difficulty,
        "patch_status": patch_status,
        "patch_features": patch_analysis.to_dict() if has_patch and patch_analysis else None,
        "verification_available": verification_available,
        "force_verification": force_verification,
        "user_override": override,
    }

    # 1. Override esplicito MAI -> risposta diretta dal Coding Agent, nessun dibattito né Judge
    if override == "never":
        return RoutingDecision(
            strategy="direct",
            reason="Modalità 'Mai' selezionata dall'utente: risposta diretta di Agente Code senza dibattito né Judge.",
            signals=signals,
            user_override=override,
        )

    # 2. Override esplicito SEMPRE -> forza dibattito (+ verifica solo se richiesta esplicitamente)
    if override == "always":
        if force_verification:
            if verification_available:
                return RoutingDecision(
                    strategy="debate_judge_verify",
                    reason="Modalità 'Sempre' con verifica aggiuntiva attiva: avvio dibattito multi-agente, verifica isolata e Judge.",
                    signals=signals,
                    user_override=override,
                    verification_requested=True,
                )
            return RoutingDecision(
                strategy="debate_judge_verify",
                reason="Modalità 'Sempre' con verifica richiesta, ma ambiente di verifica isolato non disponibile (verrà segnalato fallback trasparente).",
                signals=signals,
                user_override=override,
                verification_requested=True,
                verification_fallback=True,
            )
        return RoutingDecision(
            strategy="debate_judge",
            reason="Modalità 'Sempre' selezionata dall'utente: avvio dibattito tra revisori e valutazione dell'Agente Judge.",
            signals=signals,
            user_override=override,
        )

    # 3. Modalità AUTO — valutazione deterministica di difficoltà + segnali patch
    if patch_analysis is not None and patch_analysis.status == "malformed":
        return RoutingDecision(
            strategy="debate_judge",
            reason="Patch Analyzer ha rilevato un diff anomalo o malformato: percorso conservativo con dibattito e Judge.",
            signals=signals,
            user_override=override,
        )

    high_risk_reasons = []
    if difficulty == "high":
        high_risk_reasons.append("difficoltà stimata alta")
    if has_patch and patch_analysis and patch_analysis.critical_files_touched:
        patterns = ", ".join(patch_analysis.matched_sensitive_patterns)
        high_risk_reasons.append(f"modifica a file sensibili ({patterns})")
    if force_verification:
        high_risk_reasons.append("verifica aggiuntiva richiesta")

    if high_risk_reasons:
        joined = " e ".join(high_risk_reasons)
        if verification_available:
            return RoutingDecision(
                strategy="debate_judge_verify",
                reason=f"Alto rischio rilevato ({joined}): attivati dibattito multi-agente, verifica tecnica isolata e Judge.",
                signals=signals,
                user_override=override,
                verification_requested=True,
            )
        # Attiviamo comunque il ramo debate_judge_verify affinché il verification_tool emetta
        # esplicitamente `verification_result(status="unavailable")` e il fallback sia trasparente in chat!
        return RoutingDecision(
            strategy="debate_judge_verify",
            reason=(
                f"Alto rischio rilevato ({joined}): richiesta verifica aggiuntiva, "
                "ma sandbox di verifica non abilitata (fallback trasparente: verification_unavailable)."
            ),
            signals=signals,
            user_override=override,
            verification_requested=True,
            verification_fallback=True,
        )

    medium_reasons = []
    if difficulty == "medium":
        medium_reasons.append("difficoltà stimata media")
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

    if medium_reasons:
        suffix = (
            " (Patch Analyzer non applicabile: richiesta senza repository)."
            if patch_status == "not_applicable"
            else "."
        )
        return RoutingDecision(
            strategy="debate_judge",
            reason=f"Dibattito attivato ({'; '.join(medium_reasons)}){suffix}",
            signals=signals,
            user_override=override,
        )

    # Basso rischio e patch semplice (o richiesta generica semplice) -> diretto
    no_patch_note = (
        " Patch Analyzer non applicabile (richiesta senza repository)."
        if patch_status == "not_applicable"
        else ""
    )
    return RoutingDecision(
        strategy="direct",
        reason=f"Basso rischio rilevato (difficoltà {difficulty}, nessuna criticità strutturale): risposta diretta senza dibattito.{no_patch_note}",
        signals=signals,
        user_override=override,
    )
