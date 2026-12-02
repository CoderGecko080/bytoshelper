"""Provider interface. The service depends on this, not on a vendor SDK."""

from __future__ import annotations

from typing import Any, AsyncIterator, Protocol

from bytoshelper.llm.types import ChatResult, StreamEvent


class LLMProvider(Protocol):
    """Swappable language backend.

    `degraded` is true when the provider is a local stand-in because no
    upstream credential is configured. A failed live call is an error, not
    a silent switch into demonstration mode.
    """

    degraded: bool

    async def acomplete(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> ChatResult:
        """Return one assistant turn."""

    def astream(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamEvent]:
        """Yield stream events for the same kind of turn."""
