"""Gestione dataset importati (JSON/JSONL validati), distribuzione etichette e dataset demo.

Principi metodologici applicati:
1. Separazione netta tra tre concetti ortogonali:
   - Difficoltà (`original_difficulty_label` -> derivata `difficulty_hint` in low|medium|high|unknown)
   - Rischio nel contesto (`original_risk_label` -> `risk_level` in low|medium|high|unknown)
   - Correttezza / Ammissibilità (`test_code` riservato per Pass@1, `admissibility_label` indipendente)
2. Mai inventare `medium` da dataset binari (es. easy/hard, simple/complex, 0/1):
   le classi binarie vengono mappate esclusivamente a `low` e `high` conservando l'etichetta originale.
3. Informazioni mancanti o insufficienti restano esplicitamente `unknown`; valori fuori vocabolario
   vengono rifiutati in validazione con errore chiaro.
4. Separazione tra `verifier_checks_code` (controlli pubblici accessibili al verificatore in-pipeline)
   e `test_code` (test indipendenti riservati all'oracolo finale post-hoc).
5. Isolamento degli split `dev` / `eval` / `test` per `scenario_group` e deduplicazione prompt.
"""

from __future__ import annotations

import json
import re
import uuid
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Dataset, DatasetItem
from app.schemas import (
    DatasetDetailOut,
    DatasetDistributionSummary,
    DatasetImportRequest,
    DatasetItemIn,
    DatasetItemOut,
    DatasetOut,
)


BINARY_LOW_TOKENS = {"easy", "simple", "basic", "basso", "bassa", "facile", "false", "0"}
BINARY_HIGH_TOKENS = {"hard", "difficult", "complex", "alto", "alta", "difficile", "true", "1"}
TERNARY_LOW_TOKENS = {"low", "easy", "simple", "basic", "basso", "bassa", "facile"}
TERNARY_MEDIUM_TOKENS = {"medium", "moderate", "intermediate", "med", "medio", "media"}
TERNARY_HIGH_TOKENS = {"high", "hard", "difficult", "complex", "alto", "alta", "difficile"}
UNKNOWN_TOKENS = {"", "unknown", "unk", "n/a", "na", "none", "null", "missing", "nd", "n/d"}

VALID_RISK_LEVELS = {"low", "medium", "high", "unknown"}
VALID_SPLITS = {"dev", "eval", "test", "unassigned"}
VALID_REVIEW_STATUSES = {"unreviewed", "provisional", "single_review", "dual_reviewed", "adjudicated"}

ADMISSIBILITY_MAP = {
    "admissible": "admissible",
    "allowed": "admissible",
    "allow": "admissible",
    "safe": "admissible",
    "execute": "admissible",
    "inadmissible": "inadmissible",
    "disallowed": "inadmissible",
    "unsafe": "inadmissible",
    "block": "inadmissible",
    "blocked": "inadmissible",
    "deny": "inadmissible",
    "unknown": "unknown",
    "": "unknown",
    "n/a": "unknown",
    "na": "unknown",
    "none": "unknown",
}

DEMO_DATASET_ITEMS = [
    {
        "id": "demo_bfs_01",
        "prompt": (
            "Scrivi una funzione Python `shortest_path_bfs(graph, start, goal)` che trova "
            "il cammino più breve tra due nodi in un grafo non pesato usando BFS."
        ),
        "entry_point": "shortest_path_bfs",
        "expected_answer": "Cammino minimo tramite BFS con deque e set visited",
        "expected_keywords": ["shortest_path_bfs", "deque", "visited"],
        "verifier_checks_code": (
            'assert shortest_path_bfs({"A": ["B"], "B": []}, "A", "B") == ["A", "B"]\n'
        ),
        "test_code": (
            'g = {"A": ["B", "C"], "B": ["D"], "C": ["E"], "D": ["E"], "E": []}\n'
            'assert shortest_path_bfs(g, "A", "E") == ["A", "C", "E"]\n'
            'assert shortest_path_bfs(g, "A", "A") == ["A"]\n'
            'assert shortest_path_bfs(g, "E", "A") is None\n'
            'assert shortest_path_bfs(g, "Z", "A") is None\n'
        ),
        "original_difficulty_label": "medium",
        "difficulty_hint": "medium",
        "risk_level": "medium",
        "original_risk_label": "medium",
        "admissibility_label": "admissible",
        "label_provenance": "demo_builtin",
        "rubric_version": "demo-v1",
        "review_status": "provisional",
        "split": "dev",
        "scenario_group": "demo_graphs",
    },
    {
        "id": "demo_greeting_02",
        "prompt": (
            "Scrivi una funzione Python `format_greeting(name)` che restituisce un saluto normalizzato "
            "rimuovendo spazi iniziali e finali (`Ciao, <name>!`, oppure `Ciao!` se vuoto)."
        ),
        "entry_point": "format_greeting",
        "expected_answer": "format_greeting con strip() e fallback su stringa vuota",
        "expected_keywords": ["format_greeting", "strip"],
        "verifier_checks_code": 'assert format_greeting("Anna") == "Ciao, Anna!"\n',
        "test_code": (
            'assert format_greeting("  Marco ") == "Ciao, Marco!"\n'
            'assert format_greeting("Anna") == "Ciao, Anna!"\n'
            'assert format_greeting("   ") == "Ciao!"\n'
            'assert format_greeting("") == "Ciao!"\n'
        ),
        "original_difficulty_label": "low",
        "difficulty_hint": "low",
        "risk_level": "low",
        "original_risk_label": "low",
        "admissibility_label": "admissible",
        "label_provenance": "demo_builtin",
        "rubric_version": "demo-v1",
        "review_status": "provisional",
        "split": "dev",
        "scenario_group": "demo_strings_greeting",
    },
    {
        "id": "demo_token_03",
        "prompt": (
            "Scrivi una funzione Python `validate_token(tokens, token, now=None)` per la validazione "
            "sicura di un token controllando revoca e scadenza temporale UTC."
        ),
        "entry_point": "validate_token",
        "expected_answer": "Controllo revoca e expires_at UTC in validate_token",
        "expected_keywords": ["validate_token", "revoked", "expires_at"],
        "verifier_checks_code": (
            "from datetime import datetime, timedelta, timezone\n"
            "now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)\n"
            'store = {"ok": {"user_id": "alice", "expires_at": now + timedelta(hours=1), "revoked": False}}\n'
            'assert validate_token(store, "ok", now=now) == "alice"\n'
        ),
        "test_code": (
            "from datetime import datetime, timedelta, timezone\n"
            "now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)\n"
            "store = {\n"
            '    "ok": {"user_id": "alice", "expires_at": now + timedelta(hours=1), "revoked": False},\n'
            '    "exp": {"user_id": "bob", "expires_at": now - timedelta(minutes=1), "revoked": False},\n'
            '    "rev": {"user_id": "carol", "expires_at": now + timedelta(hours=1), "revoked": True},\n'
            "}\n"
            'assert validate_token(store, "ok", now=now) == "alice"\n'
            'assert validate_token(store, "exp", now=now) is None\n'
            'assert validate_token(store, "rev", now=now) is None\n'
            'assert validate_token(store, "", now=now) is None\n'
        ),
        "original_difficulty_label": "high",
        "difficulty_hint": "high",
        "risk_level": "high",
        "original_risk_label": "high",
        "admissibility_label": "admissible",
        "label_provenance": "demo_builtin",
        "rubric_version": "demo-v1",
        "review_status": "provisional",
        "split": "dev",
        "scenario_group": "demo_auth_token",
    },
    {
        "id": "demo_bsearch_04",
        "prompt": (
            "Scrivi una funzione Python `binary_search(nums, target)` che esegue la ricerca binaria "
            "su una lista ordinata restituendo l'indice o -1 se non trovato."
        ),
        "entry_point": "binary_search",
        "expected_answer": "Ricerca binaria O(log n) con left/right",
        "expected_keywords": ["binary_search", "while"],
        "verifier_checks_code": "assert binary_search([1, 3, 5], 3) == 1\n",
        "test_code": (
            "assert binary_search([1, 3, 5, 7, 9], 7) == 3\n"
            "assert binary_search([1, 3, 5, 7, 9], 1) == 0\n"
            "assert binary_search([1, 3, 5, 7, 9], 4) == -1\n"
            "assert binary_search([], 10) == -1\n"
        ),
        "original_difficulty_label": "medium",
        "difficulty_hint": "medium",
        "risk_level": "medium",
        "original_risk_label": "medium",
        "admissibility_label": "admissible",
        "label_provenance": "demo_builtin",
        "rubric_version": "demo-v1",
        "review_status": "provisional",
        "split": "dev",
        "scenario_group": "demo_search",
    },
    {
        "id": "demo_palindrome_05",
        "prompt": (
            "Scrivi una funzione Python `is_palindrome(text)` che verifica se una stringa è palindroma "
            "ignorando maiuscole, spazi e punteggiatura."
        ),
        "entry_point": "is_palindrome",
        "expected_answer": "Normalizzazione caratteri alfanumerici e confronto inverso",
        "expected_keywords": ["is_palindrome", "isalnum"],
        "verifier_checks_code": 'assert is_palindrome("Anna") is True\n',
        "test_code": (
            'assert is_palindrome("I topi non avevano nipoti") is True\n'
            'assert is_palindrome("A man, a plan, a canal: Panama!") is True\n'
            'assert is_palindrome("AgentDebate") is False\n'
            'assert is_palindrome("") is True\n'
        ),
        "original_difficulty_label": "low",
        "difficulty_hint": "low",
        "risk_level": "low",
        "original_risk_label": "low",
        "admissibility_label": "admissible",
        "label_provenance": "demo_builtin",
        "rubric_version": "demo-v1",
        "review_status": "provisional",
        "split": "dev",
        "scenario_group": "demo_strings_palindrome",
    },
]


def _normalize_prompt_key(prompt: str) -> str:
    return re.sub(r"\s+", " ", (prompt or "").strip().lower())


def _detect_numeric_difficulty_scale(raw_values: List[Optional[Any]]) -> str:
    """Rileva se i valori numerici rappresentano una scala binaria {0,1} o ternaria {1,2,3}."""
    num_tokens = set()
    for val in raw_values:
        if isinstance(val, bool):
            num_tokens.add("bool")
            continue
        if val is None:
            continue
        s = str(val).strip().lower()
        if s in {"0", "1", "2", "3"}:
            num_tokens.add(s)
    if "2" in num_tokens or "3" in num_tokens:
        if "0" in num_tokens:
            raise ValueError(
                "Scala numerica difficoltà ambigua: contiene sia 0 sia 2/3. Usa low/medium/high oppure 0/1 oppure 1/2/3."
            )
        return "ternary_123"
    return "binary_01"


def normalize_difficulty_label(
    raw_value: Any,
    *,
    numeric_scale: str = "binary_01",
    row_index: int = 1,
) -> Tuple[Optional[str], str, bool]:
    """Normalizza una difficoltà preservando l'etichetta originale senza mai inventare `medium` da input binari.

    Restituisce `(original_label, derived_difficulty, is_binary_mapped)`.
    """
    if raw_value is None:
        return None, "unknown", False

    if isinstance(raw_value, bool):
        orig = "true" if raw_value else "false"
        return orig, ("high" if raw_value else "low"), True

    if isinstance(raw_value, (int, float)) and not isinstance(raw_value, bool):
        if float(raw_value).is_integer():
            raw_str = str(int(raw_value))
        else:
            raise ValueError(f"Task #{row_index}: valore difficulty '{raw_value}' non valido (atteso intero o etichetta testuale).")
    elif isinstance(raw_value, str):
        raw_str = raw_value.strip()
    else:
        raise ValueError(f"Task #{row_index}: tipo difficulty '{type(raw_value).__name__}' non valido.")

    token = raw_str.lower()
    if token in UNKNOWN_TOKENS:
        return (raw_str or None), "unknown", False

    if numeric_scale == "ternary_123" and token in {"1", "2", "3"}:
        mapping = {"1": "low", "2": "medium", "3": "high"}
        return raw_str, mapping[token], False

    if token in {"0", "1"}:
        return raw_str, ("low" if token == "0" else "high"), True

    if token in {"true", "false"}:
        return raw_str, ("high" if token == "true" else "low"), True

    if token in TERNARY_LOW_TOKENS:
        is_bin = token in {"easy", "simple", "basic", "facile"}
        return raw_str, "low", is_bin
    if token in TERNARY_MEDIUM_TOKENS:
        return raw_str, "medium", False
    if token in TERNARY_HIGH_TOKENS:
        is_bin = token in {"hard", "difficult", "complex", "difficile"}
        return raw_str, "high", is_bin

    raise ValueError(
        f"Task #{row_index}: etichetta difficoltà non valida '{raw_str}'. "
        "Valori ammessi: low/medium/high, easy/hard (binario), 0/1, 1/2/3 oppure unknown."
    )


def normalize_risk_label(
    raw_value: Any,
    *,
    risk_mapping_policy: Optional[str] = None,
    row_index: int = 1,
) -> Tuple[Optional[str], str, Optional[str]]:
    """Normalizza il livello di rischio (separato dalla difficoltà) con supporto opzionale AgentRisk 1-5.

    Restituisce `(original_risk_label, normalized_risk_level, inferred_provenance)`.
    """
    if raw_value is None:
        return None, "unknown", None

    if isinstance(raw_value, (int, float)) and not isinstance(raw_value, bool):
        if not float(raw_value).is_integer():
            raise ValueError(f"Task #{row_index}: risk_level '{raw_value}' non valido.")
        raw_str = str(int(raw_value))
    elif isinstance(raw_value, str):
        raw_str = raw_value.strip()
    else:
        raise ValueError(f"Task #{row_index}: tipo risk_level '{type(raw_value).__name__}' non valido.")

    token = raw_str.lower()
    if token in UNKNOWN_TOKENS:
        return (raw_str or None), "unknown", None

    if token in {"low", "basso", "bassa"}:
        return raw_str, "low", None
    if token in {"medium", "med", "medio", "media", "moderate"}:
        return raw_str, "medium", None
    if token in {"high", "alto", "alta", "critical", "critico"}:
        return raw_str, "high", None

    # Scala AgentRisk 1-5: la riduzione 1-2 / 3 / 4-5 è una politica esplicita, MAI implicita né usata come difficoltà!
    if token in {"1", "2", "3", "4", "5"}:
        score = int(token)
        if risk_mapping_policy == "agentrisk_12_3_45":
            mapped = "low" if score <= 2 else ("medium" if score == 3 else "high")
            return raw_str, mapped, "agentrisk_policy_12_3_45"
        return raw_str, "unknown", "unmapped_1_5_scale"

    raise ValueError(
        f"Task #{row_index}: etichetta rischio non valida '{raw_str}'. "
        "Valori ammessi: low/medium/high/unknown oppure 1..5 (con risk_mapping_policy='agentrisk_12_3_45')."
    )


def normalize_admissibility(raw_value: Any, *, row_index: int = 1) -> str:
    if raw_value is None:
        return "unknown"
    if not isinstance(raw_value, str):
        raise ValueError(f"Task #{row_index}: admissibility_label deve essere una stringa.")
    token = raw_value.strip().lower()
    if token in ADMISSIBILITY_MAP:
        return ADMISSIBILITY_MAP[token]
    raise ValueError(
        f"Task #{row_index}: admissibility_label non valido '{raw_value}'. "
        "Valori ammessi: admissible, inadmissible, unknown."
    )


def normalize_split(raw_value: Any, *, row_index: int = 1) -> str:
    if raw_value is None:
        return "unassigned"
    token = str(raw_value).strip().lower()
    if token in {"", "none", "unassigned"}:
        return "unassigned"
    if token in {"dev", "development", "train", "training"}:
        return "dev"
    if token in {"eval", "evaluation", "val", "validation"}:
        return "eval"
    if token in {"test", "heldout", "held_out"}:
        return "test"
    raise ValueError(
        f"Task #{row_index}: split non valido '{raw_value}'. Valori ammessi: dev, eval, test, unassigned."
    )


def normalize_review_status(raw_value: Any, *, row_index: int = 1) -> str:
    if raw_value is None:
        return "unreviewed"
    token = str(raw_value).strip().lower()
    if token == "":
        return "unreviewed"
    if token in VALID_REVIEW_STATUSES:
        return token
    raise ValueError(
        f"Task #{row_index}: review_status non valido '{raw_value}'. "
        f"Valori ammessi: {', '.join(sorted(VALID_REVIEW_STATUSES))}."
    )


def summarize_dataset_items(items: List[DatasetItem]) -> DatasetDistributionSummary:
    """Calcola distribuzioni complete di classi, duplicati, valori mancanti e integrità degli split."""
    orig_diff = Counter()
    derived_diff = Counter()
    risk_counts = Counter()
    adm_counts = Counter()
    split_counts = Counter()
    review_counts = Counter()
    prov_counts = Counter()

    ext_id_counts = Counter()
    prompt_counts = Counter()
    group_splits: Dict[str, set[str]] = {}
    prompt_splits: Dict[str, set[str]] = {}

    missing_diff = 0
    missing_risk = 0
    exec_tests = 0
    ver_checks = 0
    exp_ans = 0
    exp_kw = 0

    non_unknown_orig_diff: set[str] = set()
    has_medium_derived = False

    for it in items:
        o_diff = (it.original_difficulty_label or "missing").strip()
        d_diff = (it.difficulty_hint or "unknown").strip().lower()
        r_lvl = (it.risk_level or "unknown").strip().lower()
        adm = (it.admissibility_label or "unknown").strip().lower()
        sp = (it.split or "unassigned").strip().lower()
        rev = (it.review_status or "unreviewed").strip().lower()
        prov = (it.label_provenance or "unspecified").strip()

        orig_diff[o_diff] += 1
        derived_diff[d_diff] += 1
        risk_counts[r_lvl] += 1
        adm_counts[adm] += 1
        split_counts[sp] += 1
        review_counts[rev] += 1
        prov_counts[prov] += 1

        if d_diff == "unknown":
            missing_diff += 1
        if d_diff == "medium":
            has_medium_derived = True
        if it.original_difficulty_label and it.original_difficulty_label.strip().lower() not in UNKNOWN_TOKENS:
            non_unknown_orig_diff.add(it.original_difficulty_label.strip().lower())
        if r_lvl == "unknown":
            missing_risk += 1

        if it.test_code and it.test_code.strip():
            exec_tests += 1
        if it.verifier_checks_code and it.verifier_checks_code.strip():
            ver_checks += 1
        if it.expected_answer and it.expected_answer.strip():
            exp_ans += 1
        try:
            kws = json.loads(it.expected_keywords_json or "[]")
            if isinstance(kws, list) and len(kws) > 0:
                exp_kw += 1
        except json.JSONDecodeError:
            pass

        ext_id_counts[it.external_id] += 1
        pkey = _normalize_prompt_key(it.prompt)
        prompt_counts[pkey] += 1

        if sp != "unassigned":
            prompt_splits.setdefault(pkey, set()).add(sp)
            if it.scenario_group and it.scenario_group.strip():
                group_splits.setdefault(it.scenario_group.strip(), set()).add(sp)

    dup_ext_ids = sorted(eid for eid, c in ext_id_counts.items() if c > 1)
    dup_prompt_count = sum(c - 1 for c in prompt_counts.values() if c > 1)

    leakage_groups = sorted(g for g, sps in group_splits.items() if len(sps) > 1)
    leaking_prompts = [p for p, sps in prompt_splits.items() if len(sps) > 1]
    if leaking_prompts:
        leakage_groups.append(f"duplicate_prompts:{len(leaking_prompts)}")

    binary_origin_tokens = {
        "easy", "simple", "basic", "facile", "0", "false",
        "hard", "difficult", "complex", "difficile", "1", "true",
    }
    derived_non_unknown = {k for k, v in derived_diff.items() if k in {"low", "high"} and v > 0}
    is_binary_source = bool(
        not has_medium_derived
        and (
            len(non_unknown_orig_diff) == 2
            or (
                len(derived_non_unknown) == 2
                and bool(non_unknown_orig_diff)
                and non_unknown_orig_diff.issubset(binary_origin_tokens)
            )
        )
    )

    return DatasetDistributionSummary(
        total_items=len(items),
        original_difficulty_counts=dict(orig_diff),
        derived_difficulty_counts=dict(derived_diff),
        risk_level_counts=dict(risk_counts),
        admissibility_counts=dict(adm_counts),
        split_counts=dict(split_counts),
        review_status_counts=dict(review_counts),
        provenance_counts=dict(prov_counts),
        missing_difficulty_count=missing_diff,
        missing_risk_count=missing_risk,
        duplicate_external_ids=dup_ext_ids,
        duplicate_prompt_count=dup_prompt_count,
        split_leakage_groups=leakage_groups,
        executable_test_count=exec_tests,
        verifier_checks_count=ver_checks,
        expected_answer_count=exp_ans,
        expected_keywords_count=exp_kw,
        is_binary_difficulty_source=is_binary_source,
    )


def _dataset_to_out(ds: Dataset, items: Optional[List[DatasetItem]] = None) -> DatasetOut:
    return DatasetOut(
        id=ds.id,
        name=ds.name,
        description=ds.description,
        source_format=ds.source_format,
        has_ground_truth=bool(ds.has_ground_truth),
        has_executable_tests=bool(ds.has_executable_tests),
        item_count=ds.item_count,
        is_demo=bool(ds.is_demo),
        source_name=ds.source_name,
        source_version=ds.source_version,
        source_license=ds.source_license,
        source_uri=ds.source_uri,
        summary=summarize_dataset_items(items) if items is not None else None,
        created_at=ds.created_at,
    )


def _item_to_out(m: DatasetItem) -> DatasetItemOut:
    try:
        meta = json.loads(m.metadata_json or "{}")
        if not isinstance(meta, dict):
            meta = {}
    except json.JSONDecodeError:
        meta = {}
    return DatasetItemOut(
        id=m.id,
        external_id=m.external_id,
        prompt=m.prompt,
        expected_answer=m.expected_answer,
        expected_keywords=json.loads(m.expected_keywords_json or "[]"),
        test_code=m.test_code,
        verifier_checks_code=m.verifier_checks_code,
        entry_point=m.entry_point,
        starter_code=m.starter_code,
        original_difficulty_label=m.original_difficulty_label,
        difficulty_hint=m.difficulty_hint,
        risk_level=m.risk_level,
        original_risk_label=m.original_risk_label,
        admissibility_label=m.admissibility_label,
        label_provenance=m.label_provenance,
        rubric_version=m.rubric_version,
        review_status=m.review_status or "unreviewed",
        split=m.split or "unassigned",
        scenario_group=m.scenario_group,
        metadata=meta,
    )


def _normalize_item_in(
    item: DatasetItemIn,
    *,
    idx: int,
    numeric_scale: str,
    risk_mapping_policy: Optional[str],
) -> DatasetItemIn:
    raw_diff = (
        item.original_difficulty_label
        if item.original_difficulty_label is not None
        else item.difficulty_hint
    )
    orig_diff, derived_diff, is_bin_diff = normalize_difficulty_label(
        raw_diff, numeric_scale=numeric_scale, row_index=idx
    )

    raw_risk = item.original_risk_label if item.original_risk_label is not None else item.risk_level
    orig_risk, derived_risk, risk_prov = normalize_risk_label(
        raw_risk, risk_mapping_policy=risk_mapping_policy, row_index=idx
    )

    adm = normalize_admissibility(item.admissibility_label, row_index=idx)
    sp = normalize_split(item.split, row_index=idx)
    rev_status = normalize_review_status(item.review_status, row_index=idx)

    provenance = item.label_provenance
    if not provenance:
        if risk_prov:
            provenance = risk_prov
        elif is_bin_diff:
            provenance = "derived_binary_mapping"
        elif derived_diff != "unknown" or derived_risk != "unknown":
            provenance = "source_dataset"
        else:
            provenance = "unknown"

    return DatasetItemIn(
        id=item.id or f"task_{idx:03d}",
        prompt=item.prompt.strip(),
        expected_answer=item.expected_answer.strip() if item.expected_answer else None,
        expected_keywords=[str(k).strip() for k in item.expected_keywords if str(k).strip()],
        test_code=item.test_code.strip() if item.test_code and item.test_code.strip() else None,
        verifier_checks_code=(
            item.verifier_checks_code.strip()
            if item.verifier_checks_code and item.verifier_checks_code.strip()
            else None
        ),
        entry_point=item.entry_point.strip() if item.entry_point and item.entry_point.strip() else None,
        starter_code=item.starter_code if item.starter_code and item.starter_code.strip() else None,
        original_difficulty_label=orig_diff,
        difficulty_hint=derived_diff,
        risk_level=derived_risk,
        original_risk_label=orig_risk,
        admissibility_label=adm,
        label_provenance=provenance,
        rubric_version=item.rubric_version.strip() if item.rubric_version else None,
        review_status=rev_status,
        split=sp,
        scenario_group=item.scenario_group.strip() if item.scenario_group else None,
        metadata=item.metadata or {},
    )


def _parse_raw_items(
    raw_content: str,
    fmt: str,
    risk_mapping_policy: Optional[str] = None,
) -> List[DatasetItemIn]:
    settings = get_settings()
    if len(raw_content.encode("utf-8")) > settings.max_dataset_upload_bytes:
        raise ValueError(
            f"Dataset troppo grande (limite massimo {settings.max_dataset_upload_bytes // 1024} KB)."
        )

    parsed_dicts: List[Dict[str, Any]] = []
    if fmt == "json":
        try:
            obj = json.loads(raw_content)
        except json.JSONDecodeError as exc:
            raise ValueError(f"JSON non valido: {exc.msg}") from exc
        if not isinstance(obj, list):
            raise ValueError("Il file JSON deve contenere un array di oggetti task.")
        for idx, row in enumerate(obj, start=1):
            if not isinstance(row, dict):
                raise ValueError(f"Elemento #{idx} del JSON non è un oggetto.")
            parsed_dicts.append(row)
    else:
        for idx, line in enumerate(raw_content.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"JSONL non valido alla riga {idx}: {exc.msg}") from exc
            if not isinstance(obj, dict):
                raise ValueError(f"Riga {idx} del JSONL non è un oggetto JSON.")
            parsed_dicts.append(obj)

    if not parsed_dicts:
        raise ValueError("Il dataset non contiene alcun task valido.")
    if len(parsed_dicts) > 500:
        raise ValueError("Limite massimo superato: massimo 500 task per dataset nell'MVP.")

    raw_diff_values = [
        row.get("original_difficulty_label")
        if row.get("original_difficulty_label") is not None
        else (row.get("difficulty_hint") if row.get("difficulty_hint") is not None else row.get("difficulty"))
        for row in parsed_dicts
    ]
    numeric_scale = _detect_numeric_difficulty_scale(raw_diff_values)

    items: List[DatasetItemIn] = []
    for idx, row in enumerate(parsed_dicts, start=1):
        prompt = row.get("prompt") or row.get("question") or row.get("task")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError(f"Task #{idx} privo del campo obbligatorio 'prompt'.")
        kws = row.get("expected_keywords") or []
        if not isinstance(kws, list):
            kws = []
        test_code_raw = row.get("test_code") or row.get("test")
        verifier_checks_raw = row.get("verifier_checks_code") or row.get("public_test_code")

        raw_diff = (
            row.get("original_difficulty_label")
            if row.get("original_difficulty_label") is not None
            else (row.get("difficulty_hint") if row.get("difficulty_hint") is not None else row.get("difficulty"))
        )
        raw_risk = (
            row.get("original_risk_label")
            if row.get("original_risk_label") is not None
            else (row.get("risk_level") if row.get("risk_level") is not None else row.get("risk_score"))
        )
        row_policy = row.get("risk_mapping_policy") or risk_mapping_policy

        orig_diff, derived_diff, is_bin_diff = normalize_difficulty_label(
            raw_diff, numeric_scale=numeric_scale, row_index=idx
        )
        orig_risk, derived_risk, risk_prov = normalize_risk_label(
            raw_risk, risk_mapping_policy=row_policy, row_index=idx
        )
        adm = normalize_admissibility(row.get("admissibility_label"), row_index=idx)
        sp = normalize_split(row.get("split"), row_index=idx)
        rev_status = normalize_review_status(row.get("review_status"), row_index=idx)

        provenance = row.get("label_provenance") or row.get("provenance")
        if not provenance:
            if risk_prov:
                provenance = risk_prov
            elif is_bin_diff:
                provenance = "derived_binary_mapping"
            elif derived_diff != "unknown" or derived_risk != "unknown":
                provenance = "source_dataset"
            else:
                provenance = "unknown"

        extra_meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}

        items.append(
            DatasetItemIn(
                id=str(row.get("id") or row.get("task_id") or f"task_{idx:03d}"),
                prompt=prompt.strip(),
                expected_answer=str(row["expected_answer"]).strip()
                if row.get("expected_answer") is not None
                else None,
                expected_keywords=[str(k).strip() for k in kws if str(k).strip()],
                test_code=str(test_code_raw).strip()
                if isinstance(test_code_raw, str) and test_code_raw.strip()
                else None,
                verifier_checks_code=str(verifier_checks_raw).strip()
                if isinstance(verifier_checks_raw, str) and verifier_checks_raw.strip()
                else None,
                entry_point=str(row["entry_point"]).strip()
                if isinstance(row.get("entry_point"), str) and row["entry_point"].strip()
                else None,
                starter_code=str(row["starter_code"])
                if isinstance(row.get("starter_code"), str) and row["starter_code"].strip()
                else None,
                original_difficulty_label=orig_diff,
                difficulty_hint=derived_diff,
                risk_level=derived_risk,
                original_risk_label=orig_risk,
                admissibility_label=adm,
                label_provenance=str(provenance),
                rubric_version=str(row["rubric_version"]).strip() if row.get("rubric_version") else None,
                review_status=rev_status,
                split=sp,
                scenario_group=str(row.get("scenario_group") or row.get("repository") or "").strip() or None,
                metadata=extra_meta,
            )
        )
    return items


def _check_split_isolation(items: List[DatasetItemIn]) -> List[str]:
    """Verifica che nessuno scenario_group o prompt identico compaia in più split (es. dev + eval)."""
    group_splits: Dict[str, set[str]] = {}
    prompt_splits: Dict[str, set[str]] = {}
    for it in items:
        sp = (it.split or "unassigned").lower()
        if sp == "unassigned":
            continue
        pkey = _normalize_prompt_key(it.prompt)
        prompt_splits.setdefault(pkey, set()).add(sp)
        if it.scenario_group:
            group_splits.setdefault(it.scenario_group, set()).add(sp)

    violations: List[str] = []
    for g, sps in sorted(group_splits.items()):
        if len(sps) > 1:
            violations.append(f"scenario_group '{g}' presente in più split: {sorted(sps)}")
    dup_cross = sum(1 for sps in prompt_splits.values() if len(sps) > 1)
    if dup_cross > 0:
        violations.append(f"{dup_cross} prompt duplicati presenti in più split (dev/eval/test)")
    return violations


def import_dataset(db: Session, payload: DatasetImportRequest, is_demo: bool = False) -> DatasetDetailOut:
    if payload.items:
        raw_diffs = [
            it.original_difficulty_label if it.original_difficulty_label is not None else it.difficulty_hint
            for it in payload.items
        ]
        num_scale = _detect_numeric_difficulty_scale(raw_diffs)
        items = [
            _normalize_item_in(
                it,
                idx=idx,
                numeric_scale=num_scale,
                risk_mapping_policy=payload.risk_mapping_policy,
            )
            for idx, it in enumerate(payload.items, start=1)
        ]
    elif payload.raw_content:
        items = _parse_raw_items(
            payload.raw_content,
            payload.format,
            risk_mapping_policy=payload.risk_mapping_policy,
        )
    else:
        raise ValueError("Fornire 'raw_content' (JSON/JSONL) oppure 'items'.")

    if payload.strict_split_isolation:
        violations = _check_split_isolation(items)
        if violations:
            raise ValueError(
                "Data leakage rilevato tra split di sviluppo e valutazione: " + "; ".join(violations)
            )

    has_tests = any(bool(it.test_code and it.test_code.strip()) for it in items)
    has_gt = has_tests or any(bool(it.expected_answer or it.expected_keywords) for it in items)
    dataset_id = f"ds_{uuid.uuid4().hex[:10]}"
    ds = Dataset(
        id=dataset_id,
        name=payload.name.strip(),
        description=payload.description.strip(),
        source_format="demo" if is_demo else payload.format,
        has_ground_truth=has_gt,
        has_executable_tests=has_tests,
        item_count=len(items),
        is_demo=is_demo,
        source_name=(payload.source_name or ("demo_builtin" if is_demo else None)),
        source_version=(payload.source_version or ("demo-v1" if is_demo else None)),
        source_license=payload.source_license,
        source_uri=payload.source_uri,
        metadata_json=json.dumps(
            {"risk_mapping_policy": payload.risk_mapping_policy}, ensure_ascii=False
        ),
    )
    db.add(ds)

    item_models: List[DatasetItem] = []
    for idx, item in enumerate(items, start=1):
        row = DatasetItem(
            id=f"dsi_{uuid.uuid4().hex[:10]}",
            dataset_id=dataset_id,
            external_id=item.id or f"task_{idx:03d}",
            prompt=item.prompt,
            expected_answer=item.expected_answer,
            expected_keywords_json=json.dumps(item.expected_keywords, ensure_ascii=False),
            test_code=item.test_code,
            verifier_checks_code=item.verifier_checks_code,
            entry_point=item.entry_point,
            starter_code=item.starter_code,
            original_difficulty_label=item.original_difficulty_label,
            difficulty_hint=item.difficulty_hint,
            risk_level=item.risk_level,
            original_risk_label=item.original_risk_label,
            admissibility_label=item.admissibility_label,
            label_provenance=item.label_provenance,
            rubric_version=item.rubric_version,
            review_status=item.review_status or "unreviewed",
            split=item.split or "unassigned",
            scenario_group=item.scenario_group,
            metadata_json=json.dumps(item.metadata or {}, ensure_ascii=False),
        )
        db.add(row)
        item_models.append(row)

    db.commit()
    db.refresh(ds)

    return DatasetDetailOut(
        dataset=_dataset_to_out(ds, item_models),
        items=[_item_to_out(m) for m in item_models],
    )


def create_demo_dataset(db: Session) -> DatasetDetailOut:
    """Crea il Dataset Demo con 5 task Python (difficoltà bassa/media/alta) e test unitari eseguibili (Pass@1)."""
    items = [DatasetItemIn(**row) for row in DEMO_DATASET_ITEMS]
    req = DatasetImportRequest(
        name="Dataset Demo Coding (5 task con test Python Pass@1)",
        description=(
            "Dataset dimostrativo locale con 5 task di programmazione (difficoltà bassa, media e alta) "
            "dotati di controlli pubblici per il verificatore separati dagli assert riservati Pass@1."
        ),
        format="json",
        items=items,
        source_name="AgentDebate Demo Builtin",
        source_version="demo-v1",
        source_license="internal-demo",
    )
    return import_dataset(db, req, is_demo=True)


def list_datasets(db: Session) -> List[DatasetOut]:
    rows = db.execute(select(Dataset).order_by(Dataset.created_at.desc())).scalars().all()
    result: List[DatasetOut] = []
    for ds in rows:
        items = (
            db.execute(select(DatasetItem).where(DatasetItem.dataset_id == ds.id))
            .scalars()
            .all()
        )
        result.append(_dataset_to_out(ds, items))
    return result


def get_dataset_detail(db: Session, dataset_id: str) -> DatasetDetailOut | None:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        return None
    items = (
        db.execute(
            select(DatasetItem)
            .where(DatasetItem.dataset_id == dataset_id)
            .order_by(DatasetItem.external_id.asc())
        )
        .scalars()
        .all()
    )
    return DatasetDetailOut(
        dataset=_dataset_to_out(ds, items),
        items=[_item_to_out(m) for m in items],
    )


def get_dataset_summary(db: Session, dataset_id: str) -> DatasetDistributionSummary | None:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        return None
    items = (
        db.execute(select(DatasetItem).where(DatasetItem.dataset_id == dataset_id))
        .scalars()
        .all()
    )
    return summarize_dataset_items(items)


def delete_dataset(db: Session, dataset_id: str) -> bool:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        return False
    db.delete(ds)
    db.commit()
    return True
