"""Gestione sicura dei repository autorizzati (allowlist server-side + workspace isolato).

Regole di sicurezza:
- Accesso consentito SOLO a sottodirectory dirette dentro `ALLOWED_REPOS_ROOT`.
- Blocco di symlink esterni, path traversal (`..`) e file sensibili (`.env`, chiavi, segreti, binari).
- Generazione di unified diff reali calcolati in memoria/workspace temporaneo:
  la working tree originale NON viene mai modificata.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import Project
from app.providers.base import RepoContext
from app.schemas import PatchFileSummary, ProjectOut


IGNORED_DIRS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
}

BLOCKED_FILENAMES = {
    ".env",
    ".env.local",
    ".env.production",
    "id_rsa",
    "id_ed25519",
    "credentials.json",
    "secrets.json",
}

BLOCKED_EXTENSIONS = {
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".sqlite",
    ".db",
    ".exe",
    ".dll",
    ".pyc",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".pdf",
    ".zip",
}

ALLOWED_TEXT_EXTENSIONS = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".md",
    ".txt",
    ".html",
    ".css",
    ".sql",
}


@dataclass
class IsolatedDiffResult:
    diff: str
    files: List[PatchFileSummary]
    lines_added: int
    lines_removed: int
    status: str  # proposed|empty|not_applicable


def _is_within_root(target: Path, root: Path) -> bool:
    try:
        resolved_target = target.resolve(strict=False)
        resolved_root = root.resolve(strict=False)
        resolved_target.relative_to(resolved_root)
        return True
    except ValueError:
        return False


def is_safe_repo_file(file_path: Path, repo_root: Path) -> bool:
    """Verifica che un file sia leggibile in sicurezza (no symlink escape, no secret, no binary)."""
    if file_path.is_symlink():
        return False
    if not _is_within_root(file_path, repo_root):
        return False
    name_lower = file_path.name.lower()
    if name_lower in BLOCKED_FILENAMES or name_lower.startswith(".env."):
        return False
    ext = file_path.suffix.lower()
    if ext in BLOCKED_EXTENSIONS:
        return False
    if ext and ext not in ALLOWED_TEXT_EXTENSIONS:
        return False
    return True


def sync_allowed_projects(db: Session, settings: Optional[Settings] = None) -> List[Project]:
    """Scansiona `ALLOWED_REPOS_ROOT` e sincronizza i progetti autorizzati sul database."""
    cfg = settings or get_settings()
    root = cfg.resolved_allowed_repos_root
    if not root.exists() or not root.is_dir():
        return []

    discovered: List[Project] = []
    for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir() or entry.is_symlink() or entry.name.startswith("."):
            continue
        if not _is_within_root(entry, root):
            continue

        project_id = f"proj_{entry.name.lower().replace(' ', '_')}"
        files = _list_repo_safe_files(entry, cfg.max_repo_context_files * 4, cfg.max_repo_file_bytes)
        has_tests = any("test" in f.lower() for f in files)
        description = _infer_project_description(entry, len(files), has_tests)

        existing = db.get(Project, project_id)
        meta = json.dumps({"files_count": len(files), "has_tests": has_tests}, ensure_ascii=False)
        if existing is None:
            existing = Project(
                id=project_id,
                name=entry.name,
                description=description,
                server_repo_path=str(entry.resolve()),
                config_json=meta,
            )
            db.add(existing)
        else:
            existing.name = entry.name
            existing.description = description
            existing.server_repo_path = str(entry.resolve())
            existing.config_json = meta
        discovered.append(existing)

    db.commit()
    return discovered


def _infer_project_description(repo_dir: Path, files_count: int, has_tests: bool) -> str:
    if repo_dir.name == "demo-auth-service":
        return "Servizio Python di autenticazione e validazione token (con test pytest)."
    if repo_dir.name == "demo-algorithms":
        return "Raccolta di funzioni su grafi e algoritmi Python."
    suffix = " con test automatici" if has_tests else ""
    return f"Repository locale autorizzato ({files_count} file sorgente{suffix})."


def _list_repo_safe_files(repo_root: Path, max_files: int, max_bytes: int) -> List[str]:
    result: List[str] = []
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS and not d.startswith("."))
        for fname in sorted(filenames):
            fpath = Path(dirpath) / fname
            if not is_safe_repo_file(fpath, repo_root):
                continue
            try:
                if fpath.stat().st_size > max_bytes:
                    continue
            except OSError:
                continue
            rel = fpath.relative_to(repo_root).as_posix()
            result.append(rel)
            if len(result) >= max_files:
                return result
    return result


def list_projects_out(db: Session, settings: Optional[Settings] = None) -> List[ProjectOut]:
    sync_allowed_projects(db, settings)
    rows = db.execute(select(Project).order_by(Project.name.asc())).scalars().all()
    cfg = settings or get_settings()
    root = cfg.resolved_allowed_repos_root

    items: List[ProjectOut] = []
    for row in rows:
        repo_path = Path(row.server_repo_path)
        if not repo_path.exists() or not _is_within_root(repo_path, root):
            continue
        meta = json.loads(row.config_json or "{}")
        items.append(
            ProjectOut(
                id=row.id,
                name=row.name,
                description=row.description,
                files_count=int(meta.get("files_count", 0)),
                has_tests=bool(meta.get("has_tests", False)),
                allowed=True,
            )
        )
    return items


def resolve_authorized_repo_path(
    db: Session,
    project_id: str,
    settings: Optional[Settings] = None,
) -> Tuple[Project, Path]:
    """Risolve e verifica che un `project_id` risieda strettamente dentro `ALLOWED_REPOS_ROOT`."""
    cfg = settings or get_settings()
    project = db.get(Project, project_id)
    if project is None:
        sync_allowed_projects(db, cfg)
        project = db.get(Project, project_id)
    if project is None:
        raise ValueError(f"Progetto '{project_id}' non trovato nell'allowlist.")

    repo_path = Path(project.server_repo_path).resolve()
    root = cfg.resolved_allowed_repos_root
    if not _is_within_root(repo_path, root) or not repo_path.exists() or not repo_path.is_dir():
        raise PermissionError("Accesso negato: il percorso del progetto è fuori dall'allowlist configurata.")
    return project, repo_path


def list_project_files(
    db: Session,
    project_id: str,
    settings: Optional[Settings] = None,
) -> List[str]:
    """Restituisce l'elenco ordinato dei file sorgente sicuri leggibili in un progetto autorizzato."""
    cfg = settings or get_settings()
    _, repo_path = resolve_authorized_repo_path(db, project_id, cfg)
    return _list_repo_safe_files(repo_path, cfg.max_repo_context_files * 8, cfg.max_repo_file_bytes)


def _rank_files_by_relevance(rel_files: List[str], query_hint: Optional[str]) -> List[str]:
    """Ordina i file del repository dando priorità a quelli rilevanti rispetto alla richiesta."""
    if not query_hint or not query_hint.strip():
        return rel_files

    tokens = {
        tok
        for tok in re.findall(r"[a-zA-Z0-9_]{3,}", query_hint.lower())
        if tok not in {"the", "and", "con", "per", "una", "nel", "della", "del", "che", "come", "file"}
    }

    code_exts = {".py", ".ts", ".tsx", ".js", ".jsx", ".sql"}

    def _score(rel: str) -> tuple[int, int, str]:
        lower = rel.lower()
        p = Path(lower)
        stem_tokens = set(re.findall(r"[a-zA-Z0-9_]{3,}", lower))
        overlap = len(tokens & stem_tokens)
        substr_hits = sum(1 for t in tokens if t in lower)
        is_code = 1 if p.suffix in code_exts else 0
        # Punteggio più alto -> ordinato prima (negativo per sort asc)
        return (-(overlap * 5 + substr_hits * 2 + is_code), len(p.parts), rel)

    return sorted(rel_files, key=_score)


def load_repo_context(
    db: Session,
    project_id: str,
    settings: Optional[Settings] = None,
    selected_files: Optional[List[str]] = None,
    query_hint: Optional[str] = None,
) -> RepoContext:
    """Carica il contenuto sicuro (sola lettura) dei file consentiti del repository.

    - Se `selected_files` è fornito, legge solo i file esplicitamente scelti (validati in sicurezza).
    - Altrimenti seleziona i file più rilevanti rispetto a `query_hint` fino a `max_repo_context_files`.
    """
    cfg = settings or get_settings()
    project, repo_path = resolve_authorized_repo_path(db, project_id, cfg)

    if selected_files:
        candidate_files: List[str] = []
        seen: set[str] = set()
        for raw_rel in selected_files:
            clean = raw_rel.strip().replace("\\", "/").lstrip("/")
            if not clean or ".." in Path(clean).parts or clean in seen:
                continue
            abs_file = (repo_path / clean).resolve()
            if abs_file.is_file() and is_safe_repo_file(abs_file, repo_path):
                try:
                    if abs_file.stat().st_size <= cfg.max_repo_file_bytes:
                        seen.add(clean)
                        candidate_files.append(clean)
                except OSError:
                    continue
            if len(candidate_files) >= cfg.max_repo_context_files:
                break
        rel_files = candidate_files
    else:
        all_safe = _list_repo_safe_files(repo_path, cfg.max_repo_context_files * 8, cfg.max_repo_file_bytes)
        ranked = _rank_files_by_relevance(all_safe, query_hint)
        rel_files = ranked[: cfg.max_repo_context_files]

    files_map: Dict[str, str] = {}
    for rel in rel_files:
        abs_file = (repo_path / rel).resolve()
        if not is_safe_repo_file(abs_file, repo_path):
            continue
        try:
            files_map[rel] = abs_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

    return RepoContext(project_id=project.id, project_name=project.name, files=files_map)


def build_isolated_unified_diff(
    repo_path: Path,
    proposed_files: Dict[str, str],
) -> IsolatedDiffResult:
    """Calcola un unified diff reale in un workspace temporaneo isolato senza toccare il repo originale."""
    if not proposed_files:
        return IsolatedDiffResult(diff="", files=[], lines_added=0, lines_removed=0, status="empty")

    diff_chunks: List[str] = []
    file_summaries: List[PatchFileSummary] = []
    total_added = 0
    total_removed = 0

    with tempfile.TemporaryDirectory(prefix="agentdebate_patch_") as tmp_dir:
        workspace = Path(tmp_dir) / "repo"
        shutil.copytree(
            repo_path,
            workspace,
            ignore=shutil.ignore_patterns(*IGNORED_DIRS, ".env", ".env.*"),
        )

        for raw_rel, new_content in proposed_files.items():
            rel = raw_rel.strip().replace("\\", "/").lstrip("/")
            if ".." in Path(rel).parts:
                continue
            target = (workspace / rel).resolve()
            if not _is_within_root(target, workspace):
                continue

            if target.exists():
                old_content = target.read_text(encoding="utf-8", errors="replace")
                status = "modified"
            else:
                old_content = ""
                status = "added"

            if old_content == new_content:
                continue

            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(new_content, encoding="utf-8")

            old_lines = old_content.splitlines(keepends=True)
            new_lines = new_content.splitlines(keepends=True)
            # Normalizza newline finale per unified diff leggibile
            if old_lines and not old_lines[-1].endswith("\n"):
                old_lines[-1] += "\n"
            if new_lines and not new_lines[-1].endswith("\n"):
                new_lines[-1] += "\n"

            udiff = list(
                difflib.unified_diff(
                    old_lines,
                    new_lines,
                    fromfile="/dev/null" if status == "added" else f"a/{rel}",
                    tofile=f"b/{rel}",
                    n=3,
                )
            )
            if not udiff:
                continue

            added = sum(1 for ln in udiff if ln.startswith("+") and not ln.startswith("+++"))
            removed = sum(1 for ln in udiff if ln.startswith("-") and not ln.startswith("---"))
            total_added += added
            total_removed += removed
            diff_chunks.append("".join(udiff))
            file_summaries.append(
                PatchFileSummary(path=rel, status=status, lines_added=added, lines_removed=removed)
            )

    if not diff_chunks:
        return IsolatedDiffResult(diff="", files=[], lines_added=0, lines_removed=0, status="empty")

    return IsolatedDiffResult(
        diff="\n".join(diff_chunks),
        files=file_summaries,
        lines_added=total_added,
        lines_removed=total_removed,
        status="proposed",
    )
