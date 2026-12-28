"""Provider LLM reale (OpenAI-compatible REST + SSE streaming).

Caratteristiche di sicurezza e operatività:
- API key letta SOLO da Settings server-side (.env), mai esposta al client né nei messaggi di errore.
- Timeout configurabile per chiamata e retry limitato su HTTP 429 / errori transitori.
- Parsing difensivo per output JSON strutturati (Difficulty Estimator, Judge, Proposed Files).
- Conteggio token reale (`provider_reported`) con fallback trasparente a `estimated` se il server non li riporta.
- Calcolo costo USD solo per modelli con listino noto (altrimenti `cost_usd=None`, mai inventato).
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Callable, Coroutine, Dict, List, Optional, Tuple

import httpx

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

# Prezzi indicativi per 1M token (input, output) in USD per modelli comuni; modelli sconosciuti -> None
KNOWN_PRICING_PER_MILLION: Dict[str, Tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
}


def _estimate_tokens_fallback(text: str) -> int:
    return max(1, int(len(text) / 4))


def _compute_cost(
    model: str,
    input_tokens: int,
    output_tokens: int,
    settings: Optional[Settings] = None,
) -> Optional[float]:
    if (
        settings is not None
        and settings.llm_price_input_per_1m is not None
        and settings.llm_price_output_per_1m is not None
    ):
        return round(
            (input_tokens / 1_000_000.0) * settings.llm_price_input_per_1m
            + (output_tokens / 1_000_000.0) * settings.llm_price_output_per_1m,
            6,
        )
    key = model.strip().lower()
    for known, (inp_price, out_price) in KNOWN_PRICING_PER_MILLION.items():
        if key == known or key.startswith(f"{known}-"):
            return round((input_tokens / 1_000_000.0) * inp_price + (output_tokens / 1_000_000.0) * out_price, 6)
    return None


def _extract_json_object(raw: str) -> Optional[Dict[str, Any]]:
    raw = raw.strip()
    if raw.startswith("{") and raw.endswith("}"):
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            pass
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, flags=re.DOTALL)
    if match:
        try:
            data = json.loads(match.group(1))
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            pass
    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end > start:
        try:
            data = json.loads(raw[start : end + 1])
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            pass
    return None


class OpenAICompatibleProvider(LLMProvider):
    """Adapter per endpoint compatibili con Chat Completions API (OpenAI, Ollama, OpenRouter, ecc.)."""

    name = "openai_compatible"
    is_demo = False

    def __init__(self, settings: Settings, transport: Optional[httpx.AsyncBaseTransport] = None) -> None:
        self._settings = settings
        self._base_url = settings.llm_base_url.rstrip("/")
        self._api_key = settings.llm_api_key.strip()
        self._timeout = float(settings.llm_call_timeout_seconds)
        self._transport = transport

    def model_for_role(self, role: str) -> str:
        return self._settings.model_for_role(role)

    def _headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def _sanitize_error(self, message: str) -> str:
        clean = message
        if self._api_key:
            clean = clean.replace(self._api_key, "[REDACTED]")
        clean = re.sub(r"Bearer\s+\S+", "Bearer [REDACTED]", clean)
        return clean[:400]

    async def _chat_completion(
        self,
        role: str,
        messages: List[Dict[str, str]],
        stream: bool = False,
        on_delta: DeltaCallback = None,
        max_tokens: int = 1200,
        temperature: float = 0.2,
    ) -> Tuple[str, UsageStats]:
        model = self.model_for_role(role)
        url = f"{self._base_url}/chat/completions"
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": min(max_tokens, self._settings.max_run_tokens),
            "stream": stream,
        }
        if stream:
            payload["stream_options"] = {"include_usage": True}

        prompt_chars = "".join(m.get("content", "") for m in messages)

        last_error: Optional[ProviderError] = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(self._timeout),
                    transport=self._transport,
                ) as client:
                    if not stream:
                        resp = await client.post(url, headers=self._headers(), json=payload)
                        if resp.status_code == 429:
                            raise ProviderError(
                                "Rate limit raggiunto dal provider LLM.",
                                code="rate_limited",
                                retryable=True,
                            )
                        if resp.status_code >= 500:
                            raise ProviderError(
                                f"Errore temporaneo del provider LLM (HTTP {resp.status_code}).",
                                code="upstream_error",
                                retryable=True,
                            )
                        if resp.status_code >= 400:
                            raise ProviderError(
                                f"Richiesta rifiutata dal provider LLM (HTTP {resp.status_code}).",
                                code="upstream_rejected",
                                retryable=False,
                            )
                        data = resp.json()
                        content = (
                            data.get("choices", [{}])[0]
                            .get("message", {})
                            .get("content", "")
                            or ""
                        )
                        usage_raw = data.get("usage")
                        usage = self._build_usage(model, prompt_chars, content, usage_raw)
                        return content.strip(), usage

                    # Streaming SSE
                    full_chunks: List[str] = []
                    usage_raw = None
                    async with client.stream("POST", url, headers=self._headers(), json=payload) as resp:
                        if resp.status_code == 429:
                            raise ProviderError(
                                "Rate limit raggiunto dal provider LLM.",
                                code="rate_limited",
                                retryable=True,
                            )
                        if resp.status_code >= 500:
                            raise ProviderError(
                                f"Errore temporaneo del provider LLM (HTTP {resp.status_code}).",
                                code="upstream_error",
                                retryable=True,
                            )
                        if resp.status_code >= 400:
                            raise ProviderError(
                                f"Richiesta rifiutata dal provider LLM (HTTP {resp.status_code}).",
                                code="upstream_rejected",
                                retryable=False,
                            )
                        async for line in resp.aiter_lines():
                            line = line.strip()
                            if not line or not line.startswith("data:"):
                                continue
                            data_str = line.removeprefix("data:").strip()
                            if data_str == "[DONE]":
                                break
                            try:
                                chunk_obj = json.loads(data_str)
                            except json.JSONDecodeError:
                                continue
                            if chunk_obj.get("usage"):
                                usage_raw = chunk_obj["usage"]
                            choices = chunk_obj.get("choices") or []
                            if choices:
                                delta = (choices[0].get("delta") or {}).get("content")
                                if delta:
                                    full_chunks.append(delta)
                                    if on_delta is not None:
                                        await on_delta(delta)

                    full_text = "".join(full_chunks).strip()
                    usage = self._build_usage(model, prompt_chars, full_text, usage_raw)
                    return full_text, usage

            except ProviderError as exc:
                last_error = exc
                if exc.retryable and attempt < 2:
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
                raise
            except httpx.TimeoutException as exc:
                last_error = ProviderError(
                    f"Timeout nella chiamata al provider LLM ({int(self._timeout)}s).",
                    code="timeout",
                    retryable=True,
                )
                if attempt < 2:
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
                raise last_error from exc
            except httpx.HTTPError as exc:
                raise ProviderError(
                    self._sanitize_error(f"Errore di rete verso il provider LLM: {exc}"),
                    code="network_error",
                    retryable=False,
                ) from exc

        raise last_error or ProviderError("Chiamata al provider LLM fallita.")

    def _build_usage(
        self,
        model: str,
        prompt_text: str,
        completion_text: str,
        usage_raw: Optional[Dict[str, Any]],
    ) -> UsageStats:
        if isinstance(usage_raw, dict) and (
            usage_raw.get("prompt_tokens") is not None or usage_raw.get("completion_tokens") is not None
        ):
            inp = int(usage_raw.get("prompt_tokens") or 0)
            out = int(usage_raw.get("completion_tokens") or 0)
            return UsageStats(
                input_tokens=inp,
                output_tokens=out,
                cost_usd=_compute_cost(model, inp, out, self._settings),
                measurement_source="provider_reported",
            )
        inp = _estimate_tokens_fallback(prompt_text)
        out = _estimate_tokens_fallback(completion_text)
        return UsageStats(
            input_tokens=inp,
            output_tokens=out,
            cost_usd=_compute_cost(model, inp, out, self._settings),
            measurement_source="estimated",
        )

    async def estimate_difficulty(
        self,
        prompt: str,
        repo_context: Optional[RepoContext],
    ) -> DifficultyResult:
        repo_summary = (
            f"Progetto selezionato: {repo_context.project_name} ({len(repo_context.files)} file letti)."
            if repo_context
            else "Nessun repository selezionato (richiesta coding generica)."
        )
        messages = [
            {
                "role": "system",
                "content": (
                    "Sei un Difficulty Estimator per task di programmazione. "
                    "Valuta la complessità della richiesta SENZA inventare diff. "
                    'Rispondi SOLO in JSON valido: {"difficulty":"low|medium|high","score":0.0-1.0,"reason":"breve motivazione in italiano"}.'
                ),
            },
            {"role": "user", "content": f"{repo_summary}\n\nRichiesta:\n{prompt}"},
        ]
        try:
            raw, usage = await self._chat_completion("difficulty_estimator", messages, stream=False, max_tokens=220)
            parsed = _extract_json_object(raw) or {}
            diff = str(parsed.get("difficulty", "unknown")).lower()
            if diff not in {"low", "medium", "high"}:
                diff = "unknown"
            score_raw = parsed.get("score")
            score = float(score_raw) if isinstance(score_raw, (int, float)) else None
            reason = str(parsed.get("reason") or "Valutazione completata dal modello.").strip()
            return DifficultyResult(difficulty=diff, reason=reason, score=score, usage=usage, is_demo=False)
        except ProviderError:
            return DifficultyResult(
                difficulty="unknown",
                reason="Stima automatica non disponibile; il router applicherà il fallback conservativo.",
                score=None,
                usage=UsageStats(measurement_source="unavailable"),
                is_demo=False,
            )

    def _wrap_delta_filtering_proposed_files(self, on_delta: DeltaCallback) -> DeltaCallback:
        """Sopprime dallo streaming live i blocchi grezzi ```proposed_file:...``` così restano solo nel diff panel."""
        if on_delta is None:
            return None
        marker = "```proposed_file:"
        buffer = ""
        suppressing = False

        async def _filtered(delta: str) -> None:
            nonlocal buffer, suppressing
            if suppressing:
                return
            buffer += delta
            idx = buffer.find(marker)
            if idx != -1:
                prefix = buffer[:idx]
                suppressing = True
                buffer = ""
                if prefix:
                    await on_delta(prefix)
                return
            # Mantieni solo la coda potenzialmente prefisso di `marker`
            keep = len(marker) - 1
            if len(buffer) > keep:
                to_send = buffer[:-keep]
                buffer = buffer[-keep:]
                await on_delta(to_send)

        return _filtered
    def _extract_and_strip_proposed_files(
        self,
        raw: str,
        repo_context: Optional[RepoContext],
    ) -> Tuple[Dict[str, str], str]:
        """Estrae i blocchi ```proposed_file:...``` (supportando anche nuovi file) e li rimuove dal testo pubblico."""
        if not repo_context:
            return {}, raw

        from pathlib import Path
        from app.services.repo_service import (
            ALLOWED_TEXT_EXTENSIONS,
            BLOCKED_EXTENSIONS,
            BLOCKED_FILENAMES,
        )

        proposed_files: Dict[str, str] = {}
        pattern = re.compile(r"```proposed_file:([^\n`]+)\r?\n(.*?)```", flags=re.DOTALL)
        for match in pattern.finditer(raw):
            rel_path = match.group(1).strip().replace("\\", "/").lstrip("/")
            if not rel_path or ".." in Path(rel_path).parts:
                continue
            name_lower = Path(rel_path).name.lower()
            if name_lower in BLOCKED_FILENAMES or name_lower.startswith(".env."):
                continue
            ext = Path(rel_path).suffix.lower()
            if ext in BLOCKED_EXTENSIONS:
                continue
            if ext and ext not in ALLOWED_TEXT_EXTENSIONS:
                continue
            proposed_files[rel_path] = match.group(2)

        cleaned = pattern.sub("", raw).strip()
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
        if proposed_files and not cleaned:
            files_csv = ", ".join(f"`{p}`" for p in proposed_files)
            cleaned = (
                f"Ho preparato una proposta di patch sui file {files_csv} in workspace isolato. "
                "Apri il pannello diff per ispezionare ed esportare le modifiche."
            )
        return proposed_files, cleaned

    async def run_coding_agent(
        self,
        prompt: str,
        history: List[Dict[str, str]],
        repo_context: Optional[RepoContext],
        on_delta: DeltaCallback = None,
    ) -> CodingResult:
        if repo_context and repo_context.files:
            files_blob = "\n\n".join(
                f"=== FILE: {path} ===\n{content}" for path, content in repo_context.files.items()
            )
            system_msg = (
                "Sei Agente Code, un ingegnere software senior. Rispondi in italiano in modo conciso e chiaro. "
                "Hai accesso in sola lettura ai file del repository elencati. "
                "Se proponi modifiche a file esistenti oppure la creazione di nuovi file, includi alla fine della risposta un blocco:\n"
                "```proposed_file:percorso/file.py\n<contenuto completo aggiornato>\n```\n"
                "Non inventare percorsi fuori dal repository (`..`) e non affermare di aver già applicato modifiche su disco."
            )
            user_content = f"Repository `{repo_context.project_name}`:\n{files_blob}\n\nRichiesta:\n{prompt}"
        else:
            system_msg = (
                "Sei Agente Code, un ingegnere software senior. Rispondi in italiano con codice pulito, "
                "spiegazione concisa e nessun diff Git fittizio (non è stato selezionato alcun repository)."
            )
            user_content = prompt

        messages = [{"role": "system", "content": system_msg}]
        for item in history[-6:]:
            role_name = "user" if item.get("actor") == "user" else "assistant"
            messages.append({"role": role_name, "content": item.get("text", "")[:1500]})
        messages.append({"role": "user", "content": user_content})

        raw, usage = await self._chat_completion(
            "coding_agent",
            messages,
            stream=True,
            on_delta=self._wrap_delta_filtering_proposed_files(on_delta) if repo_context else on_delta,
            max_tokens=1800,
        )

        proposed_files, clean_message = self._extract_and_strip_proposed_files(raw, repo_context)

        return CodingResult(
            public_message=clean_message,
            proposed_files=proposed_files,
            notes="Proposta generata da provider LLM reale.",
            usage=usage,
            is_demo=False,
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
        persona = (
            "Sei Agente Research (revisore tecnico orientato a correttezza algoritmica, architettura e best practice)."
            if reviewer_role == "reviewer_a"
            else "Sei Agente Critic (revisore orientato a casi limite, sicurezza, gestione errori e testabilità)."
        )
        peer_ctx = ""
        if peer_messages:
            peer_ctx = "\n\nInterventi precedenti nel dibattito:\n" + "\n".join(
                f"- {m['display_name']}: {m['text']}" for m in peer_messages
            )
        diff_ctx = f"\n\nPatch diff proposta:\n```diff\n{patch_diff}\n```" if patch_diff else ""
        messages = [
            {
                "role": "system",
                "content": (
                    f"{persona} Produci un messaggio pubblico breve (max 140 parole) in italiano per la chat del team. "
                    "Non forzare disaccordi se la soluzione è valida; se rilevi problemi, cita evidenze concrete. "
                    "Non esporre ragionamenti interni."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Round {round_index}.\nRichiesta utente:\n{prompt}\n\n"
                    f"Proposta Agente Code:\n{coding_proposal}{diff_ctx}{peer_ctx}"
                ),
            },
        ]
        text, usage = await self._chat_completion(
            reviewer_role,
            messages,
            stream=True,
            on_delta=on_delta,
            max_tokens=450,
        )
        lower = text.lower()
        tentative = (
            "changes_requested"
            if any(w in lower for w in ("criticità", "bug", "manca", "errore", "rischio", "modific"))
            else "approve"
        )
        return ReviewMessageResult(
            text=text,
            tentative_verdict=tentative,
            key_points=[],
            usage=usage,
            is_demo=False,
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
        transcript_txt = "\n".join(f"- {m['display_name']}: {m['text']}" for m in debate_transcript)
        ver_txt = f"\n\nEsito verifica tecnica: {json.dumps(verification_report, ensure_ascii=False)}" if verification_report else ""
        messages = [
            {
                "role": "system",
                "content": (
                    "Sei Agente Judge. Valuta la proposta e gli argomenti pubblici del dibattito. "
                    "Rispondi SOLO in JSON valido: "
                    '{"verdict":"approved|changes_requested|uncertain","summary":"...","issues":["..."],"suggested_action":"...","public_message":"breve frase di verdetto in italiano"}.'
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Richiesta:\n{prompt}\n\nProposta:\n{coding_proposal}\n\n"
                    f"Dibattito:\n{transcript_txt}{ver_txt}"
                ),
            },
        ]
        raw, usage = await self._chat_completion("judge", messages, stream=False, max_tokens=500)
        parsed = _extract_json_object(raw) or {}
        verdict = str(parsed.get("verdict", "uncertain")).lower()
        if verdict not in {"approved", "changes_requested", "uncertain"}:
            verdict = "uncertain"
        summary = str(parsed.get("summary") or raw[:300]).strip()
        issues_raw = parsed.get("issues")
        issues = [str(x) for x in issues_raw] if isinstance(issues_raw, list) else []
        action = str(parsed.get("suggested_action") or "Rivedi le note del giudice prima di procedere.").strip()
        public_msg = str(parsed.get("public_message") or summary).strip()
        if on_delta is not None:
            await on_delta(public_msg)
        return JudgeResult(
            verdict=verdict,
            summary=summary,
            issues=issues,
            suggested_action=action,
            public_message=public_msg,
            usage=usage,
            is_demo=False,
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
        ver_txt = f"\nVerifica tecnica: {json.dumps(verification_report, ensure_ascii=False)}" if verification_report else ""
        patch_hint = (
            "Ricorda che la patch è visionabile nel pannello diff ma NON è stata applicata automaticamente."
            if patch_available
            else "Non c'è alcuna patch Git associata."
        )
        messages = [
            {
                "role": "system",
                "content": (
                    "Sei l'assistente finale di AgentDebate. Produci la risposta conclusiva per l'utente in italiano, "
                    "coerente al 100% con il verdetto del Judge (senza contraddirlo). "
                    f"{patch_hint}"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Richiesta:\n{prompt}\n\nProposta Agente Code:\n{coding_proposal}\n\n"
                    f"Verdetto Judge ({judge_result.verdict}): {judge_result.summary}\n"
                    f"Criticità: {judge_result.issues}\nAzione consigliata: {judge_result.suggested_action}{ver_txt}"
                ),
            },
        ]
        return await self._chat_completion(
            "coding_agent",
            messages,
            stream=True,
            on_delta=on_delta,
            max_tokens=1000,
        )

    async def simulate_consequences(
        self,
        prompt: str,
        coding_proposal: str,
        patch_diff: Optional[str],
        repo_context: Optional[RepoContext],
        on_delta: DeltaCallback = None,
    ) -> SimulationResult:
        """Condizione E (P4): previsione LLM delle conseguenze senza dibattito né esecuzione."""
        diff_ctx = f"\n\nPatch diff proposta:\n```diff\n{patch_diff}\n```" if patch_diff else ""
        repo_ctx = (
            f"\nRepository: {repo_context.project_name} ({len(repo_context.files)} file)."
            if repo_context
            else ""
        )
        messages = [
            {
                "role": "system",
                "content": (
                    "Sei Agente Simulatore (baseline P4 di simulazione delle conseguenze, senza dibattito né esecuzione). "
                    "Dato il task e la proposta di codice, prevedi le conseguenze operative, i casi limite e le possibili regressioni. "
                    "Rispondi SOLO in JSON valido: "
                    '{"risk_assessment":"low|medium|high","predicted_consequences":["..."],'
                    '"potential_failures":["..."],"recommended_decision":"approved|changes_requested|uncertain",'
                    '"public_message":"breve sintesi in italiano"}.'
                ),
            },
            {
                "role": "user",
                "content": f"Richiesta:\n{prompt}{repo_ctx}\n\nProposta Agente Code:\n{coding_proposal}{diff_ctx}",
            },
        ]
        raw, usage = await self._chat_completion("simulator_agent", messages, stream=False, max_tokens=500)
        parsed = _extract_json_object(raw) or {}
        risk = str(parsed.get("risk_assessment", "medium")).lower()
        if risk not in {"low", "medium", "high"}:
            risk = "medium"
        rec = str(parsed.get("recommended_decision", "uncertain")).lower()
        if rec not in {"approved", "changes_requested", "uncertain"}:
            rec = "uncertain"
        consequences_raw = parsed.get("predicted_consequences")
        consequences = [str(x) for x in consequences_raw] if isinstance(consequences_raw, list) else []
        failures_raw = parsed.get("potential_failures")
        failures = [str(x) for x in failures_raw] if isinstance(failures_raw, list) else []
        public_msg = str(parsed.get("public_message") or raw[:300]).strip()
        if on_delta is not None:
            await on_delta(public_msg)
        return SimulationResult(
            predicted_consequences=consequences,
            risk_assessment=risk,
            potential_failures=failures,
            recommended_decision=rec,
            public_message=public_msg,
            usage=usage,
            is_demo=False,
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
        issues_txt = "\n".join(f"- {iss}" for iss in judge_result.issues) or "- Nessuna nota specifica"
        diff_ctx = f"\n\nPatch v1 precedente:\n```diff\n{previous_diff}\n```" if previous_diff else ""
        if repo_context and repo_context.files:
            files_blob = "\n\n".join(
                f"=== FILE: {path} ===\n{content}" for path, content in repo_context.files.items()
            )
            system_msg = (
                "Sei Agente Code. Produci la **revisione v2** correggendo tutte le criticità segnalate da Agente Judge. "
                "Rispondi in italiano in modo chiaro e conciso. "
                "Per ogni file modificato o creato, includi alla fine della risposta un blocco:\n"
                "```proposed_file:percorso/file.py\n<contenuto completo aggiornato>\n```\n"
                "Non usare percorsi fuori dal repository (`..`)."
            )
            user_content = (
                f"Repository `{repo_context.project_name}`:\n{files_blob}\n\n"
                f"Richiesta originale:\n{prompt}\n\n"
                f"Proposta v1:\n{previous_proposal}{diff_ctx}\n\n"
                f"Verdetto Judge ({judge_result.verdict}): {judge_result.summary}\n"
                f"Criticità da risolvere:\n{issues_txt}\n"
                f"Azione consigliata: {judge_result.suggested_action}"
            )
        else:
            system_msg = (
                "Sei Agente Code. Produci la **revisione v2** del codice in italiano, correggendo tutte "
                "le criticità segnalate da Agente Judge. Includi il codice Python completo e aggiornato."
            )
            user_content = (
                f"Richiesta originale:\n{prompt}\n\n"
                f"Proposta v1:\n{previous_proposal}\n\n"
                f"Verdetto Judge ({judge_result.verdict}): {judge_result.summary}\n"
                f"Criticità da risolvere:\n{issues_txt}\n"
                f"Azione consigliata: {judge_result.suggested_action}"
            )

        messages = [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_content},
        ]
        raw, usage = await self._chat_completion(
            "coding_agent",
            messages,
            stream=True,
            on_delta=self._wrap_delta_filtering_proposed_files(on_delta) if repo_context else on_delta,
            max_tokens=1800,
        )

        proposed_files, clean_message = self._extract_and_strip_proposed_files(raw, repo_context)
        return CodingResult(
            public_message=clean_message,
            proposed_files=proposed_files,
            notes="Revisione v2 generata da provider LLM reale.",
            usage=usage,
            is_demo=False,
        )
