"""Tool registry shared by the agent loop and the language request."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class ToolOutcome:
    text: str
    ok: bool = True
    images: list[bytes] | None = None
    image_data_url: str = ""


ToolHandler = Callable[[dict[str, Any]], ToolOutcome]


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    mutates: bool
    handler: ToolHandler


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def add(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ValueError(f"Duplicate tool {spec.name}")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def schemas(self) -> list[dict[str, Any]]:
        specs = []
        for spec in self._tools.values():
            specs.append(
                {
                    "type": "function",
                    "function": {
                        "name": spec.name,
                        "description": spec.description,
                        "parameters": spec.parameters,
                    },
                }
            )
        return specs

    def names(self) -> list[str]:
        return list(self._tools)


def parse_arguments(raw: Any) -> dict[str, Any]:
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        text = raw.strip() or "{}"
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise json.JSONDecodeError("Tool arguments must be an object", text, 0)
        return parsed
    raise json.JSONDecodeError("Tool arguments must be an object", str(raw), 0)


def object_schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }
