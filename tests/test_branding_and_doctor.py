from pathlib import Path

from bytoshelper.doctor import collect_capabilities, format_report

ROOT = Path(__file__).resolve().parents[1]
UI_PATHS = [
    ROOT / "src" / "bytoshelper" / "client",
    ROOT / "src" / "bytoshelper" / "agent" / "prompts.py",
]
BANNED = ("grok", "xai", "x.ai", "grok bot")


def test_the_product_surface_does_not_use_vendor_model_names():
    offenders = []
    for path in UI_PATHS:
        files = [path] if path.is_file() else path.rglob("*.py")
        for file in files:
            text = file.read_text(encoding="utf-8").lower()
            for word in BANNED:
                if word in text:
                    offenders.append(f"{file.relative_to(ROOT)} contains {word}")
    assert offenders == []


def test_doctor_report_uses_product_language():
    report = collect_capabilities(
        {
            "screenshot": lambda: False,
            "ocr": lambda: False,
            "ui_automation": lambda: False,
            "input": lambda: False,
            "sap_scripting": lambda: False,
            "qt": lambda: True,
            "keyring": lambda: False,
        }
    )
    text = format_report(report)
    assert "Bytos Helper capability check" in text
    assert "Chat window (PySide6): available" in text
    assert "SAP GUI Scripting: unavailable" in text
    assert "grok" not in text.lower()
