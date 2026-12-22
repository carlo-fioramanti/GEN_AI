"""Servizio di autenticazione dimostrativo per AgentDebate."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, Optional


@dataclass
class TokenRecord:
    user_id: str
    token: str
    expires_at: datetime
    revoked: bool = False


class AuthService:
    """Gestisce login e validazione session token in memoria."""

    def __init__(self) -> None:
        self._users: Dict[str, str] = {
            "alice": "hash_alice_secret",
            "bob": "hash_bob_secret",
        }
        self._tokens: Dict[str, TokenRecord] = {}

    def verify_password(self, username: str, password_hash: str) -> bool:
        expected = self._users.get(username)
        if expected is None:
            return False
        return expected == password_hash

    def register_token(self, record: TokenRecord) -> None:
        self._tokens[record.token] = record

    def validate_token(self, token: str, now: Optional[datetime] = None) -> Optional[str]:
        """Valida un token e restituisce user_id se valido.

        BUG NOTO (scenario demo): non controlla `record.expires_at` né `record.revoked`.
        """
        if not token:
            return None
        record = self._tokens.get(token)
        if record is None:
            return None
        return record.user_id

    def login(self, username: str, password_hash: str) -> Optional[str]:
        if not self.verify_password(username, password_hash):
            return None
        token = f"tok_{username}_{int(datetime.now(timezone.utc).timestamp())}"
        record = TokenRecord(
            user_id=username,
            token=token,
            expires_at=datetime.now(timezone.utc),
        )
        self.register_token(record)
        return token
