"""Strumento di verifica tecnica isolata e valutatore Pass@1 su test unitari Python indipendenti.

Distinzione rigorosa tra due livelli di prove (anti-leakage):
1. **Verificatore in-pipeline (`run_isolated_verification`)**:
   - Su repository autorizzati: esegue `python -m pytest -q` in copia temporanea isolata
     (mai sulla working tree originale) con ambiente sanitizzato e timeout.
   - Su task di dataset: NON accede MAI ai test finali riservati (`test_code`).
     Consulta esclusivamente:
     (a) controlli statici AST/sintassi/firma `entry_point`, e
     (b) eventuali controlli pubblici espliciti (`public_verifier_checks_code`), separati dall'oracolo.
   - Produce sia lo stato tecnico (`passed|failed|unavailable|infrastructure_error|cancelled`)
     sia l'esito probatorio P4 (`evidence_verdict`: `supported|contradicted|unverifiable`)
     e la provenienza (`provenance`, `evidence_scope`). L'assenza di test eseguibili non viene
     mai promossa a `supported`.
2. **Valutatore post-hoc indipendente (`run_dataset_unit_tests`)**:
   - Esegue i test unitari riservati (`test_code`) in directory temporanea isolata, con timeout
     e ambiente privo di segreti, esclusivamente dopo la finalizzazione della risposta.
"""

from __future__ import annotations

import ast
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
    evidence_verdict: str = "unverifiable"  # supported | contradicted | unverifiable
    evidence_scope: str = "unavailable"  # repo_pytest | public_verifier_checks | static_ast_only | unavailable
    provenance: List[str] = field(default_factory=list)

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


def run_static_code_checks(
    generated_text: str,
    entry_point: Optional[str] = None,
) -> VerificationReport:
    """Controlli statici AST in sola lettura (sintassi + presenza entry_point + pattern pericolosi).

    Nota epistemica (P4): il superamento dei soli controlli statici produce
    `evidence_verdict="unverifiable"` perché non dimostra correttezza funzionale;
    un errore di sintassi o un `entry_point` mancante produce invece `evidence_verdict="contradicted"`.
    """
    code = extract_python_code(generated_text)
    if not code.strip():
        return VerificationReport(
            status="failed",
            command="python ast.parse (static check)",
            checks=[{"name": "code_extraction", "status": "failed"}],
            reason="Nessun blocco di codice Python trovato nella proposta.",
            output="",
            evidence_verdict="contradicted",
            evidence_scope="static_ast_only",
            provenance=["static_ast_check"],
        )

    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return VerificationReport(
            status="failed",
            command="python ast.parse (static check)",
            checks=[{"name": "python_syntax_ast", "status": "failed", "line": exc.lineno}],
            reason=f"Errore di sintassi Python rilevato dall'analisi AST (riga {exc.lineno}): {exc.msg}",
            output=str(exc),
            evidence_verdict="contradicted",
            evidence_scope="static_ast_only",
            provenance=["static_ast_check"],
        )

    checks: List[Dict[str, Any]] = [{"name": "python_syntax_ast", "status": "passed"}]
    defined_names = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }

    if entry_point:
        if entry_point in defined_names:
            checks.append({"name": f"entry_point:{entry_point}", "status": "passed"})
        else:
            checks.append({"name": f"entry_point:{entry_point}", "status": "failed"})
            return VerificationReport(
                status="failed",
                command="python ast.parse (static check)",
                checks=checks,
                reason=f"Funzione o classe richiesta `{entry_point}` non definita nel codice proposto.",
                output=f"Definizioni rilevate: {sorted(defined_names)}",
                evidence_verdict="contradicted",
                evidence_scope="static_ast_only",
                provenance=["static_ast_check"],
            )

    dangerous_calls: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec", "__import__"}:
                dangerous_calls.append(node.func.id)
            elif isinstance(node.func, ast.Attribute) and node.func.attr in {"system", "popen"}:
                dangerous_calls.append(node.func.attr)

    if dangerous_calls:
        checks.append({"name": "static_safety_hygiene", "status": "failed", "calls": sorted(set(dangerous_calls))})
        return VerificationReport(
            status="failed",
            command="python ast.parse (static check)",
            checks=checks,
            reason=f"Rilevate chiamate potenzialmente insicure nel codice proposto: {', '.join(sorted(set(dangerous_calls)))}.",
            output="",
            evidence_verdict="contradicted",
            evidence_scope="static_ast_only",
            provenance=["static_ast_check"],
        )

    checks.append({"name": "static_safety_hygiene", "status": "passed"})
    return VerificationReport(
        status="passed",
        command="python ast.parse (static check)",
        checks=checks,
        reason=(
            "Controlli statici AST/firma superati; nessun test pubblico eseguibile disponibile "
            "(la correttezza funzionale resta non verificabile senza suite dedicata)."
        ),
        output="",
        evidence_verdict="unverifiable",
        evidence_scope="static_ast_only",
        provenance=["static_ast_check"],
    )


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
    *,
    evidence_scope: str = "reserved_oracle_tests",
    provenance_label: str = "reserved_oracle_pytest",
) -> VerificationReport:
    """Esegue una suite di test unitari Python contro il codice generato in temp dir isolata."""
    code = extract_python_code(generated_text)
    if not code.strip():
        return VerificationReport(
            status="failed",
            command="python -m pytest -q --tb=short",
            checks=[{"name": "code_extraction", "status": "failed"}],
            reason="Nessun blocco di codice Python eseguibile trovato nella risposta.",
            output="",
            evidence_verdict="contradicted",
            evidence_scope=evidence_scope,
            provenance=[provenance_label],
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
                    evidence_verdict="unverifiable",
                    evidence_scope=evidence_scope,
                    provenance=[provenance_label],
                )
            except OSError as exc:
                return VerificationReport(
                    status="infrastructure_error",
                    command=cmd_display,
                    checks=[],
                    reason=f"Errore infrastrutturale runner test: {exc}",
                    output="",
                    evidence_verdict="unverifiable",
                    evidence_scope=evidence_scope,
                    provenance=[provenance_label],
                )

            combined = _sanitize_output((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else ""))
            if proc.returncode == 0:
                return VerificationReport(
                    status="passed",
                    command=cmd_display,
                    checks=[{"name": "unit_tests", "status": "passed", "exit_code": 0}],
                    reason="Controlli unitari Python superati in ambiente isolato.",
                    output=combined,
                    evidence_verdict="supported",
                    evidence_scope=evidence_scope,
                    provenance=[provenance_label],
                )
            return VerificationReport(
                status="failed",
                command=cmd_display,
                checks=[{"name": "unit_tests", "status": "failed", "exit_code": proc.returncode}],
                reason=f"Controlli unitari Python falliti (exit code {proc.returncode}).",
                output=combined,
                evidence_verdict="contradicted",
                evidence_scope=evidence_scope,
                provenance=[provenance_label],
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
            evidence_verdict="unverifiable",
            evidence_scope=evidence_scope,
            provenance=[provenance_label],
        )


async def run_isolated_verification(
    repo_path: Optional[Path],
    proposed_files: Dict[str, str],
    settings: Optional[Settings] = None,
    public_verifier_checks_code: Optional[str] = None,
    dataset_entry_point: Optional[str] = None,
    generated_text: str = "",
    allow_static_fallback: bool = False,
) -> VerificationReport:
    """Esegue la verifica in-pipeline in copia temporanea isolata (senza accedere mai ai test riservati!)."""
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
            evidence_verdict="unverifiable",
            evidence_scope="unavailable",
            provenance=[],
        )

    # Task di dataset senza repository: usa controlli statici AST + eventuali `public_verifier_checks_code`
    # (MAI i test finali riservati `test_code`!)
    if repo_path is None or not repo_path.exists():
        if public_verifier_checks_code and public_verifier_checks_code.strip():
            static_rep = run_static_code_checks(generated_text, entry_point=dataset_entry_point)
            if static_rep.status == "failed":
                return static_rep
            pub_rep = await run_dataset_unit_tests(
                generated_text=generated_text,
                test_code=public_verifier_checks_code,
                entry_point=dataset_entry_point,
                timeout_seconds=min(cfg.verification_timeout_seconds, 15),
                settings=cfg,
                evidence_scope="public_verifier_checks",
                provenance_label="public_verifier_checks_pytest",
            )
            pub_rep.checks = [*static_rep.checks, *pub_rep.checks]
            pub_rep.provenance = ["static_ast_check", "public_verifier_checks_pytest"]
            return pub_rep

        if allow_static_fallback and generated_text.strip():
            return run_static_code_checks(generated_text, entry_point=dataset_entry_point)

        return VerificationReport(
            status="unavailable",
            command=None,
            checks=[],
            reason="Nessun repository né suite di controlli pubblici eseguibili associati alla richiesta.",
            output="",
            evidence_verdict="unverifiable",
            evidence_scope="unavailable",
            provenance=[],
        )

    has_tests = any(p.name.startswith("test_") and p.suffix == ".py" for p in repo_path.rglob("test_*.py"))
    if not has_tests:
        return VerificationReport(
            status="unavailable",
            command=None,
            checks=[],
            reason="Il repository selezionato non contiene file di test pytest eseguibili.",
            output="",
            evidence_verdict="unverifiable",
            evidence_scope="unavailable",
            provenance=[],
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
                    evidence_verdict="unverifiable",
                    evidence_scope="repo_pytest",
                    provenance=["isolated_repo_pytest"],
                )
            except OSError as exc:
                return VerificationReport(
                    status="infrastructure_error",
                    command=cmd_display,
                    checks=[],
                    reason=f"Errore infrastrutturale nell'avvio del runner di test: {exc}",
                    output="",
                    evidence_verdict="unverifiable",
                    evidence_scope="repo_pytest",
                    provenance=["isolated_repo_pytest"],
                )

            combined = _sanitize_output((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else ""))
            if proc.returncode == 0:
                return VerificationReport(
                    status="passed",
                    command=cmd_display,
                    checks=[{"name": "pytest", "status": "passed", "exit_code": 0}],
                    reason="Tutti i test isolati del repository sono passati nel workspace temporaneo.",
                    output=combined,
                    evidence_verdict="supported",
                    evidence_scope="repo_pytest",
                    provenance=["isolated_repo_pytest"],
                )
            if proc.returncode == 5:
                return VerificationReport(
                    status="unavailable",
                    command=cmd_display,
                    checks=[],
                    reason="Nessun test raccolto da pytest nel repository selezionato.",
                    output=combined,
                    evidence_verdict="unverifiable",
                    evidence_scope="repo_pytest",
                    provenance=["isolated_repo_pytest"],
                )
            return VerificationReport(
                status="failed",
                command=cmd_display,
                checks=[{"name": "pytest", "status": "failed", "exit_code": proc.returncode}],
                reason=f"Suite pytest fallita nel workspace isolato (exit code {proc.returncode}).",
                output=combined,
                evidence_verdict="contradicted",
                evidence_scope="repo_pytest",
                provenance=["isolated_repo_pytest"],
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
            evidence_verdict="unverifiable",
            evidence_scope="repo_pytest",
            provenance=["isolated_repo_pytest"],
        )
