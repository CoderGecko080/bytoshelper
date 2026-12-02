"""Approval rules. Reads proceed. Anything that can change data asks the user."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Protocol


@dataclass
class ActionProposal:
    tool_name: str
    arguments: dict[str, Any]
    summary: str
    mutates: bool


class Approver(Protocol):
    def approve(self, proposal: ActionProposal) -> bool:
        """Return true when the action may run."""


class ApprovalGate:
    """Auto-approve reads. Delegate mutations to a UI callback."""

    def __init__(self, on_mutate: Callable[[ActionProposal], bool]) -> None:
        self._on_mutate = on_mutate

    def approve(self, proposal: ActionProposal) -> bool:
        if not proposal.mutates:
            return True
        return bool(self._on_mutate(proposal))


def redact_arguments(arguments: dict[str, Any]) -> dict[str, Any]:
    hidden = ("password", "token", "secret", "api_key", "apikey", "credential")
    redacted: dict[str, Any] = {}
    for key, value in arguments.items():
        if any(part in key.lower() for part in hidden):
            redacted[key] = "••••"
        else:
            redacted[key] = value
    return redacted


def summarise_action(tool_name: str, arguments: dict[str, Any]) -> str:
    shown = redact_arguments(arguments)
    parts = [f"{key}={shown[key]}" for key in list(shown)[:6]]
    detail = ", ".join(parts)
    if detail:
        return f"{tool_name} ({detail})"
    return tool_name
