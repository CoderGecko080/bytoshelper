"""Planner that calls the Bytos Helper service. No provider key lives here."""

from __future__ import annotations

from typing import Any

import httpx

from bytoshelper.errors import ProviderError


class HttpPlanner:
    def __init__(
        self,
        base_url: str,
        token: str,
        model: str = "standard",
        *,
        client: httpx.Client | None = None,
        timeout: float = 120.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.model = model
        self._owns = client is None
        self._client = client or httpx.Client(timeout=timeout)

    def close(self) -> None:
        if self._owns:
            self._client.close()

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> dict[str, Any]:
        try:
            response = self._client.post(
                f"{self.base_url}/v1/chat/completions",
                headers={"Authorization": f"Bearer {self.token}"},
                json={
                    "model": self.model,
                    "messages": messages,
                    "tools": tools or None,
                    "stream": False,
                },
            )
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"Cannot reach the Bytos Helper service at {self.base_url}. Start it and check Settings.",
                503,
            ) from exc
        if response.status_code == 401:
            raise ProviderError("The service rejected the access token. Update it in Settings.", 401)
        if response.status_code == 429:
            raise ProviderError("The service rate limit was reached. Wait a moment and try again.", 429)
        if response.status_code >= 400:
            detail = _detail(response)
            raise ProviderError(detail or f"The service returned status {response.status_code}.", response.status_code)
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderError("The service returned a response that was not JSON.") from exc
        message = payload.get("message") or {"role": "assistant", "content": ""}
        if payload.get("degraded"):
            message["degraded"] = True
        usage = payload.get("usage") or {}
        message["usage"] = usage
        return message

    def health(self) -> dict[str, Any]:
        try:
            response = self._client.get(f"{self.base_url}/health")
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError):
            return {"status": "offline", "llm": "offline"}
        if not isinstance(data, dict):
            return {"status": "offline", "llm": "offline"}
        return data


def aggregate_sse(lines: list[str]) -> dict[str, Any]:
    """Fold the service's SSE stream into text, tool calls, and the done event.

    The desktop loop uses the non-streaming endpoint so tool calls stay atomic.
    This parser is what a streaming client, and the tests, use.
    """
    import json

    text: list[str] = []
    tools: dict[int, dict[str, str]] = {}
    done: dict[str, Any] = {}
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("data:"):
            continue
        raw = stripped[5:].strip()
        if not raw or raw == "[DONE]":
            continue
        event = json.loads(raw)
        kind = event.get("type")
        if kind == "delta":
            text.append(str(event.get("text") or ""))
        elif kind == "tool_call_delta":
            index = int(event.get("index") or 0)
            bucket = tools.setdefault(index, {"id": "", "name": "", "arguments": ""})
            if event.get("id"):
                bucket["id"] = str(event["id"])
            if event.get("name"):
                bucket["name"] = str(event["name"])
            if event.get("arguments"):
                bucket["arguments"] += str(event["arguments"])
        elif kind == "done":
            done = event
        elif kind == "error":
            raise ProviderError(str(event.get("message") or "The service stream failed."))
    return {
        "content": "".join(text),
        "tool_calls": [
            {
                "id": tools[index]["id"] or f"call_{index}",
                "type": "function",
                "function": {
                    "name": tools[index]["name"],
                    "arguments": tools[index]["arguments"] or "{}",
                },
            }
            for index in sorted(tools)
        ],
        "done": done,
    }


def _detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return ""
    detail = payload.get("detail") if isinstance(payload, dict) else ""
    if isinstance(detail, dict):
        return str(detail.get("message") or detail)
    return str(detail or "")
