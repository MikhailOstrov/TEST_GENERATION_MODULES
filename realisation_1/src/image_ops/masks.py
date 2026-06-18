from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from src.core.schemas import BBox, RegionProposal


@dataclass(frozen=True)
class BuiltMask:
    mask: Image.Image
    mask_overlay: Image.Image
    proposal_overlay: Image.Image
    metadata: dict[str, object]


class MaskBuilder:
    def __init__(self, dilation_px: int, feather_px: int) -> None:
        self._dilation_px = max(0, dilation_px)
        self._feather_px = max(0, feather_px)

    def build(self, image: Image.Image, proposals: list[RegionProposal]) -> BuiltMask:
        base = image.convert("RGBA")
        mask = Image.new("L", base.size, 0)
        draw = ImageDraw.Draw(mask)

        boxes: list[tuple[int, int, int, int]] = []
        for proposal in proposals:
            if proposal.bbox.is_empty():
                continue
            if proposal.polygon:
                points = [
                    (int(round(x * base.width)), int(round(y * base.height)))
                    for x, y in proposal.polygon
                ]
                draw.polygon(points, fill=255)
                xs = [point[0] for point in points]
                ys = [point[1] for point in points]
                box = (min(xs), min(ys), max(xs), max(ys))
            else:
                box = proposal.bbox.to_pixels(base.width, base.height)
                draw.rectangle(box, fill=255)
            boxes.append(box)

        if self._dilation_px > 0 and boxes:
            kernel = self._dilation_px * 2 + 1
            if kernel % 2 == 0:
                kernel += 1
            mask = mask.filter(ImageFilter.MaxFilter(kernel))

        object_alpha = base.getchannel("A")
        clipped_to_object_alpha = bool(boxes)
        if clipped_to_object_alpha:
            mask = ImageChops.multiply(mask, object_alpha)

        hard_mask = mask
        if self._feather_px > 0 and boxes:
            mask = mask.filter(ImageFilter.GaussianBlur(self._feather_px))
            mask = ImageChops.multiply(mask, object_alpha)

        return BuiltMask(
            mask=mask,
            mask_overlay=create_mask_overlay(base, mask),
            proposal_overlay=create_proposal_overlay(base, proposals),
            metadata={
                "region_count": len(proposals),
                "boxes_px": boxes,
                "dilation_px": self._dilation_px,
                "feather_px": self._feather_px,
                "hard_mask_bbox": hard_mask.getbbox(),
                "clipped_to_object_alpha": clipped_to_object_alpha,
            },
        )


def create_mask_overlay(image: Image.Image, mask: Image.Image) -> Image.Image:
    base = image.convert("RGBA")
    red = Image.new("RGBA", base.size, (255, 0, 0, 120))
    overlay = Image.composite(red, Image.new("RGBA", base.size, (0, 0, 0, 0)), mask)
    return Image.alpha_composite(base, overlay)


def create_proposal_overlay(image: Image.Image, proposals: list[RegionProposal]) -> Image.Image:
    overlay = image.convert("RGBA")
    draw = ImageDraw.Draw(overlay)
    for proposal in proposals:
        box = proposal.bbox.to_pixels(overlay.width, overlay.height)
        if proposal.polygon:
            points = [
                (int(round(x * overlay.width)), int(round(y * overlay.height)))
                for x, y in proposal.polygon
            ]
            draw.line(points + [points[0]], fill=(255, 0, 0, 255), width=max(2, overlay.width // 500))
        else:
            draw.rectangle(box, outline=(255, 0, 0, 255), width=max(2, overlay.width // 500))
        label = f"{proposal.label} {proposal.confidence:.2f}"
        draw.text((box[0] + 4, box[1] + 4), label, fill=(255, 0, 0, 255))
    return overlay


def mask_from_bbox(size: tuple[int, int], bbox: BBox) -> Image.Image:
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rectangle(bbox.to_pixels(size[0], size[1]), fill=255)
    return mask
