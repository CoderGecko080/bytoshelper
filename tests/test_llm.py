import json

import httpx
import pytest

from bytoshelper.config import Settings, resolve_model_alias
from bytoshelper.llm.factory import build_provider
from bytoshelper.llm.mock import MockProvider
from bytoshelper.llm.types import ChatResult, StreamEvent, ToolCall
from bytoshelper.llm.xai import XaiProvider, accumulate_tool_deltas


def test_factory_uses_the_mock_until_a_key_exists():
    assert build_provider(Settings(xai_api_key="")).degraded is True
    assert build_provider(Settings(xai_api_key="   ")).degraded is True
    live = build_provider(Settings(xai_api_key="present"))
    assert live.degraded is False
    assert isinstance(live, XaiProvider)


def test_public_model_names_do_not_accept_an_upstream_id():
    settings = Settings(xai_model="grok-4", xai_vision_model="grok-2-vision-1212")
    assert resolve_model_alias(settings, "standard") == "grok-4"
    assert resolve_model_alias(settings, "vision") == "grok-2-vision-1212"
    assert resolve_model_alias(settings, "bytos-vision") == "grok-2-vision-1212"
    with pytest.raises(ValueError):
        resolve_model_alias(settings, "grok-4")


@pytest.mark.asyncio
async def test_mock_stream_and_scripted_tool_call():
    provider = MockProvider(
        scripted=[
            ChatResult(
                content="Checking",
                tool_calls=[ToolCall(id="call_1", name="sap_status", arguments="{}")],
                prompt_tokens=4,
                completion_tokens=2,
            )
        ]
    )
    events = []
    async for event in provider.astream(model="ignored", messages=[{"role": "user", "content": "status"}]):
        events.append(event)
    assert any(event.type == "delta" for event in events)
    assert accumulate_tool_deltas(events)[0].name == "sap_status"
    assert any(event.type == "usage" for event in events)


@pytest.mark.asyncio
async def test_xai_complete_and_stream_parse_without_a_network():
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if body["stream"]:
            chunks = [
                'data: {"choices":[{"delta":{"content":"Ready"}}]}',
                "",
                'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_9","function":{"name":"sap_status","arguments":"{\\"a\\":"}}]}}]}',
                "",
                'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"1}"}}]}}]}',
                "",
                'data: {"usage":{"prompt_tokens":8,"completion_tokens":5}}',
                "",
                "data: [DONE]",
                "",
            ]
            return httpx.Response(200, content="\n".join(chunks).encode())
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Done",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {"name": "excel_read", "arguments": "{\"path\":\"book.xlsx\"}"},
                                }
                            ],
                        }
                    }
                ],
                "usage": {"prompt_tokens": 6, "completion_tokens": 3},
            },
        )

    provider = XaiProvider(api_key="test-key", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    result = await provider.acomplete(model="grok-4", messages=[{"role": "user", "content": "read the sheet"}])
    assert result.tool_calls[0].name == "excel_read"
    assert result.prompt_tokens == 6
    events: list[StreamEvent] = []
    async for event in provider.astream(model="grok-4", messages=[{"role": "user", "content": "go"}]):
        events.append(event)
    assert "".join(event.text for event in events if event.type == "delta") == "Ready"
    call = accumulate_tool_deltas(events)[0]
    assert call.name == "sap_status"
    assert json.loads(call.arguments) == {"a": 1}
    await provider.aclose()
