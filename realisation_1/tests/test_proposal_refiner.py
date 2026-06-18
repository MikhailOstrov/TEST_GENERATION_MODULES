from __future__ import annotations

import unittest

from PIL import Image, ImageDraw

from src.analysis.proposal_refiner import AlphaProtrusionRefiner
from src.core.schemas import BBox, RegionProposal


class ProposalRefinerTests(unittest.TestCase):
    def test_refines_broad_latch_region_to_bottom_right_protrusion(self) -> None:
        image = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rectangle((80, 0, 90, 99), fill=(200, 200, 200, 255))
        draw.rectangle((50, 10, 99, 25), fill=(200, 200, 200, 255))
        draw.rectangle((78, 72, 99, 82), fill=(200, 200, 200, 255))

        proposal = RegionProposal(
            id="latch",
            label="door latch tongue",
            bbox=BBox(0.8, 0.0, 0.9, 0.9),
            reason="broad latch",
            confidence=0.9,
            source="test",
        )

        result = AlphaProtrusionRefiner().refine(image, [proposal])

        self.assertTrue(result.refinements[0].changed)
        refined = result.proposals[0].bbox
        self.assertGreater(refined.y1, 0.6)
        self.assertLess(refined.y2, 0.95)
        self.assertGreater(refined.x2, 0.95)


if __name__ == "__main__":
    unittest.main()
