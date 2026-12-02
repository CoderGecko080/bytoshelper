"""Shared chat types used by every language provider."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class ChatResult:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated: bool = False
    degraded: bool = False

    def message(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"role": "assistant", "content": self.content or ""}
        if self.tool_calls:
            payload["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {"name": call.name, "arguments": call.arguments or "{}"},
                }
                for call in self.tool_calls
            ]
        return payload

    def usage(self) -> dict[str, int | bool]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "estimated": self.estimated,
        }


@dataclass
class StreamEvent:
    """One server-sent event from a provider stream.

    `type` is `delta`, `tool_call_delta`, `usage`, or `error`.
    """

    type: str
    text: str = ""
    tool_index: int | None = None
    tool_id: str = ""
    tool_name: str = ""
    arguments_delta: str = ""
    usage: dict[str, int | bool] | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"type": self.type}
        if self.type == "delta":
            payload["text"] = self.text
        elif self.type == "tool_call_delta":
            payload["index"] = self.tool_index
            if self.tool_id:
                payload["id"] = self.tool_id
            if self.tool_name:
                payload["name"] = self.tool_name
            if self.arguments_delta:
                payload["arguments"] = self.arguments_delta
        elif self.type == "usage" and self.usage is not None:
            payload["usage"] = self.usage
        elif self.type == "error":
            payload["message"] = self.message
        return payload
