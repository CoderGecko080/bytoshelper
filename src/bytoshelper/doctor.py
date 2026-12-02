"""Report which desktop capabilities this computer can use."""

from __future__ import annotations

import sys
from typing import Callable


def collect_capabilities(
    probes: dict[str, Callable[[], bool]] | None = None,
) -> dict[str, bool]:
    checks = probes or _default_probes()
    report: dict[str, bool] = {"windows": sys.platform == "win32"}
    for name, probe in checks.items():
        try:
            report[name] = bool(probe())
        except Exception:  # noqa: BLE001
            report[name] = False
    return report


def format_report(report: dict[str, bool]) -> str:
    labels = {
        "windows": "Windows desktop",
        "screenshot": "Screenshots (mss)",
        "ocr": "OCR (Tesseract)",
        "ui_automation": "UI Automation (pywinauto)",
        "input": "Mouse and keyboard (pyautogui)",
        "sap_scripting": "SAP GUI Scripting",
        "qt": "Chat window (PySide6)",
        "keyring": "Credential Manager (keyring)",
    }
    lines = ["Bytos Helper capability check"]
    for key, label in labels.items():
        if key not in report:
            continue
        state = "available" if report[key] else "unavailable"
        lines.append(f"- {label}: {state}")
    return "\n".join(lines)


def _default_probes() -> dict[str, Callable[[], bool]]:
    def screenshot() -> bool:
        import mss  # noqa: F401

        return True

    def ocr() -> bool:
        import pytesseract  # noqa: F401

        return True

    def ui_automation() -> bool:
        if sys.platform != "win32":
            return False
        import pywinauto  # noqa: F401

        return True

    def mouse() -> bool:
        import pyautogui  # noqa: F401

        return True

    def sap() -> bool:
        from bytoshelper.sap.scripting import WindowsSapConnector

        if sys.platform != "win32":
            return False
        ok, _reason = WindowsSapConnector().available()
        return ok

    def qt() -> bool:
        import PySide6  # noqa: F401

        return True

    def keyring_probe() -> bool:
        from bytoshelper.connectors.store import keyring_is_usable

        return keyring_is_usable()

    return {
        "screenshot": screenshot,
        "ocr": ocr,
        "ui_automation": ui_automation,
        "input": mouse,
        "sap_scripting": sap,
        "qt": qt,
        "keyring": keyring_probe,
    }


def main() -> None:
    print(format_report(collect_capabilities()))


if __name__ == "__main__":
    main()
