"""Agent loop: observe, plan, act, verify, until the model stops or the user does."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from bytoshelper.agent.log import ActionLog
from bytoshelper.agent.policy import ActionProposal, Approver, summarise_action
from bytoshelper.agent.prompts import SYSTEM_PROMPT
from bytoshelper.agent.stop import StopController
from bytoshelper.agent.tools import ToolRegistry, parse_arguments


class Planner(Protocol):
    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Return an assistant message dict, possibly with tool_calls."""


class Observer(Protocol):
    def observe(self) -> str:
        """Return a short text description of the current screen."""


@dataclass
class AgentRunResult:
    text: str
    steps: int
    stopped: bool
    degraded: bool = False
    log: list[Any] = field(default_factory=list)


class AgentLoop:
    def __init__(
        self,
        *,
        planner: Planner,
        tools: ToolRegistry,
        observer: Observer,
        approver: Approver,
        stop: StopController,
        action_log: ActionLog | None = None,
        max_steps: int = 8,
        vision: bool = False,
    ) -> None:
        self.planner = planner
        self.tools = tools
        self.observer = observer
        self.approver = approver
        self.stop = stop
        self.action_log = action_log or ActionLog()
        self.max_steps = max(1, max_steps)
        self.vision = vision

    def run(self, user_text: str, history: list[dict[str, Any]] | None = None) -> AgentRunResult:
        messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        for item in history or []:
            if item.get("role") in {"user", "assistant"}:
                messages.append({"role": item["role"], "content": item.get("content", "")})
        messages.append({"role": "user", "content": user_text})
        messages.append({"role": "user", "content": self._safe_observation()})

        final_text = ""
        degraded = False
        self._pending_image: bytes | None = None
        for step in range(1, self.max_steps + 1):
            if self.stop.is_stopped():
                return self._stopped(final_text, step - 1)
            turn = self.planner.complete(messages, self.tools.schemas())
            degraded = degraded or bool(turn.get("degraded"))
            assistant = {
                "role": "assistant",
                "content": turn.get("content") or "",
            }
            raw_calls = turn.get("tool_calls") or []
            if raw_calls:
                assistant["tool_calls"] = raw_calls
            messages.append(assistant)
            final_text = str(assistant["content"] or final_text)
            if not raw_calls:
                return AgentRunResult(
                    text=final_text,
                    steps=step,
                    stopped=False,
                    degraded=degraded,
                    log=list(self.action_log.entries),
                )
            for call in raw_calls:
                if self.stop.is_stopped():
                    return self._stopped(final_text, step)
                tool_message = self._execute(call)
                messages.append(tool_message)
            if self.stop.is_stopped():
                return self._stopped(final_text, step)
            messages.append(self._verification_message())

        return AgentRunResult(
            text=final_text or "I stopped because this task reached the step limit. Tell me how to continue.",
            steps=self.max_steps,
            stopped=False,
            degraded=degraded,
            log=list(self.action_log.entries),
        )

    def _stopped(self, text: str, steps: int) -> AgentRunResult:
        note = "Stopped before the task finished."
        combined = f"{text}\n\n{note}".strip() if text else note
        return AgentRunResult(
            text=combined,
            steps=steps,
            stopped=True,
            log=list(self.action_log.entries),
        )

    def _verification_message(self) -> dict[str, Any]:
        text = "Verification observation:\n" + self._safe_observation()
        image = self._pending_image
        self._pending_image = None
        if not image or not self.vision:
            return {"role": "user", "content": text}
        from bytoshelper.desktop.images import jpeg_data_url

        return {
            "role": "user",
            "content": [
                {"type": "text", "text": text},
                {"type": "image_url", "image_url": {"url": jpeg_data_url(image)}},
            ],
        }

    def _safe_observation(self) -> str:
        try:
            text = self.observer.observe() or "No screen details were available."
        except Exception as exc:  # noqa: BLE001 - observation must not kill the loop
            text = f"Screen observation failed ({exc.__class__.__name__})."
        return "Screen observation:\n" + text[:8000]

    def _execute(self, call: dict[str, Any]) -> dict[str, str]:
        function = call.get("function") or {}
        name = str(function.get("name") or call.get("name") or "")
        raw_args = function.get("arguments", call.get("arguments", "{}"))
        call_id = str(call.get("id") or "call_" + uuid.uuid4().hex[:12])
        try:
            arguments = parse_arguments(raw_args)
        except json.JSONDecodeError:
            arguments = {}
            result_text = "ERROR: The tool arguments were not valid JSON."
            self.action_log.add(
                tool_name=name,
                summary=name,
                mutates=False,
                approved=False,
                ok=False,
                detail=result_text,
            )
            return {"role": "tool", "tool_call_id": call_id, "content": result_text}

        spec = self.tools.get(name)
        if spec is None:
            result_text = f"ERROR: Unknown tool '{name}'."
            self.action_log.add(
                tool_name=name,
                summary=name,
                mutates=False,
                approved=False,
                ok=False,
                detail=result_text,
            )
            return {"role": "tool", "tool_call_id": call_id, "content": result_text}

        summary = summarise_action(name, arguments)
        proposal = ActionProposal(name, arguments, summary, spec.mutates)
        approved = True
        if spec.mutates:
            try:
                approved = self.approver.approve(proposal)
            except Exception as exc:  # noqa: BLE001
                approved = False
                result_text = f"ERROR: Approval failed ({exc.__class__.__name__})."
                self.action_log.add(
                    tool_name=name,
                    summary=summary,
                    mutates=True,
                    approved=False,
                    ok=False,
                    detail=result_text,
                )
                return {"role": "tool", "tool_call_id": call_id, "content": result_text}
        if spec.mutates and not approved:
            result_text = "DENIED: The user did not approve this action. Do not retry it."
            self.action_log.add(
                tool_name=name,
                summary=summary,
                mutates=True,
                approved=False,
                ok=False,
                detail=result_text,
            )
            return {"role": "tool", "tool_call_id": call_id, "content": result_text}

        if self.stop.is_stopped():
            result_text = "STOPPED: The user stopped the assistant before this action ran."
            self.action_log.add(
                tool_name=name,
                summary=summary,
                mutates=spec.mutates,
                approved=approved,
                ok=False,
                detail=result_text,
            )
            return {"role": "tool", "tool_call_id": call_id, "content": result_text}

        try:
            outcome = spec.handler(arguments)
            text = outcome.text
            ok = outcome.ok
            if outcome.images and self.vision:
                self._pending_image = outcome.images[0]
                text += "\nA downscaled screenshot will be attached for the vision model."
        except Exception as exc:  # noqa: BLE001
            text = f"ERROR: {exc.__class__.__name__}: {exc}"
            ok = False
        self.action_log.add(
            tool_name=name,
            summary=summary,
            mutates=spec.mutates,
            approved=approved,
            ok=ok,
            detail=text,
        )
        return {"role": "tool", "tool_call_id": call_id, "content": text[:12000]}
