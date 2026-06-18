from __future__ import annotations

from dataclasses import dataclass

from PIL import Image


@dataclass(frozen=True)
class CompositeResult:
    image: Image.Image
    metadata: dict[str, object]


class MaskedCompositor:
    def composite(self, baseline: Image.Image, edited: Image.Image, mask: Image.Image) -> CompositeResult:
        base = baseline.convert("RGBA")
        candidate = edited.convert("RGBA")
        alpha = mask.convert("L")

        resized = False
        if candidate.size != base.size:
            candidate = candidate.resize(base.size, Image.Resampling.LANCZOS)
            resized = True
        if alpha.size != base.size:
            alpha = alpha.resize(base.size, Image.Resampling.BILINEAR)

        image = Image.composite(candidate, base, alpha)
        return CompositeResult(
            image=image,
            metadata={
                "baseline_size": base.size,
                "edited_size": edited.size,
                "mask_size": mask.size,
                "edited_resized": resized,
                "mask_bbox": alpha.getbbox(),
            },
        )
