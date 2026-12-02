import io

from PIL import Image

from bytoshelper.agent.log import ActionLog
from bytoshelper.agent.loop import AgentLoop
from bytoshelper.agent.policy import ApprovalGate
from bytoshelper.agent.prompts import SYSTEM_PROMPT
from bytoshelper.agent.stop import StopController
from bytoshelper.agent.tools import ToolOutcome, ToolRegistry, ToolSpec, object_schema


class ScriptedPlanner:
    def __init__(self, turns):
        self.turns = list(turns)
        self.seen = []

    def complete(self, messages, tools):
        self.seen.append([dict(message) for message in messages])
        return self.turns.pop(0)


class StaticObserver:
    def observe(self):
        return "Surface: sap_gui\nTransaction: VA01\nStatus bar: -"


def _loop(planner, handler_box, approver, stop=None, vision=False, max_steps=8, log=None):
    registry = ToolRegistry()
    registry.add(
        ToolSpec(
            name="sap_set_field",
            description="set",
            parameters=object_schema({"field_id": {"type": "string"}, "value": {"type": "string"}}, ["field_id", "value"]),
            mutates=True,
            handler=handler_box["mutate"],
        )
    )
    registry.add(
        ToolSpec(
            name="sap_status",
            description="read",
            parameters=object_schema({}),
            mutates=False,
            handler=handler_box["read"],
        )
    )
    registry.add(
        ToolSpec(
            name="capture_screen",
            description="shot",
            parameters=object_schema({}),
            mutates=False,
            handler=handler_box["shot"],
        )
    )
    return AgentLoop(
        planner=planner,
        tools=registry,
        observer=StaticObserver(),
        approver=approver,
        stop=stop or StopController(),
        action_log=log or ActionLog(),
        max_steps=max_steps,
        vision=vision,
    )


def test_system_prompt_is_sap_specific_and_unbranded_as_a_vendor_model():
    lowered = SYSTEM_PROMPT.lower()
    assert "sap gui" in lowered
    assert "fiori" in lowered
    assert "f4" in lowered
    assert "status bar" in lowered
    assert "transaction" in lowered
    assert "password" in lowered
    assert "grok" not in lowered
    assert "xai" not in lowered


def test_mutation_requires_approval_and_read_does_not():
    calls = []

    def mutate(args):
        calls.append(("mutate", args))
        return ToolOutcome("set")

    def read(args):
        calls.append(("read", args))
        return ToolOutcome("status ok")

    def shot(args):
        return ToolOutcome("no image")

    planner = ScriptedPlanner(
        [
            {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_read",
                        "type": "function",
                        "function": {"name": "sap_status", "arguments": "{}"},
                    },
                    {
                        "id": "call_set",
                        "type": "function",
                        "function": {
                            "name": "sap_set_field",
                            "arguments": {"field_id": "wnd[0]/usr/ctxtVBAK-AUART", "value": "OR"},
                        },
                    },
                ],
            },
            {"content": "Order type is OR. Status bar is clear."},
        ]
    )
    proposals = []

    def on_mutate(proposal):
        proposals.append(proposal)
        return True

    result = _loop(planner, {"mutate": mutate, "read": read, "shot": shot}, ApprovalGate(on_mutate)).run(
        "Set the order type to OR"
    )
    assert [item[0] for item in calls] == ["read", "mutate"]
    assert len(proposals) == 1
    assert proposals[0].tool_name == "sap_set_field"
    assert "OR" in proposals[0].summary
    assert result.stopped is False
    assert "Order type" in result.text
    assert result.steps == 2
    assert any(entry.approved and entry.ok for entry in result.log)


def test_denied_action_does_not_run():
    ran = []

    def mutate(args):
        ran.append(args)
        return ToolOutcome("should not happen")

    planner = ScriptedPlanner(
        [
            {
                "content": "I need to post this.",
                "tool_calls": [
                    {
                        "id": "call_set",
                        "type": "function",
                        "function": {"name": "sap_set_field", "arguments": "{\"field_id\":\"wnd[0]/usr/txtX\",\"value\":\"1\"}"},
                    }
                ],
            },
            {"content": "I did not change the document."},
        ]
    )
    result = _loop(
        planner,
        {"mutate": mutate, "read": lambda args: ToolOutcome("ok"), "shot": lambda args: ToolOutcome("ok")},
        ApprovalGate(lambda proposal: False),
    ).run("Post the invoice")
    assert ran == []
    assert "did not change" in result.text
    assert result.log[0].approved is False


def test_stop_interrupts_before_tools_run():
    stop = StopController()
    stop.request_stop()
    planner = ScriptedPlanner([{"content": "should not be asked", "tool_calls": []}])
    result = _loop(
        planner,
        {"mutate": lambda args: ToolOutcome("no"), "read": lambda args: ToolOutcome("no"), "shot": lambda args: ToolOutcome("no")},
        ApprovalGate(lambda proposal: True),
        stop=stop,
    ).run("Do the thing")
    assert result.stopped is True
    assert planner.seen == []
    assert "Stopped" in result.text


def test_step_limit():
    def always_tool(messages, tools):
        return {
            "content": "",
            "tool_calls": [
                {"id": "call_x", "type": "function", "function": {"name": "sap_status", "arguments": "{}"}}
            ],
        }

    class Planner:
        def complete(self, messages, tools):
            return always_tool(messages, tools)

    result = _loop(
        Planner(),
        {"mutate": lambda args: ToolOutcome("no"), "read": lambda args: ToolOutcome("ok"), "shot": lambda args: ToolOutcome("ok")},
        ApprovalGate(lambda proposal: True),
        max_steps=2,
    ).run("Keep going")
    assert result.steps == 2
    assert "step limit" in result.text


def test_vision_attaches_one_downscaled_image_after_the_tool_result():
    buffer = io.BytesIO()
    Image.new("RGB", (20, 10), "white").save(buffer, format="JPEG")
    jpeg = buffer.getvalue()

    def shot(args):
        return ToolOutcome("Captured", images=[jpeg])

    planner = ScriptedPlanner(
        [
            {
                "content": "",
                "tool_calls": [
                    {"id": "call_shot", "type": "function", "function": {"name": "capture_screen", "arguments": "{}"}}
                ],
            },
            {"content": "I can see the screen."},
        ]
    )
    loop = _loop(
        planner,
        {"mutate": lambda args: ToolOutcome("no"), "read": lambda args: ToolOutcome("no"), "shot": shot},
        ApprovalGate(lambda proposal: True),
        vision=True,
    )
    result = loop.run("What is on the screen?")
    verification = planner.seen[1][-1]
    assert isinstance(verification["content"], list)
    assert verification["content"][1]["type"] == "image_url"
    assert verification["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert "I can see the screen" in result.text


def test_action_log_writes_jsonl(tmp_path):
    path = tmp_path / "actions.jsonl"
    log = ActionLog(path)
    log.add(tool_name="sap_status", summary="sap_status", mutates=False, approved=True, ok=True, detail="ok")
    text = path.read_text(encoding="utf-8")
    assert "sap_status" in text
