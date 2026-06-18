from __future__ import annotations

from collections.abc import Iterable

from PIL import Image, ImageDraw


def make_debug_sheet(
    items: Iterable[tuple[str, Image.Image]],
    *,
    thumb_size: tuple[int, int] = (320, 320),
    columns: int = 3,
) -> Image.Image:
    entries = list(items)
    if not entries:
        return Image.new("RGBA", thumb_size, (255, 255, 255, 255))
    columns = max(1, columns)
    rows = (len(entries) + columns - 1) // columns
    label_height = 28
    cell_width = thumb_size[0]
    cell_height = thumb_size[1] + label_height
    sheet = Image.new("RGBA", (columns * cell_width, rows * cell_height), (245, 245, 245, 255))
    draw = ImageDraw.Draw(sheet)
    for index, (label, image) in enumerate(entries):
        col = index % columns
        row = index // columns
        left = col * cell_width
        top = row * cell_height
        draw.rectangle((left, top, left + cell_width - 1, top + label_height - 1), fill=(230, 230, 230, 255))
        draw.text((left + 8, top + 8), label[:52], fill=(30, 30, 30, 255))
        thumb = _fit_thumbnail(image.convert("RGBA"), thumb_size)
        sheet.alpha_composite(thumb, (left + (cell_width - thumb.width) // 2, top + label_height + (thumb_size[1] - thumb.height) // 2))
    return sheet


def _fit_thumbnail(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    working = image.copy()
    working.thumbnail(size, Image.Resampling.LANCZOS)
    return working
