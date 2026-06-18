from __future__ import annotations

import unittest

from PIL import Image, ImageDraw

from src.core.schemas import BBox, RegionProposal
from src.repair.parametric_latch import (
    build_target_geometry,
    fit_latch_keypoints,
    synthesize_flat_texture,
)


class ParametricLatchTests(unittest.TestCase):
    def test_fits_keypoints_from_latch_proposal(self) -> None:
        mask = Image.new("L", (100, 80), 0)
        draw = ImageDraw.Draw(mask)
        draw.rectangle((70, 30, 92, 44), fill=255)
        proposal = RegionProposal(
            id="latch",
            label="door latch tongue",
            bbox=BBox(0.70, 0.375, 0.92, 0.55),
            reason="test",
            confidence=0.9,
            source="test",
        )

        keypoints = fit_latch_keypoints(mask, [proposal], (100, 80))

        self.assertIsNotNone(keypoints)
        assert keypoints is not None
        self.assertEqual(keypoints.direction, "right")
        self.assertGreaterEqual(keypoints.confidence, 0.7)
        self.assertLess(keypoints.base_top.x, keypoints.tip_top.x)

    def test_builds_target_geometry_inside_image(self) -> None:
        mask = Image.new("L", (100, 80), 0)
        proposal = RegionProposal(
            id="latch",
            label="door latch tongue",
            bbox=BBox(0.70, 0.375, 0.92, 0.55),
            reason="test",
            confidence=0.9,
            source="test",
        )
        keypoints = fit_latch_keypoints(mask, [proposal], (100, 80))
        assert keypoints is not None

        geometry = build_target_geometry(keypoints, (100, 80))

        self.assertGreater(geometry.flat_box[2], geometry.flat_box[0])
        self.assertGreater(geometry.flat_box[3], geometry.flat_box[1])
        for x, y in geometry.alpha_polygon:
            self.assertGreaterEqual(x, 0)
            self.assertLessEqual(x, 100)
            self.assertGreaterEqual(y, 0)
            self.assertLessEqual(y, 80)

    def test_synthesized_texture_keeps_requested_size(self) -> None:
        donor = Image.new("RGBA", (8, 8), (180, 176, 168, 255))

        texture = synthesize_flat_texture(donor, (24, 10))

        self.assertEqual(texture.size, (24, 10))
        self.assertEqual(texture.mode, "RGBA")


if __name__ == "__main__":
    unittest.main()
