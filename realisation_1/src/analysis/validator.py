from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

from src.analysis.latch_quality import evaluate_latch_quality
from src.core.config import ValidationConfig
from src.core.schemas import ImageTask, ValidationResult
from src.domains.base import DomainProfile
from src.image_ops.metrics import OutsideMaskDiff, outside_mask_diff
from src.providers.vlm import VisionLanguageAnalyzer


@dataclass(frozen=True)
class CandidateValidation:
    candidate_id: str
    image_path: Path
    metrics: OutsideMaskDiff
    vlm_result: dict[str, Any]
    result: ValidationResult


class CandidateValidator:
    def __init__(
        self,
        analyzer: VisionLanguageAnalyzer,
        config: ValidationConfig,
        dry_run: bool,
    ) -> None:
        self._analyzer = analyzer
        self._config = config
        self._dry_run = dry_run

    def validate(
        self,
        *,
        candidate_id: str,
        candidate_image_path: Path,
        baseline_image_path: Path,
        mask_overlay_path: Path,
        baseline: Image.Image,
        candidate: Image.Image,
        mask: Image.Image,
        task: ImageTask,
        domain: DomainProfile,
        skip_vlm: bool = False,
    ) -> CandidateValidation:
        metrics = outside_mask_diff(baseline, candidate, mask)
        quality = evaluate_latch_quality(baseline, candidate, mask)
        metrics_passed = (
            metrics.mean_abs_diff <= self._config.max_outside_mask_mean_abs_diff
            and metrics.changed_ratio <= self._config.max_outside_mask_changed_ratio
        )

        if skip_vlm:
            vlm_result = {
                "passed": False,
                "checklist": {},
                "notes": "VLM validation skipped because this candidate was skipped before repair.",
            }
        elif self._dry_run:
            vlm_result = {
                "passed": True,
                "checklist": {},
                "notes": "VLM validation skipped in dry run.",
            }
        else:
            vlm_result = self._analyzer.validate_images(
                [baseline_image_path, mask_overlay_path, candidate_image_path],
                _comparative_prompt(domain.validation_prompt(task)),
            )

        vlm_passed = bool(vlm_result.get("passed", False))
        passed = metrics_passed and quality.passed and vlm_passed
        result = ValidationResult(
            passed=passed,
            checklist={
                "pixel_metrics": {
                    "passed": metrics_passed,
                    **metrics.to_dict(),
                },
                "local_quality": quality.to_dict(),
                "vlm": vlm_result.get("checklist", {}),
            },
            notes=_combine_notes(quality.notes, str(vlm_result.get("notes", ""))),
            metrics=metrics.to_dict(),
        )
        return CandidateValidation(
            candidate_id=candidate_id,
            image_path=candidate_image_path,
            metrics=metrics,
            vlm_result=vlm_result,
            result=result,
        )


def _comparative_prompt(domain_prompt: str) -> str:
    return f"""
You will receive three images in this exact order:
1. The mirrored baseline image before semantic repair.
2. The same baseline with the editable mask shown in red.
3. The final candidate after repair.

Validate image 3 against the task. Image 1 is allowed to be a plain mirror and
may contain wrong direction-sensitive details. Image 2 tells you which pixels
were allowed to change. Penalize changes outside the intended local repair
region, broken composition, invented parts, or a latch tongue that still looks
like a plain mirror artifact.

{domain_prompt}
""".strip()


def _combine_notes(*notes: str) -> str:
    return " ".join(note.strip() for note in notes if note and note.strip())
