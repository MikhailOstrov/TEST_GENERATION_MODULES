from __future__ import annotations

import unittest

from src.analysis.proposal_sanitizer import ProposalSanitizer
from src.core.config import ProposalConfig
from src.core.schemas import BBox, RegionProposal


def proposal(region_id: str, bbox: BBox, confidence: float = 0.8) -> RegionProposal:
    return RegionProposal(
        id=region_id,
        label="test",
        bbox=bbox,
        reason="test",
        confidence=confidence,
        source="test",
    )


class ProposalSanitizerTests(unittest.TestCase):
    def test_accepts_reasonable_region_and_rejects_huge_region(self) -> None:
        sanitizer = ProposalSanitizer(
            ProposalConfig(
                min_confidence=0.1,
                min_area_ratio=0.0001,
                max_area_ratio=0.12,
                max_regions=4,
                min_side_px=4,
                max_duplicate_iou=0.85,
                full_span_threshold=0.92,
                allow_text_regions=True,
            )
        )

        good = proposal("good", BBox(0.45, 0.45, 0.55, 0.55))
        huge = proposal("huge", BBox(0.1, 0.1, 0.9, 0.9))
        result = sanitizer.sanitize([huge, good], image_size=(1000, 1000))

        self.assertEqual([item.id for item in result.accepted], ["good"])
        self.assertEqual(result.rejected[0].proposal.id, "huge")
        self.assertIn("area_above_threshold", result.rejected[0].reasons)

    def test_rejects_duplicate_regions(self) -> None:
        sanitizer = ProposalSanitizer(
            ProposalConfig(
                min_confidence=0.1,
                min_area_ratio=0.0001,
                max_area_ratio=0.12,
                max_regions=4,
                min_side_px=4,
                max_duplicate_iou=0.5,
                full_span_threshold=0.92,
                allow_text_regions=True,
            )
        )

        first = proposal("first", BBox(0.4, 0.4, 0.5, 0.5), confidence=0.9)
        second = proposal("second", BBox(0.41, 0.41, 0.51, 0.51), confidence=0.8)
        result = sanitizer.sanitize([first, second], image_size=(1000, 1000))

        self.assertEqual([item.id for item in result.accepted], ["first"])
        self.assertIn("duplicate_of:first", result.rejected[0].reasons)

    def test_bbox_rejects_non_normalized_values(self) -> None:
        with self.assertRaises(ValueError):
            BBox.from_mapping({"x1": 10, "y1": 0.1, "x2": 20, "y2": 0.2})

    def test_rejects_text_regions_when_disabled(self) -> None:
        sanitizer = ProposalSanitizer(
            ProposalConfig(
                min_confidence=0.1,
                min_area_ratio=0.0001,
                max_area_ratio=0.12,
                max_regions=4,
                min_side_px=4,
                max_duplicate_iou=0.85,
                full_span_threshold=0.92,
                allow_text_regions=False,
            )
        )

        text = proposal("text", BBox(0.4, 0.4, 0.5, 0.5))
        text = RegionProposal(
            id=text.id,
            label="visible text or logo",
            bbox=text.bbox,
            reason=text.reason,
            confidence=text.confidence,
            source=text.source,
        )
        result = sanitizer.sanitize([text], image_size=(1000, 1000))

        self.assertEqual(result.accepted, [])
        self.assertIn("text_regions_disabled", result.rejected[0].reasons)


if __name__ == "__main__":
    unittest.main()
