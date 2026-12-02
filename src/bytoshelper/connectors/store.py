"""Credential storage.

Windows uses Credential Manager through keyring. If that backend is missing
or refuses the write, values are stored in a Fernet-encrypted file under the
per-user data directory. Tools never receive the raw secrets back.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Protocol

from bytoshelper.errors import ToolError
from bytoshelper.paths import secrets_dir

SERVICE_NAME = "Bytos Helper"
CONNECTORS = ("jira", "servicenow", "backend-token")


class SecretBackend(Protocol):
    def get(self, service: str, name: str) -> str | None:
        ...

    def set(self, service: str, name: str, value: str) -> None:
        ...

    def delete(self, service: str, name: str) -> None:
        ...


class MemorySecretBackend:
    def __init__(self) -> None:
        self.values: dict[tuple[str, str], str] = {}

    def get(self, service: str, name: str) -> str | None:
        return self.values.get((service, name))

    def set(self, service: str, name: str, value: str) -> None:
        self.values[(service, name)] = value

    def delete(self, service: str, name: str) -> None:
        self.values.pop((service, name), None)


class KeyringSecretBackend:
    def get(self, service: str, name: str) -> str | None:
        import keyring

        return keyring.get_password(service, name)

    def set(self, service: str, name: str, value: str) -> None:
        import keyring

        keyring.set_password(service, name, value)

    def delete(self, service: str, name: str) -> None:
        import keyring

        try:
            keyring.delete_password(service, name)
        except keyring.errors.PasswordDeleteError:
            return


class FileSecretBackend:
    """Encrypted file fallback. The Fernet key stays beside the ciphertext."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or secrets_dir()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.key_path = self.directory / "local.key"
        self.data_path = self.directory / "connectors.bin"

    def get(self, service: str, name: str) -> str | None:
        return self._load().get(service, {}).get(name)

    def set(self, service: str, name: str, value: str) -> None:
        data = self._load()
        data.setdefault(service, {})[name] = value
        self._save(data)

    def delete(self, service: str, name: str) -> None:
        data = self._load()
        bucket = data.get(service, {})
        bucket.pop(name, None)
        self._save(data)

    def _fernet(self):
        from cryptography.fernet import Fernet

        if not self.key_path.exists():
            self.key_path.write_bytes(Fernet.generate_key())
            try:
                self.key_path.chmod(0o600)
            except OSError:
                pass
        return Fernet(self.key_path.read_bytes())

    def _load(self) -> dict[str, dict[str, str]]:
        if not self.data_path.exists():
            return {}
        raw = self._fernet().decrypt(self.data_path.read_bytes())
        parsed = json.loads(raw.decode("utf-8"))
        if not isinstance(parsed, dict):
            return {}
        return parsed

    def _save(self, data: dict[str, Any]) -> None:
        token = self._fernet().encrypt(json.dumps(data).encode("utf-8"))
        self.data_path.write_bytes(token)


def keyring_is_usable() -> bool:
    try:
        import keyring
        from keyring.backends.fail import Keyring as FailKeyring
    except Exception:  # noqa: BLE001
        return False
    try:
        current = keyring.get_keyring()
    except Exception:  # noqa: BLE001
        return False
    return not isinstance(current, FailKeyring)


class CredentialStore:
    def __init__(self, backend: SecretBackend | None = None) -> None:
        self.backend = backend or _default_backend()

    def save(self, name: str, payload: dict[str, Any]) -> None:
        if name not in CONNECTORS:
            raise ToolError(f"Unknown credential slot '{name}'.")
        raw = json.dumps(payload, separators=(",", ":"))
        if len(raw) > 4000:
            raise ToolError("That credential is too large to store.")
        self.backend.set(SERVICE_NAME, name, raw)

    def load(self, name: str) -> dict[str, Any] | None:
        raw = self.backend.get(SERVICE_NAME, name)
        if not raw:
            return None
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return None
        if not isinstance(parsed, dict):
            return None
        return parsed

    def configured(self) -> dict[str, bool]:
        return {name: self.load(name) is not None for name in CONNECTORS}

    def delete(self, name: str) -> None:
        self.backend.delete(SERVICE_NAME, name)


def _default_backend() -> SecretBackend:
    """Prefer Credential Manager, and fall back when that backend cannot be read."""
    if keyring_is_usable():
        backend = KeyringSecretBackend()
        try:
            backend.get(SERVICE_NAME, "probe")
        except Exception:  # noqa: BLE001 - a broken keyring should not block the app
            return FileSecretBackend()
        return backend
    return FileSecretBackend()
