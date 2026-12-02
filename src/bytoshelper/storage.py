"""SQLite storage for access tokens and usage events."""

from __future__ import annotations

import hashlib
import hmac
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from bytoshelper.errors import AuthenticationError

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    rpm INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usage_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_tokens INTEGER NOT NULL,
    completion_tokens INTEGER NOT NULL,
    estimated INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_usage_user ON usage_events(user_id);
"""


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class User:
    id: str
    name: str
    rpm: int


@dataclass
class UsageSummary:
    requests: int
    prompt_tokens: int
    completion_tokens: int
    by_model: list[dict[str, int | str]]


class Database:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def create_user(self, name: str, token: str, rpm: int) -> User:
        user = User(id=uuid.uuid4().hex, name=name, rpm=rpm)
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO users (id, name, token_hash, rpm, created_at) VALUES (?, ?, ?, ?, ?)",
                (user.id, user.name, hash_token(token), rpm, _utcnow()),
            )
        return user

    def ensure_bootstrap_user(self, token: str, rpm: int) -> None:
        if not token:
            return
        digest = hash_token(token)
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT id FROM users WHERE token_hash = ?", (digest,)).fetchone()
            if row is not None:
                return
            conn.execute(
                "INSERT INTO users (id, name, token_hash, rpm, created_at) VALUES (?, ?, ?, ?, ?)",
                (uuid.uuid4().hex, "local", digest, rpm, _utcnow()),
            )

    def authenticate(self, token: str) -> User:
        if not token:
            raise AuthenticationError("Missing access token")
        digest = hash_token(token)
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT id, name, rpm, token_hash FROM users WHERE token_hash = ?",
                (digest,),
            ).fetchone()
        if row is None or not hmac.compare_digest(row["token_hash"], digest):
            raise AuthenticationError("Invalid access token")
        return User(id=row["id"], name=row["name"], rpm=int(row["rpm"]))

    def record_usage(
        self,
        *,
        user_id: str,
        request_id: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        estimated: bool,
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO usage_events (
                    user_id, request_id, model, prompt_tokens, completion_tokens, estimated, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    request_id,
                    model,
                    int(prompt_tokens),
                    int(completion_tokens),
                    1 if estimated else 0,
                    _utcnow(),
                ),
            )

    def usage_summary(self, user_id: str) -> UsageSummary:
        with self._lock, self._connect() as conn:
            total = conn.execute(
                """
                SELECT COUNT(*) AS requests,
                       COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,
                       COALESCE(SUM(completion_tokens), 0) AS completion_tokens
                FROM usage_events WHERE user_id = ?
                """,
                (user_id,),
            ).fetchone()
            rows = conn.execute(
                """
                SELECT model,
                       COUNT(*) AS requests,
                       COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,
                       COALESCE(SUM(completion_tokens), 0) AS completion_tokens
                FROM usage_events WHERE user_id = ? GROUP BY model ORDER BY model
                """,
                (user_id,),
            ).fetchall()
        return UsageSummary(
            requests=int(total["requests"]),
            prompt_tokens=int(total["prompt_tokens"]),
            completion_tokens=int(total["completion_tokens"]),
            by_model=[
                {
                    "model": row["model"],
                    "requests": int(row["requests"]),
                    "prompt_tokens": int(row["prompt_tokens"]),
                    "completion_tokens": int(row["completion_tokens"]),
                }
                for row in rows
            ],
        )
