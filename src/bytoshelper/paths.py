"""Filesystem locations for logs, the database, and encrypted credentials."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_data_dir() -> Path:
    """Per-user data directory. Created by the caller when it needs to write."""
    if sys.platform == "win32":
        root = os.environ.get("APPDATA")
        if not root:
            root = str(Path.home() / "AppData" / "Roaming")
        return Path(root) / "Bytos" / "Helper"
    root = os.environ.get("XDG_DATA_HOME")
    if not root:
        root = str(Path.home() / ".local" / "share")
    return Path(root) / "bytos-helper"


def secrets_dir() -> Path:
    return app_data_dir() / "secrets"


def default_database_path() -> Path:
    return app_data_dir() / "bytos.db"


def action_log_path() -> Path:
    return app_data_dir() / "actions.jsonl"


def client_config_path() -> Path:
    return app_data_dir() / "client.json"


def dotenv_candidates() -> tuple[str, ...]:
    """Env files the service reads, in order. Process environment still wins."""
    candidates: list[Path] = []
    if is_frozen():
        candidates.append(Path(sys.executable).resolve().parent / ".env")
    candidates.append(Path.cwd() / ".env")
    return tuple(str(path) for path in candidates if path.is_file())
