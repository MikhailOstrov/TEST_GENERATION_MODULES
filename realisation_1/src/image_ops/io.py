from __future__ import annotations

import base64
import re
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps


def load_image(path: Path, mode: str = "RGBA") -> Image.Image:
    image = Image.open(path)
    image = ImageOps.exif_transpose(image)
    if mode:
        image = image.convert(mode)
    return image


def save_image(image: Image.Image, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


def image_to_data_url(path: Path) -> str:
    suffix = path.suffix.lower().lstrip(".") or "png"
    mime = "jpeg" if suffix in {"jpg", "jpeg"} else suffix
    payload = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/{mime};base64,{payload}"


def image_from_data_url(data_url: str) -> Image.Image:
    match = re.match(r"^data:image/[^;]+;base64,(?P<data>.+)$", data_url, re.DOTALL)
    if not match:
        raise ValueError("Expected a base64 data URL.")
    raw = base64.b64decode(match.group("data"))
    return Image.open(BytesIO(raw)).convert("RGBA")


def image_to_png_bytes(image: Image.Image) -> bytes:
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
