"""Read a trimmed Windows UI Automation tree. pywinauto is optional."""

from __future__ import annotations

import sys
from dataclasses import dataclass


@dataclass
class UiTreeResult:
    available: bool
    text: str
    reason: str = ""

    def summary(self) -> str:
        if not self.available:
            return f"UI Automation unavailable: {self.reason}"
        return self.text[:6000]


def read_ui_tree(
    *,
    title_contains: str | None = None,
    max_depth: int = 3,
    max_nodes: int = 80,
) -> UiTreeResult:
    if sys.platform != "win32":
        return UiTreeResult(False, "", "UI Automation is only available on Windows.")
    try:
        from pywinauto import Desktop  # type: ignore
    except ImportError:
        return UiTreeResult(False, "", "pywinauto is not installed.")
    try:
        desktop = Desktop(backend="uia")
        windows = desktop.windows()
    except Exception as exc:  # noqa: BLE001
        return UiTreeResult(False, "", f"Could not read the UI tree ({exc.__class__.__name__}).")

    needle = (title_contains or "").lower()
    lines: list[str] = []
    remaining = {"count": max_nodes}

    for window in windows:
        try:
            title = window.window_text() or ""
        except Exception:  # noqa: BLE001
            continue
        if needle and needle not in title.lower():
            continue
        lines.append(f"Window: {title}")
        _walk(window, lines, depth=1, max_depth=max_depth, remaining=remaining)
        if remaining["count"] <= 0:
            lines.append("… truncated")
            break
        if needle:
            break
    if not lines:
        return UiTreeResult(True, "No matching windows were found.", "ok")
    return UiTreeResult(True, "\n".join(lines), "ok")


def _walk(control: object, lines: list[str], depth: int, max_depth: int, remaining: dict[str, int]) -> None:
    if depth > max_depth or remaining["count"] <= 0:
        return
    try:
        children = control.children()  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return
    for child in children:
        if remaining["count"] <= 0:
            return
        remaining["count"] -= 1
        try:
            name = child.window_text() or ""
            control_type = child.element_info.control_type or ""
            auto_id = child.element_info.automation_id or ""
        except Exception:  # noqa: BLE001
            continue
        indent = "  " * depth
        extra = f" id={auto_id}" if auto_id else ""
        label = name.replace("\n", " ")[:120]
        lines.append(f"{indent}{control_type}: {label}{extra}".rstrip())
        _walk(child, lines, depth + 1, max_depth, remaining)


def foreground_window_title() -> str | None:
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        user32 = ctypes.windll.user32
        handle = user32.GetForegroundWindow()
        if not handle:
            return None
        length = user32.GetWindowTextLengthW(handle)
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(handle, buffer, length + 1)
        return buffer.value or None
    except Exception:  # noqa: BLE001
        return None
