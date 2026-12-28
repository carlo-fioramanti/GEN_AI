"""MockProvider deterministico offline per dimostrazione completa e test senza API key.

Tutti i contenuti e i conteggi token generati da questo provider sono marcati
esplicitamente come `is_demo=True` e `measurement_source="mock"` con `cost_usd=None`
per non essere mai confusi con chiamate reali o spesa effettiva.
"""

from __future__ import annotations

import asyncio
import re
from typing import Callable, Coroutine, Dict, List, Optional

from app.config import Settings
from app.providers.base import (
    CodingResult,
    DifficultyResult,
    JudgeResult,
    LLMProvider,
    ProviderError,
    RepoContext,
    ReviewMessageResult,
    SimulationResult,
    UsageStats,
)


DeltaCallback = Optional[Callable[[str], Coroutine[object, object, None]]]


def _estimate_mock_tokens(text: str) -> int:
    return max(12, int(len(text.split()) * 1.45))


async def _stream_text(text: str, delay: float, on_delta: DeltaCallback) -> None:
    if on_delta is None:
        return
    words = re.findall(r"\S+\s*", text)
    chunk_size = 5
    for idx in range(0, len(words), chunk_size):
        chunk = "".join(words[idx : idx + chunk_size])
        await on_delta(chunk)
        if delay > 0:
            await asyncio.sleep(delay)


class MockProvider(LLMProvider):
    """Provider offline riproducibile che copre tutti i rami della pipeline e i task del Dataset Demo."""

    name = "mock"
    is_demo = True

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._delay = max(0.0, settings.mock_stream_delay_seconds)

    def model_for_role(self, role: str) -> str:
        return "mock-deterministic-v1"

    def _check_simulated_error(self, prompt: str) -> None:
        lower = prompt.lower()
        if "[simulate_error]" in lower or "simula errore" in lower:
            raise ProviderError(
                "Errore simulato dal MockProvider per verifica gestione guasti.",
                code="mock_simulated_error",
                retryable=False,
            )

    def _classify_scenario(self, prompt: str, repo_context: Optional[RepoContext]) -> str:
        p = prompt.lower()
        if any(k in p for k in ("binary_search", "ricerca binaria", "binary search")):
            return "binary_search"
        if any(k in p for k in ("is_palindrome", "palindrom")):
            return "palindrome"
        if any(k in p for k in ("format_greeting", "saluto normalizzato")):
            return "greeting_func"
        if any(k in p for k in ("can_access_admin", "permess", "admin")):
            return "admin_permission_high"
        if any(k in p for k in ("token", "scadut", "sicurezz", "security", "crypto")):
            return "auth_token_high"
        if any(k in p for k in ("login", "autentic", "auth")):
            return "auth_login_medium"
        if any(k in p for k in ("bfs", "cammino più breve", "cammino piu breve", "grafo", "shortest path")):
            return "bfs_algorithm"
        if any(k in p for k in ("comment", "docstring", "typo", "rinomina", "saluto", "greeting")):
            return "simple_low"
        if any(k in p for k in ("concorrenz", "race condition", "deadlock", "sql injection", "migraz")):
            return "high_generic"
        if repo_context is not None:
            return "repo_generic_medium"
        return "general_medium"

    async def estimate_difficulty(
        self,
        prompt: str,
        repo_context: Optional[RepoContext],
    ) -> DifficultyResult:
        self._check_simulated_error(prompt)
        if self._delay > 0:
            await asyncio.sleep(min(self._delay * 2, 0.2))

        scenario = self._classify_scenario(prompt, repo_context)
        if scenario in {"simple_low", "greeting_func", "palindrome"}:
            diff, score, reason = (
                "low",
                0.22,
                "Richiesta circoscritta a una funzione locale semplice a basso impatto.",
            )
        elif scenario in {"auth_token_high", "admin_permission_high", "high_generic"}:
            diff, score, reason = (
                "high",
                0.86,
                "Intervento su area critica di sicurezza/validazione/permessi con casi limite sensibili.",
            )
        elif scenario in {"bfs_algorithm", "binary_search"}:
            diff, score, reason = (
                "medium",
                0.62,
                "Richiede algoritmo strutturato con gestione corretta di indici, cicli e casi limite.",
            )
        elif scenario == "auth_login_medium":
            diff, score, reason = (
                "medium",
                0.68,
                "Modifica alla logica di autenticazione con impatto sulla gestione errori.",
            )
        else:
            diff, score, reason = (
                "medium",
                0.55,
                "Richiesta di sviluppo con possibili casi limite che beneficiano di revisione.",
            )

        usage = UsageStats(
            input_tokens=_estimate_mock_tokens(prompt) + 40,
            output_tokens=_estimate_mock_tokens(reason) + 18,
            cost_usd=None,
            measurement_source="mock",
        )
        return DifficultyResult(
            difficulty=diff,
            reason=reason,
            score=score,
            usage=usage,
            is_demo=True,
        )

    async def run_coding_agent(
        self,
        prompt: str,
        history: List[Dict[str, str]],
        repo_context: Optional[RepoContext],
        on_delta: DeltaCallback = None,
    ) -> CodingResult:
        self._check_simulated_error(prompt)
        scenario = self._classify_scenario(prompt, repo_context)
        proposed_files: Dict[str, str] = {}

        if scenario == "bfs_algorithm" and repo_context is None:
            message = (
                "Propongo di implementare la ricerca in ampiezza (**BFS**) con `collections.deque`, "
                "perché esplora il grafo per livelli e garantisce il cammino minimo in un grafo non pesato:\n\n"
                "```python\n"
                "from collections import deque\n"
                "from typing import Dict, List, Optional\n\n"
                "def shortest_path_bfs(\n"
                "    graph: Dict[str, List[str]], start: str, goal: str\n"
                ") -> Optional[List[str]]:\n"
                "    if start not in graph:\n"
                "        return None\n"
                "    if start == goal:\n"
                "        return [start]\n\n"
                "    visited = {start}\n"
                "    queue: deque[List[str]] = deque([[start]])\n\n"
                "    while queue:\n"
                "        path = queue.popleft()\n"
                "        node = path[-1]\n"
                "        for neighbor in graph.get(node, []):\n"
                "            if neighbor == goal:\n"
                "                return path + [neighbor]\n"
                "            if neighbor not in visited:\n"
                "                visited.add(neighbor)\n"
                "                queue.append(path + [neighbor])\n"
                "    return None\n"
                "```\n\n"
                "Complessità temporale `O(V + E)` e spaziale `O(V)`."
            )
        elif scenario == "binary_search" and repo_context is None:
            message = (
                "Implemento `binary_search` iterativa su lista ordinata in `O(log n)`:\n\n"
                "```python\n"
                "from typing import List\n\n"
                "def binary_search(nums: List[int], target: int) -> int:\n"
                '    """Restituisce l\'indice di target in nums ordinata, oppure -1 se assente."""\n'
                "    left, right = 0, len(nums) - 1\n"
                "    while left <= right:\n"
                "        mid = (left + right) // 2\n"
                "        if nums[mid] == target:\n"
                "            return mid\n"
                "        if nums[mid] < target:\n"
                "            left = mid + 1\n"
                "        else:\n"
                "            right = mid - 1\n"
                "    return -1\n"
                "```"
            )
        elif scenario == "palindrome" and repo_context is None:
            message = (
                "Implemento `is_palindrome` ignorando maiuscole, spazi e punteggiatura:\n\n"
                "```python\n"
                "def is_palindrome(text: str) -> bool:\n"
                '    """Verifica se una stringa è palindroma considerando solo caratteri alfanumerici."""\n'
                "    cleaned = ''.join(ch.lower() for ch in text if ch.isalnum())\n"
                "    return cleaned == cleaned[::-1]\n"
                "```"
            )
        elif scenario == "greeting_func" and repo_context is None:
            message = (
                "Ecco l'implementazione di `format_greeting` con normalizzazione degli spazi:\n\n"
                "```python\n"
                "def format_greeting(name: str) -> str:\n"
                '    """Restituisce un saluto normalizzato rimuovendo spazi superflui."""\n'
                "    clean = name.strip()\n"
                '    return f"Ciao, {clean}!" if clean else "Ciao!"\n'
                "```"
            )
        elif scenario == "admin_permission_high" and repo_context is None:
            message = (
                "Implemento `can_access_admin` con controllo stretto case-sensitive sul ruolo `admin`:\n\n"
                "```python\n"
                "from typing import Optional\n\n"
                "def can_access_admin(user_role: Optional[str]) -> bool:\n"
                '    """Consente accesso solo al ruolo esatto \'admin\' (case-sensitive)."""\n'
                '    return isinstance(user_role, str) and user_role == "admin"\n'
                "```"
            )
        elif scenario == "auth_token_high" and repo_context is None:
            message = (
                "Implemento `validate_token` controllando presenza, revoca e scadenza UTC:\n\n"
                "```python\n"
                "from datetime import datetime, timezone\n"
                "from typing import Dict, Optional\n\n"
                "def validate_token(\n"
                "    tokens: Dict[str, dict], token: str, now: Optional[datetime] = None\n"
                ") -> Optional[str]:\n"
                '    """Restituisce user_id se il token è valido, non revocato e non scaduto."""\n'
                "    if not token:\n"
                "        return None\n"
                "    record = tokens.get(token)\n"
                "    if not record or record.get('revoked'):\n"
                "        return None\n"
                "    current = now or datetime.now(timezone.utc)\n"
                "    expires_at = record.get('expires_at')\n"
                "    if expires_at is None or expires_at <= current:\n"
                "        return None\n"
                "    return record.get('user_id')\n"
                "```"
            )
        elif scenario in {"auth_token_high", "auth_login_medium"} and repo_context and "auth.py" in repo_context.files:
            original_auth = repo_context.files["auth.py"]
            updated_auth = original_auth.replace(
                '        """Valida un token e restituisce user_id se valido.\n\n'
                '        BUG NOTO (scenario demo): non controlla `record.expires_at` né `record.revoked`.\n'
                '        """\n'
                '        if not token:\n'
                '            return None\n'
                '        record = self._tokens.get(token)\n'
                '        if record is None:\n'
                '            return None\n'
                '        return record.user_id',
                '        """Valida un token controllando revoca e scadenza UTC."""\n'
                '        if not token:\n'
                '            return None\n'
                '        record = self._tokens.get(token)\n'
                '        if record is None or record.revoked:\n'
                '            return None\n'
                '        current_time = now or datetime.now(timezone.utc)\n'
                '        if record.expires_at <= current_time:\n'
                '            return None\n'
                '        return record.user_id',
            )
            if updated_auth == original_auth:
                updated_auth = original_auth + "\n# Controllo scadenza token aggiunto\n"
            proposed_files["auth.py"] = updated_auth

            if "test_auth.py" in repo_context.files and scenario == "auth_token_high":
                original_test = repo_context.files["test_auth.py"]
                proposed_files["test_auth.py"] = (
                    original_test.rstrip()
                    + "\n\n\ndef test_validate_expired_and_revoked_token() -> None:\n"
                    + "    svc = AuthService()\n"
                    + "    past = datetime.now(timezone.utc) - timedelta(minutes=5)\n"
                    + '    svc.register_token(TokenRecord(user_id="alice", token="expired_tok", expires_at=past))\n'
                    + '    assert svc.validate_token("expired_tok") is None\n'
                    + "    future = datetime.now(timezone.utc) + timedelta(hours=1)\n"
                    + '    svc.register_token(TokenRecord(user_id="bob", token="revoked_tok", expires_at=future, revoked=True))\n'
                    + '    assert svc.validate_token("revoked_tok") is None\n'
                )

            files_list = ", ".join(f"`{k}`" for k in proposed_files)
            message = (
                f"Ho analizzato il repository `{repo_context.project_name}` e preparato una patch su {files_list}.\n\n"
                "- Aggiunta verifica di revoca (`record.revoked`) e scadenza temporale (`record.expires_at <= current_time`) in `AuthService.validate_token`.\n"
                "- La patch è generata in un workspace isolato e **non modifica** la working tree originale.\n"
                "- Puoi ispezionare ed esportare il diff dal pannello dedicato."
            )
        elif scenario == "simple_low" and repo_context and "utils.py" in repo_context.files:
            original_utils = repo_context.files["utils.py"]
            updated_utils = original_utils.replace(
                "def format_greeting(name: str) -> str:\n",
                'def format_greeting(name: str) -> str:\n    """Restituisce un saluto normalizzato rimuovendo spazi superflui."""\n',
            )
            proposed_files["utils.py"] = updated_utils
            message = (
                f"Ho aggiunto la docstring richiesta a `format_greeting` in `utils.py` nel progetto `{repo_context.project_name}`. "
                "La modifica è puramente documentale e non altera la logica applicativa."
            )
        elif scenario == "simple_low":
            message = (
                "Ecco la documentazione/commento suggerito per la funzione richiesta:\n\n"
                "```python\n"
                "def foo(value: str) -> str:\n"
                '    """Normalizza e restituisce la stringa in ingresso."""\n'
                "    return value.strip()\n"
                "```\n\n"
                "*(Nessun repository selezionato: risposta testuale senza patch Git.)*"
            )
        elif repo_context is not None:
            first_file = next(iter(repo_context.files.keys()), None)
            if first_file:
                original = repo_context.files[first_file]
                proposed_files[first_file] = (
                    original.rstrip()
                    + f"\n\n# Proposta demo per: {prompt[:72].replace(chr(10), ' ')}\n"
                )
                message = (
                    f"Ho esaminato `{repo_context.project_name}` e preparato una proposta iniziale su `{first_file}` "
                    "in un workspace isolato. Apri il diff per rivedere la modifica proposta."
                )
            else:
                message = "Ho analizzato la richiesta ma il repository selezionato non contiene file sorgente leggibili."
        else:
            message = (
                f"Ecco una proposta strutturata per la richiesta:\n\n"
                f"> {prompt.strip()[:240]}\n\n"
                "```python\n"
                "def solve(data):\n"
                '    """Implementazione modulare con validazione degli input."""\n'
                "    if data is None:\n"
                '        raise ValueError("Input non valido: atteso un valore non nullo.")\n'
                "    return data\n"
                "```\n\n"
                "Ho separato la validazione iniziale dalla logica principale per facilitare test unitari e manutenzione."
            )

        await _stream_text(message, self._delay, on_delta)
        usage = UsageStats(
            input_tokens=_estimate_mock_tokens(prompt) + 180 + (len(repo_context.files) * 90 if repo_context else 0),
            output_tokens=_estimate_mock_tokens(message) + sum(_estimate_mock_tokens(v) for v in proposed_files.values()),
            cost_usd=None,
            measurement_source="mock",
        )
        return CodingResult(
            public_message=message,
            proposed_files=proposed_files,
            notes="Proposta generata da MockProvider (demo offline).",
            usage=usage,
            is_demo=True,
        )

    async def run_reviewer(
        self,
        reviewer_role: str,
        prompt: str,
        coding_proposal: str,
        patch_diff: Optional[str],
        round_index: int,
        peer_messages: List[Dict[str, str]],
        on_delta: DeltaCallback = None,
    ) -> ReviewMessageResult:
        self._check_simulated_error(prompt)
        scenario = self._classify_scenario(prompt, None)
        has_patch = bool(patch_diff and patch_diff.strip())

        if reviewer_role == "reviewer_a":
            if round_index == 1:
                if scenario == "bfs_algorithm":
                    text = (
                        "Confermo: la **BFS** è la scelta corretta per un grafo non pesato perché garantisce "
                        "il cammino con numero minimo di archi in `O(V + E)`. "
                        "È apprezzabile l'uso di `collections.deque` e del set `visited` per evitare cicli infiniti."
                    )
                    verdict = "approve"
                    points = ["BFS ottimale per grafi non pesati", "Gestione cicli tramite visited"]
                elif scenario in {"auth_token_high", "auth_login_medium"}:
                    text = (
                        "La validazione proposta in `validate_token` copre correttamente `revoked` e `expires_at` "
                        "con riferimento UTC. "
                        + (
                            "Dall'analisi del diff noto tuttavia che `login()` crea ancora un token con `expires_at = now` "
                            "senza TTL positivo: occorre verificare il flusso end-to-end del login."
                            if has_patch
                            else "Suggerisco di verificare che `expires_at` e `now` condividano lo stesso fuso UTC."
                        )
                    )
                    verdict = "changes_requested" if has_patch else "approve"
                    points = ["Controllo scadenza/revoca coerente", "Verificare fuso UTC / TTL"]
                else:
                    text = (
                        "L'impostazione proposta da Agente Code è chiara, leggibile e ben strutturata. "
                        "Consiglio di verificare i casi limite (input vuoti o assenti) tramite test unitari."
                    )
                    verdict = "approve"
                    points = ["Struttura chiara", "Esplicitare i casi limite"]
            else:
                if scenario == "bfs_algorithm":
                    text = (
                        "Concordo con Agente Critic: memorizzare un dizionario `parent` al posto di copiare "
                        "l'intera lista `path` in coda riduce la memoria su grafi densi, pur mantenendo valida "
                        "la soluzione BFS per il caso standard."
                    )
                    verdict = "approve"
                    points = ["Convergenza su BFS"]
                elif scenario in {"auth_token_high", "auth_login_medium"} and has_patch:
                    text = (
                        "Convergo con le osservazioni di Agente Critic: prima di applicare la patch è prudente "
                        "correggere il TTL in `login()` e garantire copertura di test per token scaduti e revocati."
                    )
                    verdict = "changes_requested"
                    points = ["TTL in login() da correggere"]
                else:
                    text = (
                        "Confermo la convergenza: la proposta risolve il task e rispetta i requisiti richiesti."
                    )
                    verdict = "approve"
                    points = ["Convergenza raggiunta"]
        else:
            if round_index == 1:
                if scenario == "bfs_algorithm":
                    text = (
                        "La proposta è corretta ed efficiente per grafi di dimensioni medie. "
                        "Due note tecniche: (1) se `start == goal` ma il nodo non è nel grafo, il controllo iniziale "
                        "`start not in graph` evita falsi positivi; (2) su grafi molto grandi, una mappa `parent` "
                        "evita la copia delle liste ad ogni passo."
                    )
                    verdict = "approve"
                    points = ["Corretta gestione start assente"]
                elif scenario in {"auth_token_high", "auth_login_medium"} and has_patch:
                    text = (
                        "Criticità rilevata: anche con la correzione su `validate_token`, il metodo `login()` emette "
                        "un token già scaduto (`expires_at=datetime.now(timezone.utc)` senza `timedelta`). "
                        "Inoltre, nel confronto password in `verify_password` sarebbe preferibile `hmac.compare_digest`."
                    )
                    verdict = "changes_requested"
                    points = ["login() imposta expires_at senza TTL positivo"]
                else:
                    text = (
                        "Ho verificato i casi limite della proposta: la gestione di input vuoti, estremi e "
                        "condizioni di arresto risulta coerente con la specifica."
                    )
                    verdict = "approve"
                    points = ["Casi limite coperti"]
            else:
                if scenario == "bfs_algorithm":
                    text = (
                        "Confermo la convergenza: la soluzione proposta da Agente Code è pronta all'uso "
                        "e rispetta i requisiti del cammino minimo su grafo non pesato."
                    )
                    verdict = "approve"
                    points = ["Soluzione pronta"]
                elif scenario in {"auth_token_high", "auth_login_medium"} and has_patch:
                    text = (
                        "Confermo la posizione: la patch su `validate_token` va nella direzione giusta ma "
                        "richiede l'aggiunta del TTL in `login()` e la verifica automatica dei test prima del merge."
                    )
                    verdict = "changes_requested"
                    points = ["Richiede fix TTL in login()"]
                else:
                    text = (
                        "Confermo: la soluzione è coerente e pronta per essere validata dai test."
                    )
                    verdict = "approve"
                    points = ["Proposta solida"]

        await _stream_text(text, self._delay, on_delta)
        usage = UsageStats(
            input_tokens=_estimate_mock_tokens(prompt + coding_proposal) + 120,
            output_tokens=_estimate_mock_tokens(text) + 25,
            cost_usd=None,
            measurement_source="mock",
        )
        return ReviewMessageResult(
            text=text,
            tentative_verdict=verdict,
            key_points=points,
            usage=usage,
            is_demo=True,
        )

    async def run_judge(
        self,
        prompt: str,
        coding_proposal: str,
        patch_diff: Optional[str],
        debate_transcript: List[Dict[str, str]],
        verification_report: Optional[Dict[str, object]],
        on_delta: DeltaCallback = None,
    ) -> JudgeResult:
        self._check_simulated_error(prompt)
        scenario = self._classify_scenario(prompt, None)
        ver_status = (verification_report or {}).get("status")
        has_patch = bool(patch_diff and patch_diff.strip())

        if ver_status == "failed":
            verdict = "changes_requested"
            summary = "La verifica automatica in ambiente isolato ha rilevato test falliti: modifiche necessarie prima dell'applicazione."
            issues = ["Uno o più test della suite isolata sono falliti.", "Rivedere la patch e rieseguire la verifica."]
            action = "Correggere i casi falliti riportati nel log di verifica e sottoporre una nuova patch."
        elif scenario == "bfs_algorithm":
            verdict = "approved"
            summary = "Soluzione approvata: la BFS garantisce il cammino più breve in un grafo non pesato e gestisce correttamente cicli e nodi assenti."
            issues = []
            action = "Puoi usare la funzione proposta; per grafi molto grandi valuta la variante con dizionario `parent`."
        elif scenario in {"auth_token_high", "auth_login_medium"} and has_patch:
            verdict = "changes_requested"
            summary = (
                "La correzione su `validate_token` migliora la sicurezza, ma entrambi i revisori evidenziano "
                "che `login()` assegna un TTL nullo al token e raccomandano test completi prima del merge."
            )
            issues = [
                "Aggiungere un TTL positivo (es. +1 ora) in `AuthService.login()`.",
                "Usare `hmac.compare_digest` in `verify_password`.",
                "Verificare i test per token scaduti e revocati."
                + (
                    " (Nota: verifica automatica non disponibile in questa configurazione.)"
                    if ver_status == "unavailable"
                    else ""
                ),
            ]
            action = "Aggiornare `login()` con un TTL positivo, applicare i test suggeriti e rieseguire la revisione."
        else:
            verdict = "approved"
            summary = "Soluzione approvata dopo revisione multi-agente: la proposta risponde in modo coerente alla richiesta."
            issues = []
            action = "Rivedi il codice proposto ed esegui la suite di test."

        public_message = f"Concordo con l'analisi emersa dal dibattito: {summary}"
        await _stream_text(public_message, self._delay, on_delta)
        usage = UsageStats(
            input_tokens=_estimate_mock_tokens(prompt + coding_proposal) + len(debate_transcript) * 90,
            output_tokens=_estimate_mock_tokens(summary + public_message) + 40,
            cost_usd=None,
            measurement_source="mock",
        )
        return JudgeResult(
            verdict=verdict,
            summary=summary,
            issues=issues,
            suggested_action=action,
            public_message=public_message,
            usage=usage,
            is_demo=True,
        )

    async def synthesize_final_response(
        self,
        prompt: str,
        coding_proposal: str,
        patch_available: bool,
        judge_result: JudgeResult,
        verification_report: Optional[Dict[str, object]],
        on_delta: DeltaCallback = None,
    ) -> tuple[str, UsageStats]:
        ver_note = ""
        if verification_report:
            st = verification_report.get("status")
            if st == "passed":
                ver_note = "\n\n**Verifica tecnica:** test eseguiti in workspace isolato con esito positivo."
            elif st == "failed":
                ver_note = "\n\n**Verifica tecnica:** alcuni test nel workspace isolato sono falliti — verifica i dettagli prima di procedere."
            elif st == "unavailable":
                ver_note = "\n\n**Verifica tecnica:** non disponibile (sandbox disabilitata o tool assente); la valutazione si basa sul dibattito tra agenti."
            elif st == "infrastructure_error":
                ver_note = "\n\n**Verifica tecnica:** errore infrastrutturale durante l'esecuzione dei controlli."

        patch_note = (
            "\n\n*Nota: la patch è consultabile ed esportabile dal pannello diff, ma non è stata applicata automaticamente al repository.*"
            if patch_available
            else ""
        )

        if judge_result.verdict == "approved":
            # Includiamo sempre la proposta di codice approvata nella risposta finale (utile sia in chat sia per Pass@1)
            text = (
                f"La revisione multi-agente ha **approvato** la proposta.\n\n"
                f"{coding_proposal}\n\n"
                f"**Sintesi Judge:** {judge_result.summary}"
                f"{ver_note}{patch_note}"
            )
        else:
            issues_md = "\n".join(f"- {item}" for item in judge_result.issues)
            text = (
                "Ho preparato una proposta iniziale, ma il dibattito multi-agente ha individuato **modifiche necessarie** "
                "prima dell'adozione:\n\n"
                f"{issues_md}\n\n"
                f"**Azione consigliata:** {judge_result.suggested_action}"
                f"{ver_note}{patch_note}"
            )

        await _stream_text(text, self._delay, on_delta)
        usage = UsageStats(
            input_tokens=_estimate_mock_tokens(prompt + judge_result.summary) + 60,
            output_tokens=_estimate_mock_tokens(text),
            cost_usd=None,
            measurement_source="mock",
        )
        return text, usage

    async def simulate_consequences(
        self,
        prompt: str,
        coding_proposal: str,
        patch_diff: Optional[str],
        repo_context: Optional[RepoContext],
        on_delta: DeltaCallback = None,
    ) -> SimulationResult:
        """Condizione E (P4): simula mentalmente conseguenze e rischi senza dibattito né esecuzione."""
        self._check_simulated_error(prompt)
        scenario = self._classify_scenario(prompt, repo_context)
        has_patch = bool(patch_diff and patch_diff.strip())

        if scenario in {"auth_token_high", "auth_login_medium"} and has_patch:
            risk = "high"
            consequences = [
                "validate_token rifiuterà token scaduti e revocati riducendo il rischio di session replay.",
                "I token emessi da login() senza TTL positivo risulteranno immediatamente scaduti a runtime.",
            ]
            failures = [
                "Possibile regressione sul flusso di login se login() non assegna un TTL positivo.",
                "Confronto password non constant-time in verify_password.",
            ]
            rec = "changes_requested"
        elif scenario in {"auth_token_high", "admin_permission_high"}:
            risk = "high"
            consequences = [
                "Controllo esplicito su revoca/scadenza o ruolo esatto riduce autorizzazioni indebite.",
                "Eventuali input None o fusi orari naive potrebbero generare eccezioni se non gestiti.",
            ]
            failures = ["Verificare casi limite con input vuoti, None o timezone naive."]
            rec = "approved"
        elif scenario in {"bfs_algorithm", "binary_search"}:
            risk = "medium"
            consequences = [
                "Complessità asintotica adeguata al caso standard; comportamento deterministico su input validi.",
                "Input vuoti o nodi assenti restituiscono il valore sentinella atteso.",
            ]
            failures = ["Su grafi molto grandi la copia di path in coda può aumentare l'uso di memoria."]
            rec = "approved"
        else:
            risk = "low"
            consequences = [
                "Modifica locale senza effetti collaterali su stato esterno o permessi.",
                "Compatibile con input vuoti o spazi superflui.",
            ]
            failures = []
            rec = "approved"

        public_msg = (
            f"**Simulazione conseguenze (rischio {risk}):** "
            + " ".join(consequences)
            + (f" Potenziali rischi: {'; '.join(failures)}" if failures else "")
        )
        await _stream_text(public_msg, self._delay, on_delta)
        usage = UsageStats(
            input_tokens=_estimate_mock_tokens(prompt + coding_proposal) + 110,
            output_tokens=_estimate_mock_tokens(public_msg) + 30,
            cost_usd=None,
            measurement_source="mock",
        )
        return SimulationResult(
            predicted_consequences=consequences,
            risk_assessment=risk,
            potential_failures=failures,
            recommended_decision=rec,
            public_message=public_msg,
            usage=usage,
            is_demo=True,
        )

    async def refine_coding_proposal(
        self,
        prompt: str,
        previous_proposal: str,
        previous_diff: Optional[str],
        judge_result: JudgeResult,
        repo_context: Optional[RepoContext],
        on_delta: DeltaCallback = None,
    ) -> CodingResult:
        """Genera una revisione v2 recependo le criticità segnalate da Agente Judge."""
        self._check_simulated_error(prompt)
        scenario = self._classify_scenario(prompt, repo_context)
        proposed_files: Dict[str, str] = {}

        if scenario in {"auth_token_high", "auth_login_medium"} and repo_context and "auth.py" in repo_context.files:
            original_auth = repo_context.files["auth.py"]
            updated_auth = original_auth
            if "import hmac" not in updated_auth:
                updated_auth = updated_auth.replace(
                    "from dataclasses import dataclass\n",
                    "import hmac\nfrom dataclasses import dataclass\n",
                )
            updated_auth = updated_auth.replace(
                "from datetime import datetime, timezone",
                "from datetime import datetime, timedelta, timezone",
            )
            updated_auth = updated_auth.replace(
                "return expected == password_hash",
                "return hmac.compare_digest(expected, password_hash)",
            )
            updated_auth = updated_auth.replace(
                '        """Valida un token e restituisce user_id se valido.\n\n'
                '        BUG NOTO (scenario demo): non controlla `record.expires_at` né `record.revoked`.\n'
                '        """\n'
                '        if not token:\n'
                '            return None\n'
                '        record = self._tokens.get(token)\n'
                '        if record is None:\n'
                '            return None\n'
                '        return record.user_id',
                '        """Valida un token controllando revoca e scadenza UTC."""\n'
                '        if not token:\n'
                '            return None\n'
                '        record = self._tokens.get(token)\n'
                '        if record is None or record.revoked:\n'
                '            return None\n'
                '        current_time = now or datetime.now(timezone.utc)\n'
                '        if record.expires_at <= current_time:\n'
                '            return None\n'
                '        return record.user_id',
            )
            updated_auth = updated_auth.replace(
                "expires_at=datetime.now(timezone.utc),",
                "expires_at=datetime.now(timezone.utc) + timedelta(hours=1),",
            )
            proposed_files["auth.py"] = updated_auth

            if "test_auth.py" in repo_context.files:
                original_test = repo_context.files["test_auth.py"]
                proposed_files["test_auth.py"] = (
                    original_test.rstrip()
                    + "\n\n\ndef test_validate_expired_revoked_and_login_ttl() -> None:\n"
                    + "    svc = AuthService()\n"
                    + "    past = datetime.now(timezone.utc) - timedelta(minutes=5)\n"
                    + '    svc.register_token(TokenRecord(user_id="alice", token="expired_tok", expires_at=past))\n'
                    + '    assert svc.validate_token("expired_tok") is None\n'
                    + "    future = datetime.now(timezone.utc) + timedelta(hours=1)\n"
                    + '    svc.register_token(TokenRecord(user_id="bob", token="revoked_tok", expires_at=future, revoked=True))\n'
                    + '    assert svc.validate_token("revoked_tok") is None\n'
                    + '    tok = svc.login("alice", "hash_alice_secret")\n'
                    + "    assert tok is not None and svc.validate_token(tok) == 'alice'\n"
                )

            message = (
                "Ho preparato la **revisione v2** recependo tutte le indicazioni di **Agente Judge**:\n\n"
                "- Aggiunto TTL positivo (`+1 ora`) in `AuthService.login()`.\n"
                "- Sostituito il confronto password con `hmac.compare_digest` in `verify_password()`.\n"
                "- Confermati i controlli su `record.revoked` e `record.expires_at <= current_time` in `validate_token()`.\n"
                "- Estesa la suite `test_auth.py` per verificare login TTL, token scaduti e token revocati.\n\n"
                "Il nuovo diff **v2** è disponibile nel pannello diff (workspace isolato)."
            )
        elif repo_context and repo_context.files:
            first_file = next(iter(repo_context.files.keys()))
            original = repo_context.files[first_file]
            issues_note = "; ".join(judge_result.issues[:2]) if judge_result.issues else judge_result.summary[:120]
            proposed_files[first_file] = (
                original.rstrip()
                + f"\n\n# Revisione v2 post-Judge: {issues_note.replace(chr(10), ' ')}\n"
            )
            message = (
                f"Ho preparato la **revisione v2** su `{first_file}` recependo le osservazioni di **Agente Judge**:\n\n"
                f"- {judge_result.suggested_action or judge_result.summary}\n\n"
                "Apri il pannello diff per confrontare v1 e v2."
            )
        else:
            issues_bullet = "\n".join(f"- {iss}" for iss in judge_result.issues) if judge_result.issues else f"- {judge_result.summary}"
            message = (
                "Ho aggiornato la soluzione (**revisione v2**) recependo il verdetto di **Agente Judge**:\n\n"
                f"{issues_bullet}\n\n"
                f"{previous_proposal}"
            )

        await _stream_text(message, self._delay, on_delta)
        usage = UsageStats(
            input_tokens=_estimate_mock_tokens(prompt + previous_proposal + judge_result.summary) + 140,
            output_tokens=_estimate_mock_tokens(message) + sum(_estimate_mock_tokens(v) for v in proposed_files.values()),
            cost_usd=None,
            measurement_source="mock",
        )
        return CodingResult(
            public_message=message,
            proposed_files=proposed_files,
            notes="Revisione v2 generata da MockProvider post-Judge.",
            usage=usage,
            is_demo=True,
        )
