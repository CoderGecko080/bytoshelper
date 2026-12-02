"""Append-only action log. The UI shows the same entries."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass
class LogEntry:
    timestamp: str
    tool_name: str
    summary: str
    mutates: bool
    approved: bool
    ok: bool
    detail: str

    def line(self) -> str:
        mark = "ok" if self.ok else "failed"
        if self.mutates and not self.approved:
            mark = "denied"
        return f"{self.timestamp} {mark} {self.summary}"


class ActionLog:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self.entries: list[LogEntry] = []
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)

    def add(
        self,
        *,
        tool_name: str,
        summary: str,
        mutates: bool,
        approved: bool,
        ok: bool,
        detail: str,
    ) -> LogEntry:
        entry = LogEntry(
            timestamp=datetime.now(timezone.utc).strftime("%H:%M:%S"),
            tool_name=tool_name,
            summary=summary,
            mutates=mutates,
            approved=approved,
            ok=ok,
            detail=detail[:2000],
        )
        self.entries.append(entry)
        if self.path is not None:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(asdict(entry)) + "\n")
        return entry
