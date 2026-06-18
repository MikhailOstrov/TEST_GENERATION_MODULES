from __future__ import annotations

import base64
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageOps


def load_image(path: Path) -> Image.Image:
    return ImageOps.exif_transpose(Image.open(path)).convert("RGBA")


def save_image(image: Image.Image, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


def fit_max_side(image: Image.Image, max_side: int) -> Image.Image:
    working = image.convert("RGBA")
    side = max(working.size)
    if side <= max_side:
        return working
    scale = max_side / float(side)
    return working.resize(
        (round(working.width * scale), round(working.height * scale)),
        Image.Resampling.LANCZOS,
    )


def flatten_transparency(
    image: Image.Image,
    background: tuple[int, int, int, int] = (255, 255, 255, 255),
) -> Image.Image:
    working = image.convert("RGBA")
    if working.getextrema()[3] == (255, 255):
        return working
    canvas = Image.new("RGBA", working.size, background)
    canvas.alpha_composite(working)
    return canvas


def fit_to_size(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    working = image.convert("RGBA")
    if working.size == size:
        return working
    return ImageOps.fit(working, size, method=Image.Resampling.LANCZOS)


def expand_bbox(
    bbox: tuple[float, float, float, float],
    amount: float,
) -> tuple[float, float, float, float]:
    x1, y1, x2, y2 = bbox
    return (
        max(0.0, x1 - amount),
        max(0.0, y1 - amount),
        min(1.0, x2 + amount),
        min(1.0, y2 + amount),
    )


def normalized_to_pixels(
    bbox: tuple[float, float, float, float],
    size: tuple[int, int],
) -> tuple[int, int, int, int]:
    width, height = size
    x1, y1, x2, y2 = bbox
    return (
        int(round(x1 * width)),
        int(round(y1 * height)),
        int(round(x2 * width)),
        int(round(y2 * height)),
    )


def crop_by_bbox(
    image: Image.Image,
    bbox: tuple[float, float, float, float],
    *,
    expand: float = 0.0,
) -> Image.Image:
    return image.crop(normalized_to_pixels(expand_bbox(bbox, expand), image.size))


def diff_image(a: Image.Image, b: Image.Image) -> Image.Image:
    diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
    return ImageOps.autocontrast(diff).convert("RGBA")


def diff_metrics(a: Image.Image, b: Image.Image) -> dict[str, float]:
    diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
    hist = diff.histogram()
    total = a.width * a.height
    changed = 0
    means = []
    for channel in range(3):
        offset = channel * 256
        means.append(sum(value * hist[offset + value] for value in range(256)) / total)
    for value in range(1, 256):
        changed += hist[value] + hist[256 + value] + hist[512 + value]
    return {
        "mean_abs_diff_r": means[0],
        "mean_abs_diff_g": means[1],
        "mean_abs_diff_b": means[2],
        "changed_channel_ratio": changed / float(total * 3),
    }


def make_debug_sheet(
    items: list[tuple[str, Image.Image]],
    *,
    thumb_size: tuple[int, int] = (340, 300),
    columns: int = 3,
) -> Image.Image:
    if not items:
        return Image.new("RGBA", thumb_size, (245, 245, 245, 255))
    label_height = 30
    rows = (len(items) + columns - 1) // columns
    sheet = Image.new(
        "RGBA",
        (columns * thumb_size[0], rows * (thumb_size[1] + label_height)),
        (245, 245, 245, 255),
    )
    draw = ImageDraw.Draw(sheet)
    for index, (label, image) in enumerate(items):
        col = index % columns
        row = index // columns
        left = col * thumb_size[0]
        top = row * (thumb_size[1] + label_height)
        draw.rectangle((left, top, left + thumb_size[0], top + label_height), fill=(225, 225, 225, 255))
        draw.text((left + 8, top + 9), label[:55], fill=(20, 20, 20, 255))
        thumb = image.copy().convert("RGBA")
        thumb.thumbnail(thumb_size, Image.Resampling.LANCZOS)
        sheet.alpha_composite(
            thumb,
            (
                left + (thumb_size[0] - thumb.width) // 2,
                top + label_height + (thumb_size[1] - thumb.height) // 2,
            ),
        )
    return sheet


def image_to_data_url(path: Path) -> str:
    suffix = path.suffix.lower().lstrip(".") or "png"
    mime = "jpeg" if suffix in {"jpg", "jpeg"} else suffix
    return f"data:image/{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def source_to_image(source: str, timeout_seconds: int) -> Image.Image:
    if source.startswith("data:image/"):
        payload = source.split(",", 1)[1]
        return Image.open(BytesIO(base64.b64decode(payload))).convert("RGBA")
    import urllib.request

    with urllib.request.urlopen(source, timeout=timeout_seconds) as response:
        return Image.open(BytesIO(response.read())).convert("RGBA")


def jsonable(value: Any) -> Any:
    from dataclasses import asdict, is_dataclass
    from pathlib import Path

    if isinstance(value, Path):
        return str(value)
    if is_dataclass(value):
        return jsonable(asdict(value))
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    return value
