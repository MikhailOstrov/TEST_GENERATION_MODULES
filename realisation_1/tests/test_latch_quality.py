from __future__ import annotations

import unittest

from PIL import Image, ImageDraw

from src.analysis.latch_quality import evaluate_latch_quality


class LatchQualityTests(unittest.TestCase):
    def test_rejects_identical_candidate_inside_mask(self) -> None:
        base = Image.new("RGB", (20, 20), (120, 120, 120))
        mask = Image.new("L", (20, 20), 0)
        ImageDraw.Draw(mask).rectangle((5, 5, 14, 14), fill=255)

        result = evaluate_latch_quality(base, base.copy(), mask)

        self.assertFalse(result.passed)
        self.assertFalse(result.checks["changed_inside_mask"])

    def test_accepts_changed_textured_candidate(self) -> None:
        base = Image.new("RGB", (100, 100), (120, 120, 120))
        candidate = base.copy()
        draw = ImageDraw.Draw(candidate)
        for x in range(5, 15):
            shade = 140 + (x - 5)
            draw.line((x, 5, x, 14), fill=(shade, shade - 2, shade - 4))
        mask = Image.new("L", (100, 100), 0)
        ImageDraw.Draw(mask).rectangle((5, 5, 14, 14), fill=255)

        result = evaluate_latch_quality(base, candidate, mask)

        self.assertTrue(result.passed)


if __name__ == "__main__":
    unittest.main()
