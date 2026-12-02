"""Non-secret client preferences. Secrets stay in the credential store."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

from bytoshelper.paths import client_config_path


@dataclass
class ClientConfig:
    backend_url: str = "http://127.0.0.1:8787"
    model: str = "standard"

    @classmethod
    def load(cls) -> "ClientConfig":
        path = client_config_path()
        if not path.is_file():
            return cls()
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()
        model = str(payload.get("model") or "standard")
        if model not in {"standard", "vision"}:
            model = "standard"
        return cls(backend_url=str(payload.get("backend_url") or cls.backend_url), model=model)

    def save(self) -> None:
        path = client_config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
