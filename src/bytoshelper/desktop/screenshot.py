"""Primary-monitor capture via mss. Missing mss returns an unavailable result."""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image

from bytoshelper.desktop.images import downscale_image


@dataclass
class CaptureResult:
    available: bool
    reason: str
    width: int = 0
    height: int = 0
    jpeg: bytes = b""

    def summary(self) -> str:
        if not self.available:
            return f"Screenshot unavailable: {self.reason}"
        return (
            f"Captured the primary screen ({self.width}x{self.height}). "
            f"Downscaled JPEG is {len(self.jpeg)} bytes."
        )


def capture_primary_screen(
    *,
    max_width: int = 1024,
    max_height: int = 768,
    quality: int = 55,
) -> CaptureResult:
    try:
        import mss
    except ImportError:
        return CaptureResult(False, "The mss package is not installed.")
    try:
        with mss.mss() as grabber:
            monitor = grabber.monitors[1] if len(grabber.monitors) > 1 else grabber.monitors[0]
            shot = grabber.grab(monitor)
            image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            jpeg = downscale_image(
                buffer.getvalue(),
                max_width=max_width,
                max_height=max_height,
                quality=quality,
            )
            return CaptureResult(True, "ok", image.width, image.height, jpeg)
    except Exception as exc:  # noqa: BLE001 - display servers vary
        return CaptureResult(False, f"Could not capture the screen ({exc.__class__.__name__}).")
