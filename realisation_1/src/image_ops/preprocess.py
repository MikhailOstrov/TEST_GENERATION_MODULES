from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageChops


@dataclass(frozen=True)
class PreprocessResult:
    image: Image.Image
    metadata: dict[str, object]


class ImagePreprocessor:
    def __init__(self, max_side: int) -> None:
        self._max_side = max_side

    def run(self, image: Image.Image) -> PreprocessResult:
        original_size = image.size
        working = image.convert("RGBA")
        working, trim_box = self._trim_transparent_border(working)
        working, pad = self._pad_to_square(working)
        working, scale = self._resize_max_side(working)

        return PreprocessResult(
            image=working,
            metadata={
                "original_size": original_size,
                "trim_box": trim_box,
                "pad": pad,
                "scale": scale,
                "result_size": working.size,
            },
        )

    def _trim_transparent_border(self, image: Image.Image) -> tuple[Image.Image, tuple[int, int, int, int]]:
        if image.mode != "RGBA":
            return image, (0, 0, image.width, image.height)
        alpha = image.getchannel("A")
        bbox = alpha.getbbox()
        if bbox is None:
            return image, (0, 0, image.width, image.height)
        return image.crop(bbox), bbox

    def _pad_to_square(self, image: Image.Image) -> tuple[Image.Image, dict[str, int]]:
        width, height = image.size
        side = max(width, height)
        left = (side - width) // 2
        top = (side - height) // 2
        right = side - width - left
        bottom = side - height - top
        if left == top == right == bottom == 0:
            return image, {"left": 0, "top": 0, "right": 0, "bottom": 0}
        canvas = Image.new("RGBA", (side, side), (255, 255, 255, 0))
        canvas.alpha_composite(image, (left, top))
        return canvas, {"left": left, "top": top, "right": right, "bottom": bottom}

    def _resize_max_side(self, image: Image.Image) -> tuple[Image.Image, float]:
        side = max(image.size)
        if side <= self._max_side:
            return image, 1.0
        scale = self._max_side / float(side)
        new_size = (round(image.width * scale), round(image.height * scale))
        return image.resize(new_size, Image.Resampling.LANCZOS), scale


def background_bbox(image: Image.Image) -> tuple[int, int, int, int] | None:
    background = Image.new(image.mode, image.size, image.getpixel((0, 0)))
    diff = ImageChops.difference(image, background)
    return diff.getbbox()
