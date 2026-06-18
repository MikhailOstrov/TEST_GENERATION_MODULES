from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw

from src.analysis.validator import CandidateValidation
from src.core.artifacts import ArtifactManager
from src.core.schemas import BBox, Candidate, ImageTask, PipelineContext, RegionProposal, ValidationResult
from src.image_ops.crops import CropRegion
from src.image_ops.masks import create_mask_overlay
from src.providers.image_editor import GeneratedCandidate
from src.tasks.reverse_side import (
    CompositeStage,
    HybridLatchEditStage,
    ValidationStage,
    _candidate_path,
    _full_size_mask_from_crop,
)


class HybridLatchFlowTests(unittest.TestCase):
    def test_full_size_mask_from_crop_restores_crop_coordinates(self) -> None:
        crop_mask = Image.new("L", (4, 4), 0)
        ImageDraw.Draw(crop_mask).rectangle((1, 1, 2, 2), fill=255)
        crop_region = CropRegion(box=(3, 2, 7, 6), source_size=(10, 10))

        full_mask = _full_size_mask_from_crop(crop_mask, crop_region, (10, 10))

        self.assertEqual(full_mask.getbbox(), (4, 3, 6, 5))

    def test_candidate_path_prefers_candidate_metadata(self) -> None:
        candidate = Candidate(
            id="candidate_00",
            image_path=Path("candidate.png"),
            metadata={"composite_mask_path": "candidate_mask.png"},
        )

        self.assertEqual(
            _candidate_path(candidate, "composite_mask_path", Path("global_mask.png")),
            Path("candidate_mask.png"),
        )
        self.assertEqual(
            _candidate_path(candidate, "missing", Path("global_mask.png")),
            Path("global_mask.png"),
        )

    def test_composite_stage_uses_candidate_specific_mask(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline_path = root / "baseline.png"
            edited_path = root / "edited.png"
            global_mask_path = root / "global_mask.png"
            candidate_mask_path = root / "candidate_mask.png"

            Image.new("RGBA", (10, 10), (0, 0, 0, 255)).save(baseline_path)
            Image.new("RGBA", (10, 10), (255, 0, 0, 255)).save(edited_path)
            _mask_with_box((10, 10), (0, 0, 4, 10)).save(global_mask_path)
            _mask_with_box((10, 10), (6, 0, 10, 10)).save(candidate_mask_path)

            context = _context(
                root=root / "run",
                data={
                    "baseline_image_path": baseline_path,
                    "mask_path": global_mask_path,
                    "edit_candidates": [
                        Candidate(
                            id="candidate_00",
                            image_path=edited_path,
                            metadata={"composite_mask_path": candidate_mask_path},
                        )
                    ],
                },
            )

            CompositeStage().run(context)

            result = Image.open(context.data["composited_candidates"][0].image_path).convert("RGBA")
            self.assertEqual(result.getpixel((1, 5)), (0, 0, 0, 255))
            self.assertEqual(result.getpixel((8, 5)), (255, 0, 0, 255))

    def test_validation_stage_uses_candidate_specific_mask_and_overlay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline_path = root / "baseline.png"
            candidate_path = root / "candidate.png"
            fallback_mask_path = root / "fallback_mask.png"
            fallback_overlay_path = root / "fallback_overlay.png"
            candidate_mask_path = root / "candidate_mask.png"
            candidate_overlay_path = root / "candidate_overlay.png"

            baseline = Image.new("RGBA", (10, 10), (0, 0, 0, 255))
            candidate = Image.new("RGBA", (10, 10), (255, 0, 0, 255))
            baseline.save(baseline_path)
            candidate.save(candidate_path)
            _mask_with_box((10, 10), (0, 0, 4, 10)).save(fallback_mask_path)
            _mask_with_box((10, 10), (6, 0, 10, 10)).save(candidate_mask_path)
            create_mask_overlay(baseline, Image.open(fallback_mask_path)).save(fallback_overlay_path)
            create_mask_overlay(baseline, Image.open(candidate_mask_path)).save(candidate_overlay_path)

            validator = _CapturingValidator()
            context = _context(
                root=root / "run",
                data={
                    "baseline_image_path": baseline_path,
                    "mask_path": fallback_mask_path,
                    "mask_overlay_path": fallback_overlay_path,
                    "composited_candidates": [
                        Candidate(
                            id="candidate_00",
                            image_path=candidate_path,
                            metadata={
                                "composite_mask_path": candidate_mask_path,
                                "composite_mask_overlay_path": candidate_overlay_path,
                            },
                        )
                    ],
                },
            )

            ValidationStage(validator).run(context)

            self.assertEqual(validator.mask_bbox, (6, 0, 10, 10))
            self.assertEqual(validator.mask_overlay_path, candidate_overlay_path)
            self.assertTrue(context.data["selected_candidate_passed"])

    def test_hybrid_latch_stage_saves_model_candidate_and_debug_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline_path = root / "baseline.png"
            preprocessed_path = root / "preprocessed.png"
            mask_path = root / "mask.png"
            shape_reference_path = root / "shape_reference.png"

            baseline = Image.new("RGBA", (40, 40), (120, 120, 120, 255))
            baseline.save(baseline_path)
            baseline.save(preprocessed_path)
            _mask_with_box((40, 40), (22, 16, 28, 24)).save(mask_path)
            shape_reference = Image.new("RGBA", (80, 80), (255, 255, 255, 255))
            ImageDraw.Draw(shape_reference).rectangle((34, 30, 55, 48), fill=(180, 180, 176, 255))
            shape_reference.save(shape_reference_path)

            context = _context(
                root=root / "run",
                data={
                    "baseline_image_path": baseline_path,
                    "preprocessed_image_path": preprocessed_path,
                    "mask_path": mask_path,
                    "region_proposals": [
                        RegionProposal(
                            id="region_00",
                            label="door latch tongue",
                            bbox=BBox(0.55, 0.40, 0.70, 0.60),
                            reason="mirrored bevel",
                            confidence=0.9,
                            source="test",
                            edit_instruction="Flip the latch horizontally.",
                        )
                    ],
                },
            )
            context.config = SimpleNamespace(
                edit=SimpleNamespace(
                    crop_padding_px=4,
                    use_original_reference_crop=True,
                    shape_reference_image_path=shape_reference_path,
                    shape_reference_bbox=(0.35, 0.30, 0.75, 0.70),
                    shape_reference_padding_px=2,
                ),
                repair=SimpleNamespace(save_bad_baseline_candidate=True),
                openrouter=SimpleNamespace(image_model="test/image-model"),
            )
            context.task = ImageTask(
                input_path=Path("input.png"),
                task_type="reverse_side",
                domain="fake",
                output_root=root / "run",
                candidates=2,
                dry_run=True,
            )

            editor = _FakeEditor()
            HybridLatchEditStage(editor).run(context)

            candidates = context.data["edit_candidates"]
            self.assertEqual(len(candidates), 1)
            candidate = candidates[0]
            self.assertEqual(candidate.id, "candidate_00")
            self.assertEqual(candidate.metadata["repair_strategy"], "hybrid_latch_edit")
            self.assertEqual(candidate.metadata["edit_mode"], "crop_local")
            self.assertTrue(Path(candidate.metadata["generated_crop_path"]).exists())
            self.assertTrue(Path(candidate.metadata["composite_mask_path"]).exists())
            self.assertTrue(Path(candidate.metadata["composite_mask_overlay_path"]).exists())
            self.assertTrue((root / "run" / "07_repair_strategy" / "debug_sheet.png").exists())
            self.assertTrue(
                (root / "run" / "07_repair_strategy" / "shape_reference_latch.png").exists()
            )
            self.assertTrue(
                (root / "run" / "07_repair_strategy" / "shape_reference_latch_edges.png").exists()
            )
            self.assertTrue(
                (root / "run" / "07_repair_strategy" / "bad_baseline_patch_flip.png").exists()
            )
            self.assertFalse(
                any(
                    item.metadata.get("operation") == "flip_masked_patch_horizontally"
                    for item in candidates
                )
            )
            self.assertNotIn("flip the latch horizontally", editor.prompt.lower())
            self.assertIn("shape-reference latch is the target", editor.prompt)
            self.assertEqual(len(editor.reference_image_paths), 3)
            self.assertTrue(any("shape-only reference" in item for item in editor.reference_image_captions))


class _CapturingValidator:
    def __init__(self) -> None:
        self.mask_bbox: tuple[int, int, int, int] | None = None
        self.mask_overlay_path: Path | None = None

    def validate(self, **kwargs):
        mask = kwargs["mask"]
        self.mask_bbox = mask.getbbox()
        self.mask_overlay_path = kwargs["mask_overlay_path"]
        diff = SimpleNamespace(
            diff_image=Image.new("RGBA", mask.size, (0, 0, 0, 0)),
            to_dict=lambda: {"mean_abs_diff": 0.0, "changed_ratio": 0.0},
        )
        return CandidateValidation(
            candidate_id=kwargs["candidate_id"],
            image_path=kwargs["candidate_image_path"],
            metrics=diff,
            vlm_result={"passed": True, "checklist": {}, "notes": ""},
            result=ValidationResult(
                passed=True,
                checklist={},
                notes="",
                metrics={"mean_abs_diff": 0.0, "changed_ratio": 0.0},
            ),
        )


class _FakeEditor:
    def __init__(self) -> None:
        self.prompt = ""
        self.reference_image_paths: list[Path] = []
        self.reference_image_captions: list[str] = []

    def edit_masked(
        self,
        *,
        image_path: Path,
        mask_path: Path,
        prompt: str,
        candidates: int,
        reference_image_paths: list[Path] | None = None,
        reference_image_captions: list[str] | None = None,
    ) -> list[GeneratedCandidate]:
        self.prompt = prompt
        self.reference_image_paths = reference_image_paths or []
        self.reference_image_captions = reference_image_captions or []
        crop = Image.open(image_path).convert("RGBA")
        mask = Image.open(mask_path).convert("L")
        edited = crop.copy()
        draw = ImageDraw.Draw(edited)
        bbox = mask.getbbox()
        if bbox is not None:
            for x in range(bbox[0], bbox[2]):
                shade = 150 + (x - bbox[0]) * 2
                draw.line((x, bbox[1], x, bbox[3] - 1), fill=(shade, shade, shade - 8, 255))
        return [
            GeneratedCandidate(
                image=edited,
                raw_response={"fake": True},
                text="fake edit",
                metadata={
                    "model": "test/image-model",
                    "candidate_index": 0,
                    "reference_image_count": len(reference_image_paths or []),
                },
            )
        ]


class _FakeDomain:
    name = "fake"

    def validation_prompt(self, task: ImageTask) -> str:
        return "validate"


def _context(root: Path, data: dict[str, object]) -> PipelineContext:
    return PipelineContext(
        task=ImageTask(
            input_path=Path("input.png"),
            task_type="reverse_side",
            domain="fake",
            output_root=root,
            dry_run=True,
        ),
        config=SimpleNamespace(),
        domain=_FakeDomain(),
        artifacts=ArtifactManager(root),
        logger=SimpleNamespace(warning=lambda *args, **kwargs: None),
        data=data,
    )


def _mask_with_box(size: tuple[int, int], box: tuple[int, int, int, int]) -> Image.Image:
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rectangle(box, fill=255)
    return mask
