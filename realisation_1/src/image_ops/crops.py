from __future__ import annotations

from dataclasses import dataclass

from PIL import Image


PixelBox = tuple[int, int, int, int]


@dataclass(frozen=True)
class CropRegion:
    box: PixelBox
    source_size: tuple[int, int]

    @property
    def size(self) -> tuple[int, int]:
        return (self.box[2] - self.box[0], self.box[3] - self.box[1])

    def to_dict(self) -> dict[str, object]:
        return {"box": self.box, "size": self.size, "source_size": self.source_size}


def square_crop_around(box: PixelBox, image_size: tuple[int, int], padding: int) -> CropRegion:
    width, height = image_size
    left, top, right, bottom = box
    left = max(0, min(width, left))
    right = max(0, min(width, right))
    top = max(0, min(height, top))
    bottom = max(0, min(height, bottom))

    center_x = (left + right) / 2
    center_y = (top + bottom) / 2
    side = max(right - left, bottom - top) + max(0, padding) * 2
    side = max(1, min(side, width, height))

    crop_left = int(round(center_x - side / 2))
    crop_top = int(round(center_y - side / 2))
    crop_right = crop_left + side
    crop_bottom = crop_top + side

    if crop_left < 0:
        crop_right -= crop_left
        crop_left = 0
    if crop_top < 0:
        crop_bottom -= crop_top
        crop_top = 0
    if crop_right > width:
        shift = crop_right - width
        crop_left -= shift
        crop_right = width
    if crop_bottom > height:
        shift = crop_bottom - height
        crop_top -= shift
        crop_bottom = height

    crop_left = max(0, crop_left)
    crop_top = max(0, crop_top)
    return CropRegion(
        box=(crop_left, crop_top, crop_right, crop_bottom),
        source_size=image_size,
    )


def mirrored_horizontal_box(box: PixelBox, image_width: int) -> PixelBox:
    left, top, right, bottom = box
    return (image_width - right, top, image_width - left, bottom)


def crop_image(image: Image.Image, region: CropRegion) -> Image.Image:
    return image.crop(region.box)


def paste_crop_with_mask(
    *,
    base: Image.Image,
    edited_crop: Image.Image,
    crop_region: CropRegion,
    crop_mask: Image.Image,
) -> Image.Image:
    full = base.convert("RGBA").copy()
    base_crop = crop_image(full, crop_region).convert("RGBA")
    candidate_crop = edited_crop.convert("RGBA")
    if candidate_crop.size != crop_region.size:
        candidate_crop = candidate_crop.resize(crop_region.size, Image.Resampling.LANCZOS)
    alpha = crop_mask.convert("L")
    if alpha.size != crop_region.size:
        alpha = alpha.resize(crop_region.size, Image.Resampling.BILINEAR)
    merged_crop = Image.composite(candidate_crop, base_crop, alpha)
    full.paste(merged_crop, crop_region.box[:2])
    return full


def flip_masked_patch_horizontally(image: Image.Image, mask: Image.Image) -> Image.Image:
    base = image.convert("RGBA")
    alpha = mask.convert("L")
    patch_box = alpha.getbbox()
    if patch_box is None:
        return base.copy()

    base_patch = base.crop(patch_box)
    flipped_patch = base_patch.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    patch_alpha = alpha.crop(patch_box)
    merged_patch = Image.composite(flipped_patch, base_patch, patch_alpha)
    result = base.copy()
    result.paste(merged_patch, patch_box[:2])
    return result
