from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageChops, ImageStat


@dataclass(frozen=True)
class LatchQualityResult:
    passed: bool
    checks: dict[str, object]
    notes: str

    def to_dict(self) -> dict[str, object]:
        return {
            "passed": self.passed,
            "checks": self.checks,
            "notes": self.notes,
        }


def evaluate_latch_quality(
    baseline: Image.Image,
    candidate: Image.Image,
    mask: Image.Image,
) -> LatchQualityResult:
    base = baseline.convert("RGB")
    cand = candidate.convert("RGB")
    alpha = mask.convert("L")
    bbox = alpha.getbbox()
    if bbox is None:
        return LatchQualityResult(
            passed=False,
            checks={"mask_nonempty": False},
            notes="Candidate mask is empty.",
        )

    width, height = base.size
    mask_area = _mask_area(alpha)
    area_ratio = mask_area / float(max(1, width * height))
    mean_change = _mean_abs_change(base, cand, alpha)
    mean_rgb, stddev_rgb = _masked_color_stats(cand, alpha)
    brightness = sum(mean_rgb) / 3.0
    avg_stddev = sum(stddev_rgb) / 3.0

    checks = {
        "mask_nonempty": True,
        "mask_area_ratio": area_ratio,
        "mean_abs_change_inside_mask": mean_change,
        "mean_rgb_inside_mask": mean_rgb,
        "stddev_rgb_inside_mask": stddev_rgb,
        "brightness_inside_mask": brightness,
        "avg_stddev_inside_mask": avg_stddev,
        "changed_inside_mask": mean_change >= 1.0,
        "not_pure_white_blob": brightness <= 246.0,
        "not_flat_single_color": avg_stddev >= 2.0,
        "plausible_mask_area": area_ratio <= 0.08,
    }
    failed = [name for name, value in checks.items() if isinstance(value, bool) and not value]
    return LatchQualityResult(
        passed=not failed,
        checks=checks,
        notes="" if not failed else "Local latch quality failed: " + ", ".join(failed),
    )


def _mask_area(mask: Image.Image) -> int:
    hist = mask.histogram()
    return sum(count for value, count in enumerate(hist) if value > 0)


def _mean_abs_change(base: Image.Image, candidate: Image.Image, mask: Image.Image) -> float:
    diff = ImageChops.difference(base, candidate)
    stat = ImageStat.Stat(diff, mask)
    return float(sum(stat.mean) / len(stat.mean)) if stat.mean else 0.0


def _masked_color_stats(
    image: Image.Image,
    mask: Image.Image,
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    stat = ImageStat.Stat(image, mask)
    mean = tuple(float(value) for value in stat.mean[:3])
    stddev = tuple(float(value) for value in stat.stddev[:3])
    return mean, stddev
