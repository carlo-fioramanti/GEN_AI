"""Patch Analyzer statico per unified diff.

Estrae segnali euristici trasparenti (numero file, linee aggiunte/rimosse,
file di test toccati, aree sensibili configurate, anomalie di parsing).
Le feature sono segnali euristici di rischio, non certificazioni di correttezza.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class PatchAnalysisResult:
    status: str  # analyzed|not_applicable|empty|malformed
    files_changed: int = 0
    file_paths: List[str] = field(default_factory=list)
    lines_added: int = 0
    lines_removed: int = 0
    total_changed_lines: int = 0
    test_files_touched: bool = False
    critical_files_touched: bool = False
    matched_sensitive_patterns: List[str] = field(default_factory=list)
    parse_warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def analyze_unified_diff(
    diff_text: Optional[str],
    sensitive_patterns: Optional[List[str]] = None,
    has_repository: bool = True,
) -> PatchAnalysisResult:
    """Analizza staticamente un unified diff gestendo assenza repo, patch vuote e diff malformati."""
    if not has_repository:
        return PatchAnalysisResult(status="not_applicable")

    if diff_text is None or not diff_text.strip():
        return PatchAnalysisResult(status="empty")

    patterns = [p.strip().lower() for p in (sensitive_patterns or []) if p.strip()]
    lines = diff_text.splitlines()

    file_paths: List[str] = []
    seen_files: set[str] = set()
    lines_added = 0
    lines_removed = 0
    hunk_count = 0
    warnings: List[str] = []

    for line in lines:
        if line.startswith("+++ "):
            raw_path = line[4:].strip().split("\t")[0]
            if raw_path != "/dev/null":
                clean = raw_path[2:] if raw_path.startswith("b/") else raw_path
                if clean and clean not in seen_files:
                    seen_files.add(clean)
                    file_paths.append(clean)
        elif line.startswith("--- "):
            continue
        elif line.startswith("@@ "):
            hunk_count += 1
        elif line.startswith("+"):
            lines_added += 1
        elif line.startswith("-"):
            lines_removed += 1

    if not file_paths or hunk_count == 0:
        warnings.append("Diff non valido o privo di intestazioni unified diff (+++ / @@).")
        return PatchAnalysisResult(
            status="malformed",
            files_changed=len(file_paths),
            file_paths=file_paths,
            lines_added=lines_added,
            lines_removed=lines_removed,
            total_changed_lines=lines_added + lines_removed,
            parse_warnings=warnings,
        )

    test_files_touched = any(
        "test" in path.lower() or path.lower().endswith(("_test.py", ".test.ts", ".test.tsx", ".spec.ts"))
        for path in file_paths
    )

    matched_patterns: List[str] = []
    for pattern in patterns:
        if any(pattern in path.lower() for path in file_paths):
            matched_patterns.append(pattern)

    return PatchAnalysisResult(
        status="analyzed",
        files_changed=len(file_paths),
        file_paths=file_paths,
        lines_added=lines_added,
        lines_removed=lines_removed,
        total_changed_lines=lines_added + lines_removed,
        test_files_touched=test_files_touched,
        critical_files_touched=bool(matched_patterns),
        matched_sensitive_patterns=matched_patterns,
        parse_warnings=warnings,
    )
