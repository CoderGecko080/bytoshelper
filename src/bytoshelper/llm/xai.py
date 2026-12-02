"""Language provider that speaks the upstream chat-completions API.

The desktop client never constructs this object and never sees the key.
"""

from __future__ import annotations

import json
from typing import Any, AsyncIterator

import httpx

from bytoshelper.errors import ProviderError
from bytoshelper.llm.types import ChatResult, StreamEvent, ToolCall


def _parse_tool_calls(raw_calls: list[dict[str, Any]] | None) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for index, raw in enumerate(raw_calls or []):
        function = raw.get("function") or {}
        calls.append(
            ToolCall(
                id=str(raw.get("id") or f"call_{index}"),
                name=str(function.get("name") or ""),
                arguments=str(function.get("arguments") or "{}"),
            )
        )
    return calls


def accumulate_tool_deltas(events: list[StreamEvent]) -> list[ToolCall]:
    """Fold streamed tool-call fragments into complete calls."""
    buckets: dict[int, dict[str, str]] = {}
    for event in events:
        if event.type != "tool_call_delta" or event.tool_index is None:
            continue
        bucket = buckets.setdefault(
            event.tool_index, {"id": "", "name": "", "arguments": ""}
        )
        if event.tool_id:
            bucket["id"] = event.tool_id
        if event.tool_name:
            bucket["name"] = event.tool_name
        bucket["arguments"] += event.arguments_delta
    calls: list[ToolCall] = []
    for index in sorted(buckets):
        bucket = buckets[index]
        calls.append(
            ToolCall(
                id=bucket["id"] or f"call_{index}",
                name=bucket["name"],
                arguments=bucket["arguments"] or "{}",
            )
        )
    return calls


class XaiProvider:
    """HTTP client for the upstream OpenAI-compatible chat API."""

    degraded = False

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.x.ai/v1",
        client: httpx.AsyncClient | None = None,
        timeout: float = 120.0,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=timeout)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    def _body(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        temperature: float | None,
        max_tokens: int | None,
        stream: bool,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": stream,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        if temperature is not None:
            body["temperature"] = temperature
        if max_tokens is not None:
            body["max_tokens"] = max_tokens
        if stream:
            body["stream_options"] = {"include_usage": True}
        return body

    async def acomplete(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> ChatResult:
        try:
            response = await self._client.post(
                f"{self._base_url}/chat/completions",
                headers=self._headers(),
                json=self._body(
                    model=model,
                    messages=messages,
                    tools=tools,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    stream=False,
                ),
            )
        except httpx.TimeoutException as exc:
            raise ProviderError("The language provider timed out.", 504) from exc
        except httpx.HTTPError as exc:
            raise ProviderError("The language provider is unreachable.", 503) from exc
        self._raise_for_status(response)
        try:
            payload = response.json()
            choice = payload["choices"][0]["message"]
            usage = payload.get("usage") or {}
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ProviderError("The language provider returned an unexpected response.") from exc
        return ChatResult(
            content=str(choice.get("content") or ""),
            tool_calls=_parse_tool_calls(choice.get("tool_calls")),
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            estimated=False,
            degraded=False,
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
        try:
            async with self._client.stream(
                "POST",
                f"{self._base_url}/chat/completions",
                headers=self._headers(),
                json=self._body(
                    model=model,
                    messages=messages,
                    tools=tools,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    stream=True,
                ),
            ) as response:
                if response.status_code >= 400:
                    body = await response.aread()
                    self._raise_for_status_bytes(response.status_code, body)
                async for line in response.aiter_lines():
                    for event in _parse_upstream_sse_line(line):
                        yield event
        except ProviderError:
            raise
        except httpx.TimeoutException as exc:
            raise ProviderError("The language provider timed out.", 504) from exc
        except httpx.HTTPError as exc:
            raise ProviderError("The language provider is unreachable.", 503) from exc

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        XaiProvider._raise_for_status_bytes(response.status_code, response.content)

    @staticmethod
    def _raise_for_status_bytes(status_code: int, body: bytes) -> None:
        # Do not include the response body. It can echo request details.
        if status_code in {401, 403}:
            raise ProviderError("The language provider rejected the service credentials.", 502)
        if status_code == 429:
            raise ProviderError("The language provider is rate limiting the service.", 503)
        if status_code >= 500:
            raise ProviderError("The language provider returned a server error.", 502)
        raise ProviderError("The language provider rejected the request.", 502)


def _parse_upstream_sse_line(line: str) -> list[StreamEvent]:
    text = line.strip()
    if not text or text.startswith(":") or not text.startswith("data:"):
        return []
    data = text[5:].strip()
    if data == "[DONE]":
        return []
    try:
        payload = json.loads(data)
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, dict):
        return []
    return _events_from_payload(payload)


def _events_from_payload(payload: dict[str, Any]) -> list[StreamEvent]:
    usage = payload.get("usage")
    choices = payload.get("choices") or []
    if not choices:
        if usage:
            return [
                StreamEvent(
                    type="usage",
                    usage={
                        "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                        "completion_tokens": int(usage.get("completion_tokens") or 0),
                        "estimated": False,
                    },
                )
            ]
        return []
    delta = (choices[0] or {}).get("delta") or {}
    events: list[StreamEvent] = []
    content = delta.get("content")
    if content:
        events.append(StreamEvent(type="delta", text=str(content)))
    for raw in delta.get("tool_calls") or []:
        function = (raw or {}).get("function") or {}
        events.append(
            StreamEvent(
                type="tool_call_delta",
                tool_index=int((raw or {}).get("index") or 0),
                tool_id=str((raw or {}).get("id") or ""),
                tool_name=str(function.get("name") or ""),
                arguments_delta=str(function.get("arguments") or ""),
            )
        )
    if usage and not events:
        events.append(
            StreamEvent(
                type="usage",
                usage={
                    "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                    "completion_tokens": int(usage.get("completion_tokens") or 0),
                    "estimated": False,
                },
            )
        )
    return events
