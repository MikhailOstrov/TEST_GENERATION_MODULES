from __future__ import annotations

from PIL import Image, ImageOps

from src.core.schemas import TransformSpec


def mirror_horizontal(image: Image.Image) -> tuple[Image.Image, TransformSpec]:
    return ImageOps.mirror(image), TransformSpec(operation="mirror_horizontal")
