"""Test di base per demo-auth-service."""

from datetime import datetime, timedelta, timezone

from auth import AuthService, TokenRecord
from utils import format_greeting, shortest_path_bfs


def test_format_greeting() -> None:
    assert format_greeting("  Marco ") == "Ciao, Marco!"
    assert format_greeting("") == "Ciao!"


def test_shortest_path_bfs() -> None:
    graph = {"A": ["B", "C"], "B": ["D"], "C": ["D"], "D": []}
    assert shortest_path_bfs(graph, "A", "D") == ["A", "B", "D"]


def test_validate_active_token() -> None:
    svc = AuthService()
    future = datetime.now(timezone.utc) + timedelta(hours=1)
    svc.register_token(TokenRecord(user_id="alice", token="valid_tok", expires_at=future))
    assert svc.validate_token("valid_tok") == "alice"
    assert svc.validate_token("") is None
