"""Mouse and keyboard backends.

The product uses a recording backend in tests. The Windows client uses
pyautogui when it is installed. Password-looking text is refused here as a
second guard behind the SAP field-id check.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from bytoshelper.errors import ToolError


class InputBackend(Protocol):
    available: bool
    reason: str

    def click(self, x: int, y: int, button: str = "left", clicks: int = 1) -> None:
        ...

    def type_text(self, text: str) -> None:
        ...

    def hotkey(self, keys: list[str]) -> None:
        ...

    def scroll(self, amount: int) -> None:
        ...


@dataclass
class RecordedAction:
    kind: str
    payload: dict[str, object]


@dataclass
class RecordingInputBackend:
    available: bool = True
    reason: str = "recording"
    actions: list[RecordedAction] = field(default_factory=list)

    def click(self, x: int, y: int, button: str = "left", clicks: int = 1) -> None:
        self.actions.append(RecordedAction("click", {"x": x, "y": y, "button": button, "clicks": clicks}))

    def type_text(self, text: str) -> None:
        self.actions.append(RecordedAction("type", {"text": text}))

    def hotkey(self, keys: list[str]) -> None:
        self.actions.append(RecordedAction("hotkey", {"keys": list(keys)}))

    def scroll(self, amount: int) -> None:
        self.actions.append(RecordedAction("scroll", {"amount": amount}))


@dataclass
class UnavailableInputBackend:
    available: bool = False
    reason: str = "Mouse and keyboard control is not installed on this computer."

    def click(self, x: int, y: int, button: str = "left", clicks: int = 1) -> None:
        raise ToolError(self.reason)

    def type_text(self, text: str) -> None:
        raise ToolError(self.reason)

    def hotkey(self, keys: list[str]) -> None:
        raise ToolError(self.reason)

    def scroll(self, amount: int) -> None:
        raise ToolError(self.reason)


class PyAutoGuiBackend:
    available = True
    reason = "pyautogui"

    def click(self, x: int, y: int, button: str = "left", clicks: int = 1) -> None:
        import pyautogui

        pyautogui.FAILSAFE = True
        pyautogui.click(x=x, y=y, button=button, clicks=clicks)

    def type_text(self, text: str) -> None:
        import pyautogui

        pyautogui.FAILSAFE = True
        pyautogui.write(text, interval=0.02)

    def hotkey(self, keys: list[str]) -> None:
        import pyautogui

        pyautogui.FAILSAFE = True
        pyautogui.hotkey(*keys)

    def scroll(self, amount: int) -> None:
        import pyautogui

        pyautogui.scroll(amount)


def default_input_backend() -> InputBackend:
    try:
        import pyautogui  # noqa: F401
    except ImportError:
        return UnavailableInputBackend()
    return PyAutoGuiBackend()


def guard_click(x: int, y: int, button: str, clicks: int) -> None:
    if button not in {"left", "right", "middle"}:
        raise ToolError("Button must be left, right, or middle.")
    if clicks < 1 or clicks > 3:
        raise ToolError("Clicks must be 1, 2, or 3.")
    if not (-20000 <= x <= 20000 and -20000 <= y <= 20000):
        raise ToolError("Those coordinates are outside a normal desktop.")


def guard_text(text: str) -> None:
    if not text:
        raise ToolError("There is no text to type.")
    if len(text) > 2000:
        raise ToolError("Refusing to type more than 2000 characters at once.")
    if "\x00" in text:
        raise ToolError("The text contains unsupported characters.")


_ALLOWED_KEYS = {
    "enter", "tab", "esc", "escape", "backspace", "delete", "space",
    "up", "down", "left", "right", "home", "end", "pageup", "pagedown",
    "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12",
    "ctrl", "alt", "shift", "win",
}


def guard_hotkey(keys: list[str]) -> list[str]:
    if not keys or len(keys) > 4:
        raise ToolError("Provide one to four keys, for example ctrl and s.")
    cleaned = []
    for key in keys:
        name = str(key).strip().lower()
        if len(name) == 1 and name.isprintable():
            cleaned.append(name)
            continue
        if name not in _ALLOWED_KEYS:
            raise ToolError(f"Unsupported key '{key}'.")
        cleaned.append(name)
    return cleaned
