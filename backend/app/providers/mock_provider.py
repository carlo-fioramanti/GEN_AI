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
    UsageStats,
)


DeltaCallback = Optional[Callable[[str], Coroutine[object, object, None]]]


def _estimate_mock_tokens(text: str) -> int:
    return max(12, int(len(text.split()) * 1.45))


async def _stream_text(text: str, delay: float, on_delta: DeltaCallback) -> None:
    if on_delta is None:
        return
    # Spezza in blocchi leggibili per uno streaming fluido nella UI
    words = re.findall(r"\S+\s*", text)
    chunk_size = 5
    for idx in range(0, len(words), chunk_size):
        chunk = "".join(words[idx : idx + chunk_size])
        await on_delta(chunk)
        if delay > 0:
            await asyncio.sleep(delay)


class MockProvider(LLMProvider):
    """Provider offline riproducibile che copre tutti i rami della pipeline."""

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
        if any(k in p for k in ("token", "scadut", "sicurezz", "security", "crypto", "permess")):
            return "auth_token_high"
        if any(k in p for k in ("login", "autentic", "auth")):
            return "auth_login_medium"
        if any(k in p for k in ("bfs", "cammino più breve", "cammino piu breve", "grafo", "shortest path")):
            return "bfs_algorithm"
        if any(k in p for k in ("comment", "docstring", "typo", "rinomina", "saluto", "greeting")):
            return "simple_low"
        if any(k in p for k in ("quicksort", "ordinamento", "sort", "binary search", "ricerca binaria")):
            return "algo_medium"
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
        if scenario == "simple_low":
            diff, score, reason = (
                "low",
                0.22,
                "Richiesta circoscritta a documentazione o modifica locale a basso impatto.",
            )
        elif scenario in {"auth_token_high", "high_generic"}:
            diff, score, reason = (
                "high",
                0.86,
                "Intervento su area critica di sicurezza/validazione con casi limite sensibili.",
            )
        elif scenario == "bfs_algorithm":
            diff, score, reason = (
                "medium",
                0.62,
                "Richiede algoritmo su grafi con gestione corretta di nodi visitati, cicli e casi limite.",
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
            # Agente Research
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
                            else "Suggerisco di verificare anche il TTL impostato durante la creazione del token nel login."
                        )
                    )
                    verdict = "changes_requested"
                    points = ["Controllo scadenza/revoca coerente", "Verificare TTL positivo in login()"]
                else:
                    text = (
                        "L'impostazione proposta da Agente Code è chiara, leggibile e ben strutturata. "
                        "Consiglio di rendere espliciti i casi limite (input vuoti, nodi/chiavi assenti) "
                        "e documentare eventuali eccezioni sollevate."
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
                    points = ["Convergenza su BFS", "Possibile ottimizzazione memoria con parent map"]
                elif scenario in {"auth_token_high", "auth_login_medium"}:
                    text = (
                        "Convergo con le osservazioni di Agente Critic: prima di applicare la patch è prudente "
                        "correggere il TTL in `login()` e garantire copertura di test per token scaduti e revocati."
                    )
                    verdict = "changes_requested"
                    points = ["TTL in login() da correggere", "Copertura test casi edge necessaria"]
                else:
                    text = (
                        "Confermo la convergenza: la proposta risolve il task; integrare un test sui casi limite "
                        "garantisce robustezza prima dell'adozione."
                    )
                    verdict = "approve"
                    points = ["Convergenza raggiunta"]
        else:
            # reviewer_b -> Agente Critic
            if round_index == 1:
                if scenario == "bfs_algorithm":
                    text = (
                        "La proposta è corretta ed efficiente per grafi di dimensioni medie. "
                        "Due note tecniche: (1) se `start == goal` ma il nodo non è nel grafo, il controllo iniziale "
                        "`start not in graph` evita falsi positivi; (2) su grafi molto grandi, ricostruire il percorso "
                        "tramite mappa `parent` evita la copia delle liste ad ogni passo."
                    )
                    verdict = "approve"
                    points = ["Corretta gestione start assente", "Nota di ottimizzazione memoria parent map"]
                elif scenario in {"auth_token_high", "auth_login_medium"}:
                    text = (
                        "Criticità rilevata: anche con la correzione su `validate_token`, il metodo `login()` emette "
                        "un token già scaduto (`expires_at=datetime.now(timezone.utc)` senza `timedelta`). "
                        "Inoltre, nel confronto password in `verify_password` sarebbe preferibile `hmac.compare_digest` "
                        "per ridurre rischi di timing attack."
                    )
                    verdict = "changes_requested"
                    points = [
                        "login() imposta expires_at senza TTL positivo",
                        "Preferire hmac.compare_digest per confronti sensibili",
                    ]
                else:
                    text = (
                        "Ho verificato i potenziali rischi della proposta: il flusso principale è coerente, "
                        "ma manca la copertura esplicita di errori su input malformati e almeno un test automatico "
                        "che fissi il comportamento atteso."
                    )
                    verdict = "approve" if not has_patch else "changes_requested"
                    points = ["Validare input malformati", "Aggiungere test unitario"]
            else:
                if scenario == "bfs_algorithm":
                    text = (
                        "Confermo la convergenza: la soluzione proposta da Agente Code è pronta all'uso "
                        "e rispetta i requisiti del cammino minimo su grafo non pesato."
                    )
                    verdict = "approve"
                    points = ["Soluzione pronta"]
                elif scenario in {"auth_token_high", "auth_login_medium"}:
                    text = (
                        "Confermo la posizione: la patch su `validate_token` va nella direzione giusta ma "
                        "richiede l'aggiunta del TTL in `login()` e la verifica automatica dei test prima del merge."
                    )
                    verdict = "changes_requested"
                    points = ["Richiede fix TTL in login()"]
                else:
                    text = (
                        "Confermo: con l'aggiunta delle cautele sui casi limite segnalate, la proposta è solida."
                    )
                    verdict = "approve"
                    points = ["Proposta solida con cautele documentate"]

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
        elif scenario in {"auth_token_high", "auth_login_medium"}:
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
            issues = ["Aggiungere test automatici per coprire eventuali input limite."] if patch_diff else []
            action = "Rivedi il codice/diff proposto prima di applicarlo al tuo progetto."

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
            scenario = self._classify_scenario(prompt, None)
            if scenario == "bfs_algorithm":
                text = (
                    "Applica la **BFS** per esplorare il grafo per livelli e trovare il cammino più breve tra i due nodi:\n\n"
                    f"{coding_proposal}"
                    f"{ver_note}{patch_note}"
                )
            else:
                text = (
                    f"La revisione multi-agente ha **approvato** la proposta.\n\n"
                    f"{judge_result.summary}\n\n"
                    f"**Prossimo passo consigliato:** {judge_result.suggested_action}"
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
