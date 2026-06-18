from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageChops


@dataclass(frozen=True)
class OutsideMaskDiff:
    mean_abs_diff: float
    changed_ratio: float
    outside_pixel_count: int
    changed_pixel_count: int
    diff_image: Image.Image

    def to_dict(self) -> dict[str, object]:
        return {
            "mean_abs_diff": self.mean_abs_diff,
            "changed_ratio": self.changed_ratio,
            "outside_pixel_count": self.outside_pixel_count,
            "changed_pixel_count": self.changed_pixel_count,
        }


def outside_mask_diff(
    baseline: Image.Image,
    candidate: Image.Image,
    mask: Image.Image,
    change_threshold: int = 8,
) -> OutsideMaskDiff:
    base = baseline.convert("RGB")
    cand = candidate.convert("RGB")
    if cand.size != base.size:
        cand = cand.resize(base.size, Image.Resampling.LANCZOS)

    alpha = mask.convert("L")
    if alpha.size != base.size:
        alpha = alpha.resize(base.size, Image.Resampling.BILINEAR)

    diff = ImageChops.difference(base, cand)
    outside = Image.eval(alpha, lambda px: 255 if px < 8 else 0)
    visible_diff = Image.composite(diff, Image.new("RGB", base.size, (0, 0, 0)), outside)

    total = 0
    changed = 0
    accumulated = 0
    for diff_pixel, outside_pixel in zip(diff.getdata(), outside.getdata()):
        if outside_pixel == 0:
            continue
        total += 1
        pixel_max = max(diff_pixel)
        accumulated += sum(diff_pixel) / 3
        if pixel_max > change_threshold:
            changed += 1

    mean = accumulated / total if total else 0.0
    ratio = changed / total if total else 0.0
    return OutsideMaskDiff(
        mean_abs_diff=mean,
        changed_ratio=ratio,
        outside_pixel_count=total,
        changed_pixel_count=changed,
        diff_image=visible_diff,
    )
