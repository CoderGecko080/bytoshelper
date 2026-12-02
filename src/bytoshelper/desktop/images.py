"""Downscale screenshots so a vision turn stays small."""

from __future__ import annotations

import io

from PIL import Image

DEFAULT_MAX_WIDTH = 1024
DEFAULT_MAX_HEIGHT = 768
DEFAULT_QUALITY = 55


def downscale_image(
    data: bytes,
    *,
    max_width: int = DEFAULT_MAX_WIDTH,
    max_height: int = DEFAULT_MAX_HEIGHT,
    quality: int = DEFAULT_QUALITY,
) -> bytes:
    """Return a JPEG, resized so neither edge exceeds the given maximum."""
    with Image.open(io.BytesIO(data)) as image:
        converted = image.convert("RGB")
        converted.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        converted.save(buffer, format="JPEG", quality=quality, optimize=True)
        return buffer.getvalue()


def jpeg_data_url(jpeg: bytes) -> str:
    import base64

    encoded = base64.b64encode(jpeg).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"
