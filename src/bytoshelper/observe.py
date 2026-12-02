"""Text observation of the current desktop. Screenshots are a separate tool."""

from __future__ import annotations

from typing import Callable

from bytoshelper.desktop.uia import foreground_window_title
from bytoshelper.sap.recognize import classify_surface, looks_like_logon
from bytoshelper.sap.scripting import SapGuiAdapter


class DesktopObserver:
    def __init__(
        self,
        sap: SapGuiAdapter,
        title_provider: Callable[[], str | None] | None = None,
        url_provider: Callable[[], str | None] | None = None,
    ) -> None:
        self.sap = sap
        self.title_provider = title_provider or foreground_window_title
        self.url_provider = url_provider

    def observe(self) -> str:
        title = _safe(self.title_provider)
        url = _safe(self.url_provider) if self.url_provider else None
        surface = classify_surface(title or "", url)
        lines = [f"Surface: {surface.kind}"]
        lines.append(f"Window title: {title or 'unavailable'}")
        if url:
            lines.append(f"URL: {url}")
        if surface.transaction:
            lines.append(f"Transaction hint from the title: {surface.transaction}")
        if surface.fiori:
            lines.append(
                "This looks like SAP Fiori in a browser. Use the UI Automation tree of the browser window "
                "and keyboard navigation. Do not invent tile names."
            )
        if looks_like_logon(title or ""):
            lines.append("This looks like SAP Logon. Ask the user to sign in. Do not type a password.")
        try:
            lines.append(self.sap.status_text())
        except Exception as exc:  # noqa: BLE001
            lines.append(f"SAP GUI Scripting unavailable: {exc.__class__.__name__}")
        return "\n".join(lines)


def _safe(provider: Callable[[], str | None] | None) -> str | None:
    if provider is None:
        return None
    try:
        return provider()
    except Exception:  # noqa: BLE001
        return None
