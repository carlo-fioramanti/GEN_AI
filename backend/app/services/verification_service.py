"""Strumento di verifica tecnica isolata e valutatore Pass@1 su test unitari Python.

Sicurezza:
- Non esegue MAI comandi arbitrari suggeriti da un LLM.
- Esegue esclusivamente `python -m pytest -q` (comando fisso autorizzato) dentro
  una directory temporanea isolata.
- Passa ai sottoprocessi un ambiente (`env`) sanitizzato privo di API key, token e segreti.
- Non modifica mai la working tree originale del progetto.
- Distingue esplicitamente: `passed`, `failed`, `unavailable`, `infrastructure_error`, `cancelled`.
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import Settings, get_settings
from app.services.repo_service import IGNORED_DIRS


SENSITIVE_ENV_FRAGMENTS = (
    "API_KEY",
    "SECRET",
    "TOKEN",
    "PASSWORD",
    "PASSWD",
    "CREDENTIAL",
    "PRIVATE_KEY",
    "AWS_",
    "OPENAI_",
    "ANTHROPIC_",
    "GEMINI_",
    "GITHUB_",
    "DATABASE_URL",
)


@dataclass
class VerificationReport:
    status: str  # passed | failed | unavailable | infrastructure_error | cancelled
    command: Optional[str] = None
    checks: List[Dict[str, Any]] = field(default_factory=list)
    reason: str = ""
    output: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_sanitized_env() -> Dict[str, str]:
    """Costruisce un ambiente minimo per subprocess rimuovendo segreti e chiavi API."""
    clean: Dict[str, str] = {}
    for key, val in os.environ.items():
        upper = key.upper()
        if any(frag in upper for frag in SENSITIVE_ENV_FRAGMENTS):
            continue
        clean[key] = val
    clean["PYTHONDONTWRITEBYTECODE"] = "1"
    return clean


def _sanitize_output(raw: str, max_chars: int = 2000) -> str:
    clean = raw.strip()
    if len(clean) > max_chars:
        clean = clean[:max_chars] + "\n... [output troncato]"
    return clean


def extract_python_code(text: str) -> str:
    """Estrae blocchi ```python ... ``` dalla risposta testuale (o restituisce codice grezzo se presente)."""
    if not text:
        return ""
    blocks = re.findall(r"```(?:python|py)\s*\n(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    if blocks:
        return "\n\n".join(b.strip() for b in blocks if b.strip())
    generic = re.findall(r"```\s*\n(.*?)```", text, flags=re.DOTALL)
    if generic:
        return "\n\n".join(b.strip() for b in generic if b.strip())
    if "def " in text or "class " in text:
        return text.strip()
    return ""


def _build_pytest_command(
    workspace: Path,
    cfg: Optional[Settings] = None,
    extra_args: Optional[List[str]] = None,
) -> tuple[List[str], str]:
    """Costruisce il comando pytest fisso autorizzato (locale in temp dir oppure container Docker senza rete)."""
    args = extra_args or ["-q"]
    if cfg is not None and cfg.sandbox_execution_mode.strip().lower() == "docker":
        image = (cfg.sandbox_docker_image or "python:3.12-slim").strip()
        cmd = [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--memory",
            "256m",
            "--cpus",
            "1",
            "--pids-limit",
            "64",
            "-v",
            f"{workspace.resolve()}:/workspace:rw",
            "-w",
            "/workspace",
            image,
            "python",
            "-m",
            "pytest",
            *args,
        ]
        return cmd, f"docker run --network none {image} python -m pytest {' '.join(args)}"
    return [sys.executable, "-m", "pytest", *args], f"python -m pytest {' '.join(args)}"


async def run_dataset_unit_tests(
    generated_text: str,
    test_code: str,
    entry_point: Optional[str] = None,
    timeout_seconds: int = 10,
    settings: Optional[Settings] = None,
) -> VerificationReport:
    """Esegue i test unitari Python di un task di dataset contro il codice generato in temp dir isolata."""
    code = extract_python_code(generated_text)
    if not code.strip():
        return VerificationReport(
            status="failed",
            command="python -m pytest -q --tb=short",
            checks=[{"name": "code_extraction", "status": "failed"}],
            reason="Nessun blocco di codice Python eseguibile trovato nella risposta.",
            output="",
        )

    command_display = "python -m pytest -q --tb=short"

    def _run_sync() -> VerificationReport:
        with tempfile.TemporaryDirectory(prefix="agentdebate_eval_") as tmp_dir:
            work = Path(tmp_dir)
            (work / "solution.py").write_text(code + "\n", encoding="utf-8")

            test_header = (
                "import pathlib, sys\n"
                "sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))\n"
                "from solution import *\n\n"
            )
            body = test_code.strip()
            # Se test_code contiene assert diretti senza funzioni test_*, li avvolge in test_task()
            if "def test_" not in body:
                indented = "\n".join("    " + line if line.strip() else "" for line in body.splitlines())
                entry_check = (
                    f"    assert '{entry_point}' in globals(), \"Funzione attesa '{entry_point}' non definita\"\n"
                    if entry_point
                    else ""
                )
                wrapped = f"{test_header}def test_task() -> None:\n{entry_check}{indented}\n"
            else:
                wrapped = f"{test_header}{body}\n"

            (work / "test_solution.py").write_text(wrapped, encoding="utf-8")
            cmd, cmd_display = _build_pytest_command(work, settings, ["-q", "--tb=short"])

            try:
                proc = subprocess.run(
                    cmd,
                    cwd=str(work),
                    env=build_sanitized_env(),
                    capture_output=True,
                    text=True,
                    timeout=timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return VerificationReport(
                    status="infrastructure_error",
                    command=cmd_display,
                    checks=[{"name": "unit_tests", "status": "timeout"}],
                    reason=f"Timeout superato ({timeout_seconds}s) durante l'esecuzione dei test unitari.",
                    output="",
                )
            except OSError as exc:
                return VerificationReport(
                    status="infrastructure_error",
                    command=cmd_display,
                    checks=[],
                    reason=f"Errore infrastrutturale runner test: {exc}",
                    output="",
                )

            combined = _sanitize_output((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else ""))
            if proc.returncode == 0:
                return VerificationReport(
                    status="passed",
                    command=cmd_display,
                    checks=[{"name": "unit_tests", "status": "passed", "exit_code": 0}],
                    reason="Tutti i test unitari Python del dataset sono stati superati (Pass@1).",
                    output=combined,
                )
            return VerificationReport(
                status="failed",
                command=cmd_display,
                checks=[{"name": "unit_tests", "status": "failed", "exit_code": proc.returncode}],
                reason=f"Test unitari del dataset falliti (exit code {proc.returncode}).",
                output=combined,
            )

    try:
        return await asyncio.to_thread(_run_sync)
    except asyncio.CancelledError:
        return VerificationReport(
            status="cancelled",
            command=command_display,
            checks=[],
            reason="Valutazione test unitari annullata.",
            output="",
        )


async def run_isolated_verification(
    repo_path: Optional[Path],
    proposed_files: Dict[str, str],
    settings: Optional[Settings] = None,
    dataset_test_code: Optional[str] = None,
    dataset_entry_point: Optional[str] = None,
    generated_text: str = "",
) -> VerificationReport:
    """Esegue pytest in copia temporanea isolata su repo o su test_code del dataset se abilitato."""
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

    # Supporto verifica in-pipeline anche per task di dataset dotati di test unitari eseguibili!
    if (repo_path is None or not repo_path.exists()) and dataset_test_code:
        return await run_dataset_unit_tests(
            generated_text=generated_text,
            test_code=dataset_test_code,
            entry_point=dataset_entry_point,
            timeout_seconds=min(cfg.verification_timeout_seconds, 15),
            settings=cfg,
        )

    if repo_path is None or not repo_path.exists():
        return VerificationReport(
            status="unavailable",
            command=None,
            checks=[],
            reason="Nessun repository né suite di test eseguibile associati alla richiesta.",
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

            cmd, cmd_display = _build_pytest_command(workspace, cfg, ["-q"])
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=str(workspace),
                    env=build_sanitized_env(),
                    capture_output=True,
                    text=True,
                    timeout=cfg.verification_timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return VerificationReport(
                    status="infrastructure_error",
                    command=cmd_display,
                    checks=[{"name": "pytest", "status": "timeout"}],
                    reason=f"Timeout superato ({cfg.verification_timeout_seconds}s) durante l'esecuzione dei test isolati.",
                    output="",
                )
            except OSError as exc:
                return VerificationReport(
                    status="infrastructure_error",
                    command=cmd_display,
                    checks=[],
                    reason=f"Errore infrastrutturale nell'avvio del runner di test: {exc}",
                    output="",
                )

            combined = _sanitize_output((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else ""))
            if proc.returncode == 0:
                return VerificationReport(
                    status="passed",
                    command=cmd_display,
                    checks=[{"name": "pytest", "status": "passed", "exit_code": 0}],
                    reason="Tutti i test isolati sono passati nel workspace temporaneo.",
                    output=combined,
                )
            if proc.returncode == 5:
                return VerificationReport(
                    status="unavailable",
                    command=cmd_display,
                    checks=[],
                    reason="Nessun test raccolto da pytest nel repository selezionato.",
                    output=combined,
                )
            return VerificationReport(
                status="failed",
                command=cmd_display,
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
