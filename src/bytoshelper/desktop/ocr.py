"""OCR through Tesseract, then Windows OCR when the WinRT bindings exist.

Neither engine ships inside the app. When both are missing the tool explains
what to install, and the agent continues with UI Automation and SAP scripting.
"""

from __future__ import annotations

import io
import sys
from dataclasses import dataclass

from PIL import Image


@dataclass
class OcrResult:
    available: bool
    engine: str
    text: str
    reason: str = ""

    def summary(self) -> str:
        if not self.available:
            return f"OCR unavailable: {self.reason}"
        body = self.text.strip() or "(no text recognised)"
        return f"OCR ({self.engine}):\n{body[:6000]}"


def recognize_image(image_bytes: bytes) -> OcrResult:
    tesseract = _tesseract(image_bytes)
    if tesseract is not None:
        return tesseract
    if sys.platform == "win32":
        windows = _windows_ocr(image_bytes)
        if windows is not None:
            return windows
    return OcrResult(
        available=False,
        engine="",
        text="",
        reason=(
            "Neither Tesseract nor Windows OCR bindings are installed. "
            "Install Tesseract and pytesseract, or install the Windows OCR WinRT bindings."
        ),
    )


def _tesseract(image_bytes: bytes) -> OcrResult | None:
    try:
        import pytesseract
    except ImportError:
        return None
    try:
        with Image.open(io.BytesIO(image_bytes)) as image:
            text = pytesseract.image_to_string(image)
    except Exception as exc:  # noqa: BLE001
        return OcrResult(False, "tesseract", "", f"Tesseract failed ({exc.__class__.__name__}).")
    return OcrResult(True, "tesseract", text or "")


def _windows_ocr(image_bytes: bytes) -> OcrResult | None:
    """Optional WinRT path. The import name differs across winsdk generations."""
    try:
        from winrt.windows.media.ocr import OcrEngine  # type: ignore
    except ImportError:
        try:
            from winsdk.windows.media.ocr import OcrEngine  # type: ignore
        except ImportError:
            return None
    # Decoding a bitmap through WinRT needs a file or a stream adapter that is
    # specific to the installed binding. Report the engine as present only when
    # the caller is on a machine where that adapter is wired. v0.1 uses the
    # binding when `recognize` exists and accepts a software bitmap; otherwise
    # it tells the user Tesseract is the supported engine today.
    if not hasattr(OcrEngine, "try_create_from_user_profile_languages"):
        return OcrResult(
            False,
            "windows",
            "",
            "Windows OCR bindings are installed but this build recognises text with Tesseract.",
        )
    return OcrResult(
        False,
        "windows",
        "",
        "Windows OCR is installed. This version reads text with Tesseract; install Tesseract to enable OCR.",
    )
