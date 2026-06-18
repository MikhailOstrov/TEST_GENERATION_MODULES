from __future__ import annotations

import unittest

from src.providers.openrouter_client import OpenRouterResult
from src.providers.vlm import VisionLanguageAnalyzer


class VlmParserTests(unittest.TestCase):
    def test_normalizes_decimal_percentage_bbox_values(self) -> None:
        analyzer = VisionLanguageAnalyzer(client=None, model_id="test", dry_run=True)  # type: ignore[arg-type]
        result = OpenRouterResult(
            raw={},
            text="""
            {"regions": [{
              "label": "door latch tongue",
              "bbox": {"x1": 0.82, "y1": 5.01, "x2": 0.91, "y2": 6.30},
              "reason": "test",
              "confidence": 0.9,
              "source": "vlm"
            }]}
            """,
            images=[],
            image_sources=[],
        )

        parsed = analyzer._parse_regions("prompt", result)

        self.assertEqual(len(parsed.proposals), 1)
        self.assertAlmostEqual(parsed.proposals[0].bbox.y1, 0.501)
        self.assertAlmostEqual(parsed.proposals[0].bbox.y2, 0.63)
        self.assertEqual(parsed.proposals[0].source, "vlm+bbox_normalizer")

    def test_normalizes_millinormalized_bbox_values(self) -> None:
        analyzer = VisionLanguageAnalyzer(client=None, model_id="test", dry_run=True)  # type: ignore[arg-type]
        result = OpenRouterResult(
            raw={},
            text="""
            {"regions": [{
              "label": "door latch tongue",
              "bbox": {"x1": 820, "y1": 500, "x2": 907, "y2": 634},
              "reason": "test",
              "confidence": 0.9,
              "source": "vlm"
            }]}
            """,
            images=[],
            image_sources=[],
        )

        parsed = analyzer._parse_regions("prompt", result)

        self.assertEqual(len(parsed.proposals), 1)
        self.assertAlmostEqual(parsed.proposals[0].bbox.x1, 0.82)
        self.assertAlmostEqual(parsed.proposals[0].bbox.y2, 0.634)

    def test_normalizes_polygon_values(self) -> None:
        analyzer = VisionLanguageAnalyzer(client=None, model_id="test", dry_run=True)  # type: ignore[arg-type]
        result = OpenRouterResult(
            raw={},
            text="""
            {"regions": [{
              "label": "door latch tongue",
              "bbox": {"x1": 820, "y1": 500, "x2": 907, "y2": 634},
              "polygon": [{"x": 820, "y": 500}, {"x": 907, "y": 500}, {"x": 907, "y": 634}],
              "reason": "test",
              "confidence": 0.9,
              "source": "vlm"
            }]}
            """,
            images=[],
            image_sources=[],
        )

        parsed = analyzer._parse_regions("prompt", result)

        self.assertEqual(parsed.proposals[0].polygon, [(0.82, 0.5), (0.907, 0.5), (0.907, 0.634)])

    def test_uses_polygon_bbox_when_vlm_bbox_is_full_span(self) -> None:
        analyzer = VisionLanguageAnalyzer(client=None, model_id="test", dry_run=True)  # type: ignore[arg-type]
        result = OpenRouterResult(
            raw={},
            text="""
            {"regions": [{
              "label": "door latch tongue",
              "bbox": {"x1": 0.82, "y1": 0.0, "x2": 0.91, "y2": 1.0},
              "polygon": [
                {"x": 0.82, "y": 0.50},
                {"x": 0.91, "y": 0.52},
                {"x": 0.89, "y": 0.63}
              ],
              "reason": "test",
              "confidence": 0.9,
              "source": "vlm"
            }]}
            """,
            images=[],
            image_sources=[],
        )

        parsed = analyzer._parse_regions("prompt", result)

        self.assertEqual(len(parsed.proposals), 1)
        self.assertAlmostEqual(parsed.proposals[0].bbox.y1, 0.50)
        self.assertAlmostEqual(parsed.proposals[0].bbox.y2, 0.63)
        self.assertEqual(parsed.proposals[0].source, "vlm+bbox_normalizer")

    def test_validation_parser_accepts_single_object_array(self) -> None:
        analyzer = VisionLanguageAnalyzer(client=None, model_id="test", dry_run=True)  # type: ignore[arg-type]

        parsed = analyzer._parse_regions(
            "prompt",
            OpenRouterResult(
                raw={},
                text='[{"regions": [{"label": "door latch tongue", "bbox": {"x1": 0.1, "y1": 0.2, "x2": 0.3, "y2": 0.4}, "reason": "test", "confidence": 0.9}]}]',
                images=[],
                image_sources=[],
            ),
        )

        self.assertEqual(len(parsed.proposals), 1)
        self.assertEqual(parsed.proposals[0].label, "door latch tongue")


if __name__ == "__main__":
    unittest.main()
