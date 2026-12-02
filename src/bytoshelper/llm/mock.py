"""Local stand-in used when the service has no upstream credential."""

from __future__ import annotations

from typing import Any, AsyncIterator

from bytoshelper.llm.types import ChatResult, StreamEvent

DEMONSTRATION_REPLY = (
    "Bytos Helper is in demonstration mode. The language service on this "
    "computer is not configured yet, so I cannot plan a full SAP session or "
    "decide which tools to run. Start the service with a provider key to "
    "enable planning. The desktop app can still store connector credentials, "
    "and the service health check reports demonstration mode until then."
)


def _last_user_text(messages: list[dict[str, Any]]) -> str:
    for message in reversed(messages):
        if message.get("role") != "user":
            continue
        content = message.get("content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for part in content:
                if isinstance(part, dict) and part.get("type") == "text":
                    parts.append(str(part.get("text", "")))
            return "\n".join(parts)
    return ""


def _estimate(messages: list[dict[str, Any]], reply: str) -> tuple[int, int]:
    raw = 0
    for message in messages:
        raw += len(str(message.get("content", "")))
    prompt = max(1, raw // 4)
    completion = max(1, len(reply) // 4)
    return prompt, completion


class MockProvider:
    """Deterministic provider for tests and for a service with no key."""

    degraded = True

    def __init__(self, scripted: list[ChatResult] | None = None) -> None:
        self._scripted = list(scripted or [])

    async def acomplete(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> ChatResult:
        del model, tools, temperature, max_tokens
        if self._scripted:
            result = self._scripted.pop(0)
            result.degraded = True
            return result
        reply = DEMONSTRATION_REPLY
        prompt, completion = _estimate(messages, reply)
        return ChatResult(
            content=reply,
            prompt_tokens=prompt,
            completion_tokens=completion,
            estimated=True,
            degraded=True,
        )

    async def astream(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamEvent]:
        result = await self.acomplete(
            model=model,
            messages=messages,
            tools=tools,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        words = (result.content or "").split(" ")
        for index, word in enumerate(words):
            piece = word if index == len(words) - 1 else word + " "
            if piece:
                yield StreamEvent(type="delta", text=piece)
        for call in result.tool_calls:
            yield StreamEvent(
                type="tool_call_delta",
                tool_index=0,
                tool_id=call.id,
                tool_name=call.name,
                arguments_delta=call.arguments,
            )
        yield StreamEvent(
            type="usage",
            usage={
                "prompt_tokens": result.prompt_tokens,
                "completion_tokens": result.completion_tokens,
                "estimated": result.estimated,
            },
        )
