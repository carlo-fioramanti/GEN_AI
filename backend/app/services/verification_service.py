"""Strumento di verifica tecnica isolata per il ramo `debate_judge_verify`.

Sicurezza:
- Non esegue MAI comandi arbitrari suggeriti da un LLM.
- Esegue esclusivamente `python -m pytest -q` (comando fisso autorizzato) dentro
  una copia temporanea isolata del repository con la patch applicata alla copia.
- Non modifica mai la working tree originale del progetto.
- Distingue esplicitamente: `passed`, `failed`, `unavailable`, `infrastructure_error`, `cancelled`.
"""

from __future__ import annotations

import asyncio
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import Settings, get_settings
from app.services.repo_service import IGNORED_DIRS


@dataclass
class VerificationReport:
    status: str  # passed | failed | unavailable | infrastructure_error | cancelled
    command: Optional[str] = None
    checks: List[Dict[str, Any]] = field(default_factory=list)
    reason: str = ""
    output: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _sanitize_output(raw: str, max_chars: int = 2000) -> str:
    clean = raw.strip()
    if len(clean) > max_chars:
        clean = clean[:max_chars] + "\n... [output troncato]"
    return clean


async def run_isolated_verification(
    repo_path: Optional[Path],
    proposed_files: Dict[str, str],
    settings: Optional[Settings] = None,
) -> VerificationReport:
    """Esegue pytest in copia temporanea isolata se abilitato e disponibile; altrimenti ritorna `unavailable`."""
    cfg = settings or get_settings()

    if not cfg.enable_sandbox_verification:
        return VerificationReport(
            status="unavailable",
            command=None,
            checks=[],
            reason=(
                "Verifica automatica disabilitata dalla configurazione server "
                "(ENABLE_SANDBOX_VERIFICATION=false). Nessun test è stato eseguito."
            ),
            output="",
        )

    if repo_path is None or not repo_path.exists():
        return VerificationReport(
            status="unavailable",
            command=None,
            checks=[],
            reason="Nessun repository selezionato: impossibile eseguire suite di test automatica.",
            output="",
        )

    has_tests = any(p.name.startswith("test_") and p.suffix == ".py" for p in repo_path.rglob("test_*.py"))
    if not has_tests:
        return VerificationReport(
            status="unavailable",
            command=None,
            checks=[],
            reason="Il repository selezionato non contiene file di test pytest eseguibili.",
            output="",
        )

    command_display = "python -m pytest -q"

    def _run_sync() -> VerificationReport:
        with tempfile.TemporaryDirectory(prefix="agentdebate_verify_") as tmp_dir:
            workspace = Path(tmp_dir) / "repo"
            shutil.copytree(
                repo_path,
                workspace,
                ignore=shutil.ignore_patterns(*IGNORED_DIRS, ".env", ".env.*"),
            )
            # Applica i file proposti SOLO alla copia isolata
            for rel, content in proposed_files.items():
                clean_rel = rel.strip().replace("\\", "/").lstrip("/")
                if ".." in Path(clean_rel).parts:
                    continue
                target = (workspace / clean_rel).resolve()
                try:
                    target.relative_to(workspace.resolve())
                except ValueError:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")

            try:
                proc = subprocess.run(
                    [sys.executable, "-m", "pytest", "-q"],
                    cwd=str(workspace),
                    capture_output=True,
                    text=True,
                    timeout=cfg.verification_timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return VerificationReport(
                    status="infrastructure_error",
                    command=command_display,
                    checks=[{"name": "pytest", "status": "timeout"}],
                    reason=f"Timeout superato ({cfg.verification_timeout_seconds}s) durante l'esecuzione dei test isolati.",
                    output="",
                )
            except OSError as exc:
                return VerificationReport(
                    status="infrastructure_error",
                    command=command_display,
                    checks=[],
                    reason=f"Errore infrastrutturale nell'avvio del runner di test: {exc}",
                    output="",
                )

            combined = _sanitize_output((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else ""))
            if proc.returncode == 0:
                return VerificationReport(
                    status="passed",
                    command=command_display,
                    checks=[{"name": "pytest", "status": "passed", "exit_code": 0}],
                    reason="Tutti i test isolati sono passati nel workspace temporaneo.",
                    output=combined,
                )
            if proc.returncode == 5:
                return VerificationReport(
                    status="unavailable",
                    command=command_display,
                    checks=[],
                    reason="Nessun test raccolto da pytest nel repository selezionato.",
                    output=combined,
                )
            return VerificationReport(
                status="failed",
                command=command_display,
                checks=[{"name": "pytest", "status": "failed", "exit_code": proc.returncode}],
                reason=f"Suite pytest fallita nel workspace isolato (exit code {proc.returncode}).",
                output=combined,
            )

    try:
        return await asyncio.to_thread(_run_sync)
    except asyncio.CancelledError:
        return VerificationReport(
            status="cancelled",
            command=command_display,
            checks=[],
            reason="Verifica tecnica annullata dall'utente.",
            output="",
        )
