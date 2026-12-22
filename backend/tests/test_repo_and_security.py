"""Test di sicurezza: allowlist repository, blocco path traversal, file segreti e immutabilità working tree."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.services.repo_service import build_isolated_unified_diff, is_safe_repo_file


def test_secret_and_binary_files_are_blocked(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    safe_py = repo / "app.py"
    env_file = repo / ".env"
    key_file = repo / "private.key"
    outside = tmp_path / "outside.py"

    for f in (safe_py, env_file, key_file, outside):
        f.write_text("content", encoding="utf-8")

    assert is_safe_repo_file(safe_py, repo) is True
    assert is_safe_repo_file(env_file, repo) is False
    assert is_safe_repo_file(key_file, repo) is False
    assert is_safe_repo_file(outside, repo) is False


def test_isolated_diff_never_modifies_original_repository_and_blocks_traversal(tmp_path: Path) -> None:
    repo = tmp_path / "sample_repo"
    repo.mkdir()
    src = repo / "auth.py"
    original_content = "def ok():\n    return True\n"
    src.write_text(original_content, encoding="utf-8")

    result = build_isolated_unified_diff(
        repo,
        {
            "auth.py": "def ok():\n    return False\n",
            "../escape.py": "hacked = True\n",
        },
    )
    assert result.status == "proposed"
    assert [f.path for f in result.files] == ["auth.py"]
    assert not (tmp_path / "escape.py").exists()
    # Il file originale NON deve essere stato modificato
    assert src.read_text(encoding="utf-8") == original_content


def test_invalid_project_id_rejected_and_api_key_never_leaked(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LLM_API_KEY", "sk-super-secret-do-not-expose")
    get_settings.cache_clear()

    bad = client.post("/api/conversations", json={"title": "Test", "project_id": "../etc/passwd"})
    assert bad.status_code == 400

    for endpoint in ("/api/health", "/api/settings", "/api/agents", "/api/router/config"):
        resp = client.get(endpoint)
        assert resp.status_code == 200
        assert "sk-super-secret-do-not-expose" not in resp.text
