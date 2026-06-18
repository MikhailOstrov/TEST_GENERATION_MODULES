from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

from src.analysis.mask_builder import ProposalMaskBuilder
from src.analysis.proposal_refiner import AlphaProtrusionRefiner
from src.analysis.proposal_sanitizer import ProposalSanitizer
from src.analysis.region_proposer import RegionProposer
from src.analysis.validator import CandidateValidator
from src.core.config import AppConfig
from src.core.pipeline import SemanticRepairPipeline
from src.core.schemas import (
    Candidate,
    EditRequest,
    ImageTask,
    PipelineContext,
    ValidationResult,
    to_jsonable,
)
from src.domains.base import DomainProfile
from src.image_ops.composite import MaskedCompositor
from src.image_ops.crops import (
    CropRegion,
    crop_image,
    flip_masked_patch_horizontally,
    mirrored_horizontal_box,
    paste_crop_with_mask,
    square_crop_around,
)
from src.image_ops.debug import make_debug_sheet
from src.image_ops.io import load_image
from src.image_ops.masks import create_mask_overlay, create_proposal_overlay
from src.image_ops.preprocess import ImagePreprocessor
from src.image_ops.transforms import mirror_horizontal
from src.providers.image_editor import ImageEditor
from src.providers.openrouter_client import OpenRouterClient
from src.providers.vlm import VisionLanguageAnalyzer
from src.repair.parametric_latch import ParametricLatchRepairer


STAGE_INPUT = "00_input"
STAGE_PREPROCESS = "01_preprocess"
STAGE_MIRROR = "02_transform_mirror"
STAGE_REGION_PROPOSER = "03_analysis_region_proposer"
STAGE_PROPOSAL_SANITIZER = "04_proposal_sanitizer"
STAGE_PROPOSAL_REFINER = "05_proposal_refiner"
STAGE_MASK_BUILDER = "06_mask_builder"
STAGE_REPAIR = "07_repair_strategy"
STAGE_IMAGE_EDIT = STAGE_REPAIR
STAGE_COMPOSITE = "08_composite"
STAGE_VALIDATION = "09_validation"
STAGE_FINAL = "10_final"


@dataclass(frozen=True)
class InputStage:
    name: str = STAGE_INPUT

    def run(self, context: PipelineContext) -> None:
        copied = context.artifacts.copy_file(self.name, context.task.input_path, "input.png")
        context.artifacts.write_stage_json(
            self.name,
            "metadata.json",
            {
                "source_path": context.task.input_path,
                "copied_path": copied,
            },
        )
        context.data["input_image_path"] = copied


@dataclass(frozen=True)
class PreprocessStage:
    name: str = STAGE_PREPROCESS

    def run(self, context: PipelineContext) -> None:
        image = load_image(context.data["input_image_path"])
        result = ImagePreprocessor(max_side=context.config.max_image_side).run(image)
        path = context.artifacts.save_image(
            self.name,
            "image.png",
            result.image,
            result.metadata,
        )
        context.data["preprocessed_image_path"] = path


@dataclass(frozen=True)
class MirrorStage:
    name: str = STAGE_MIRROR

    def run(self, context: PipelineContext) -> None:
        image = load_image(context.data["preprocessed_image_path"])
        mirrored, spec = mirror_horizontal(image)
        path = context.artifacts.save_image(
            self.name,
            "image.png",
            mirrored,
            {
                "transform": spec,
                "source": context.data["preprocessed_image_path"],
                "result_size": mirrored.size,
            },
        )
        context.data["baseline_image_path"] = path


@dataclass(frozen=True)
class RegionProposalStage:
    proposer: RegionProposer
    name: str = STAGE_REGION_PROPOSER

    def run(self, context: PipelineContext) -> None:
        baseline_path = context.data["baseline_image_path"]
        result = self.proposer.propose(
            image_path=baseline_path,
            task=context.task,
            domain=context.domain,
        )
        context.artifacts.write_text(self.name, "prompt.txt", result.prompt)
        context.artifacts.write_stage_json(self.name, "raw_response.json", result.raw_response)
        context.artifacts.write_stage_json(self.name, "proposals.json", {"regions": result.proposals})

        baseline = load_image(baseline_path)
        overlay = create_proposal_overlay(baseline, result.proposals)
        context.artifacts.save_image(
            self.name,
            "overlay.png",
            overlay,
            {
                "region_count": len(result.proposals),
                "source": baseline_path,
            },
        )
        if not result.proposals:
            context.logger.warning(self.name, "No repair regions were proposed.")
        context.data["raw_region_proposals"] = result.proposals
        context.data["region_proposals"] = result.proposals


@dataclass(frozen=True)
class ProposalSanitizerStage:
    name: str = STAGE_PROPOSAL_SANITIZER

    def run(self, context: PipelineContext) -> None:
        baseline = load_image(context.data["baseline_image_path"])
        sanitizer = ProposalSanitizer(context.config.proposal)
        result = sanitizer.sanitize(
            proposals=context.data["region_proposals"],
            image_size=baseline.size,
        )

        context.artifacts.write_stage_json(
            self.name,
            "accepted_proposals.json",
            {"regions": result.accepted},
        )
        context.artifacts.write_stage_json(
            self.name,
            "rejected_proposals.json",
            {"regions": [decision.to_dict() for decision in result.rejected]},
        )
        context.artifacts.write_stage_json(
            self.name,
            "decisions.json",
            {"decisions": [decision.to_dict() for decision in result.decisions]},
        )
        context.artifacts.write_stage_json(self.name, "metadata.json", result.metadata)

        accepted_overlay = create_proposal_overlay(baseline, result.accepted)
        context.artifacts.save_image(
            self.name,
            "accepted_overlay.png",
            accepted_overlay,
            {
                "region_count": len(result.accepted),
                "source": context.data["baseline_image_path"],
            },
            metadata_filename="accepted_overlay.metadata.json",
        )
        rejected_overlay = create_proposal_overlay(
            baseline,
            [decision.proposal for decision in result.rejected],
        )
        context.artifacts.save_image(
            self.name,
            "rejected_overlay.png",
            rejected_overlay,
            {
                "region_count": len(result.rejected),
                "source": context.data["baseline_image_path"],
            },
            metadata_filename="rejected_overlay.metadata.json",
        )

        if result.rejected:
            context.logger.warning(
                self.name,
                "Some proposed regions were rejected by geometry checks.",
                rejected_count=len(result.rejected),
            )
        if not result.accepted:
            context.logger.warning(self.name, "No proposed regions passed sanitization.")

        context.data["region_proposals"] = result.accepted
        context.data["proposal_sanitizer_metadata"] = result.metadata


@dataclass(frozen=True)
class ProposalRefinerStage:
    name: str = STAGE_PROPOSAL_REFINER

    def run(self, context: PipelineContext) -> None:
        baseline = load_image(context.data["baseline_image_path"])
        refiner = AlphaProtrusionRefiner()
        result = refiner.refine(baseline, context.data["region_proposals"])

        context.artifacts.write_stage_json(
            self.name,
            "refined_proposals.json",
            {"regions": result.proposals},
        )
        context.artifacts.write_stage_json(
            self.name,
            "refinements.json",
            {"refinements": [item.to_dict() for item in result.refinements]},
        )
        context.artifacts.write_stage_json(self.name, "metadata.json", result.metadata)
        overlay = create_proposal_overlay(baseline, result.proposals)
        context.artifacts.save_image(
            self.name,
            "overlay.png",
            overlay,
            {
                "region_count": len(result.proposals),
                "source": context.data["baseline_image_path"],
            },
            metadata_filename="overlay.metadata.json",
        )
        if result.metadata["changed_count"]:
            context.logger.warning(
                self.name,
                "Some broad proposals were refined before mask building.",
                changed_count=result.metadata["changed_count"],
            )
        context.data["region_proposals"] = result.proposals
        context.data["proposal_refiner_metadata"] = result.metadata


@dataclass(frozen=True)
class MaskBuilderStage:
    name: str = STAGE_MASK_BUILDER

    def run(self, context: PipelineContext) -> None:
        baseline = load_image(context.data["baseline_image_path"])
        builder = ProposalMaskBuilder(
            dilation_px=context.config.mask.dilation_px,
            feather_px=context.config.mask.feather_px,
        )
        result = builder.build(baseline, context.data["region_proposals"])
        mask_path = context.artifacts.save_image(
            self.name,
            "mask.png",
            result.built_mask.mask,
            result.built_mask.metadata,
        )
        overlay_path = context.artifacts.save_image(
            self.name,
            "mask_overlay.png",
            result.built_mask.mask_overlay,
            {
                "source": context.data["baseline_image_path"],
                "mask": mask_path,
            },
            metadata_filename="mask_overlay.metadata.json",
        )
        context.artifacts.save_image(
            self.name,
            "proposal_overlay.png",
            result.built_mask.proposal_overlay,
            {
                "source": context.data["baseline_image_path"],
                "regions": context.data["region_proposals"],
            },
            metadata_filename="proposal_overlay.metadata.json",
        )
        context.data["mask_path"] = mask_path
        context.data["mask_overlay_path"] = overlay_path
        context.data["mask_metadata"] = result.built_mask.metadata
        context.data["mask_nonempty"] = bool(result.built_mask.metadata.get("hard_mask_bbox"))


@dataclass(frozen=True)
class ParametricRepairStage:
    repairer: ParametricLatchRepairer
    name: str = STAGE_REPAIR

    def run(self, context: PipelineContext) -> None:
        context.artifacts.write_stage_json(
            self.name,
            "request.json",
            {
                "strategy": "parametric_latch",
                "min_geometry_confidence": context.config.repair.min_geometry_confidence,
                "source": context.data.get("baseline_image_path"),
                "mask": context.data.get("mask_path"),
            },
        )

        result = self.repairer.repair(context, self.name)
        if result is None:
            self._write_skipped_candidate(context, "Parametric latch repair could not infer geometry.")
            return

        if result.keypoints.confidence < context.config.repair.min_geometry_confidence:
            self._write_skipped_candidate(
                context,
                (
                    "Parametric latch geometry confidence is below threshold: "
                    f"{result.keypoints.confidence:.2f} < {context.config.repair.min_geometry_confidence:.2f}."
                ),
            )
            return

        context.artifacts.write_stage_json(
            self.name,
            "metadata.json",
            {
                "strategy": "parametric_latch",
                "candidate_count": 1,
                "keypoints": result.keypoints.to_dict(),
                "target_geometry": result.geometry.to_dict(),
            },
        )
        context.data["repair_strategy"] = "parametric_latch"
        context.data["edit_candidates"] = [result.candidate]

    def _write_skipped_candidate(self, context: PipelineContext, reason: str) -> None:
        baseline_path = Path(context.data["baseline_image_path"])
        context.artifacts.write_stage_json(
            self.name,
            "metadata.json",
            {
                "strategy": "parametric_latch",
                "candidate_count": 0,
                "skipped": True,
                "reason": reason,
            },
        )
        image_path = context.artifacts.save_image(
            self.name,
            "candidate_00.png",
            load_image(baseline_path),
            {
                "model": "deterministic:parametric_latch_renderer",
                "repair_strategy": "parametric_latch",
                "skipped": True,
                "reason": reason,
            },
            metadata_filename="candidate_00.metadata.json",
        )
        context.artifacts.write_stage_json(
            self.name,
            "candidate_00.raw_response.json",
            {"skipped": True, "reason": reason},
        )
        context.logger.warning(self.name, reason)
        context.data["edit_skipped"] = True
        context.data["repair_strategy"] = "parametric_latch"
        context.data["edit_candidates"] = [
            Candidate(
                id="candidate_00",
                image_path=image_path,
                metadata={"skipped": True, "reason": reason},
            )
        ]


@dataclass(frozen=True)
class ImageEditStage:
    editor: ImageEditor
    name: str = STAGE_IMAGE_EDIT

    def run(self, context: PipelineContext) -> None:
        baseline_path = context.data["baseline_image_path"]
        mask_path = context.data["mask_path"]
        proposals = context.data["region_proposals"]
        prompt = self._build_prompt(context, proposals)
        mask_bbox = load_image(mask_path, mode="L").getbbox()

        if not proposals or mask_bbox is None:
            reason = "No accepted repair regions or non-empty mask are available."
            self._write_skipped_candidate(context, baseline_path, reason)
            return

        if context.config.edit.mode == "crop_local":
            self._run_crop_local_edit(context, baseline_path, mask_path, mask_bbox, prompt)
            return

        self._run_full_image_edit(context, baseline_path, mask_path, prompt)

    def _build_prompt(self, context: PipelineContext, proposals: list[object]) -> str:
        prompt = context.domain.edit_prompt(context.task, proposals)
        if context.config.edit.mode == "crop_local":
            prompt += """

You are editing a local square crop from the mirrored baseline image. Preserve
the crop borders, lighting, metal texture, scale, and exact object alignment.
Only modify the masked pixels. The output must fit back into the original image
without shifting or resizing the object.
""".rstrip()
        context.artifacts.write_text(self.name, "prompt.txt", prompt)
        return prompt

    def _run_full_image_edit(
        self,
        context: PipelineContext,
        baseline_path: Path,
        mask_path: Path,
        prompt: str,
    ) -> None:
        request = EditRequest(
            image_path=baseline_path,
            mask_path=mask_path,
            prompt=prompt,
            model_id=context.config.openrouter.image_model,
            metadata={
                "candidate_count": context.task.candidates,
                "edit_mode": "full_image",
                "candidate_strategy": "localization_first_single_candidate_by_default",
            },
        )
        context.artifacts.write_stage_json(self.name, "request.json", request)
        generated = self.editor.edit_masked(
            image_path=baseline_path,
            mask_path=mask_path,
            prompt=prompt,
            candidates=context.task.candidates,
        )

        context.data["edit_candidates"] = self._save_generated_candidates(
            context=context,
            generated=generated,
            metadata={"edit_mode": "full_image"},
        )

    def _run_crop_local_edit(
        self,
        context: PipelineContext,
        baseline_path: Path,
        mask_path: Path,
        mask_bbox: tuple[int, int, int, int],
        prompt: str,
    ) -> None:
        baseline = load_image(baseline_path).convert("RGBA")
        mask = load_image(mask_path, mode="L")
        crop_region = square_crop_around(
            mask_bbox,
            baseline.size,
            padding=context.config.edit.crop_padding_px,
        )
        crop_input = crop_image(baseline, crop_region)
        crop_mask = crop_image(mask, crop_region)
        crop_input_path = context.artifacts.save_image(
            self.name,
            "crop_input.png",
            crop_input,
            crop_region.to_dict(),
            metadata_filename="crop_input.metadata.json",
        )
        crop_mask_path = context.artifacts.save_image(
            self.name,
            "crop_mask.png",
            crop_mask,
            {
                **crop_region.to_dict(),
                "source_mask": mask_path,
                "hard_mask_bbox": crop_mask.getbbox(),
            },
            metadata_filename="crop_mask.metadata.json",
        )

        reference_paths = self._write_reference_crops(context, crop_region)
        request = EditRequest(
            image_path=crop_input_path,
            mask_path=crop_mask_path,
            prompt=prompt,
            model_id=context.config.openrouter.image_model,
            metadata={
                "candidate_count": context.task.candidates,
                "edit_mode": "crop_local",
                "candidate_strategy": "localization_first_single_candidate_by_default",
                "crop_region": crop_region.to_dict(),
                "reference_image_count": len(reference_paths),
            },
        )
        context.artifacts.write_stage_json(self.name, "request.json", request)

        generated = self.editor.edit_masked(
            image_path=crop_input_path,
            mask_path=crop_mask_path,
            prompt=prompt,
            candidates=context.task.candidates,
            reference_image_paths=reference_paths,
        )

        candidates: list[Candidate] = []
        patch_flip_crop = flip_masked_patch_horizontally(crop_input, crop_mask)
        patch_flip_full = paste_crop_with_mask(
            base=baseline,
            edited_crop=patch_flip_crop,
            crop_region=crop_region,
            crop_mask=crop_mask,
        )
        patch_flip_metadata = {
            "model": "deterministic",
            "edit_mode": "crop_local",
            "candidate_strategy": "local_patch_flip_before_single_model_candidate",
            "operation": "flip_masked_patch_horizontally",
            "crop_region": crop_region.to_dict(),
            "full_candidate_size": patch_flip_full.size,
        }
        context.artifacts.save_image(
            self.name,
            "candidate_00.crop.png",
            patch_flip_crop,
            patch_flip_metadata,
            metadata_filename="candidate_00.crop.metadata.json",
        )
        patch_flip_path = context.artifacts.save_image(
            self.name,
            "candidate_00.png",
            patch_flip_full,
            patch_flip_metadata,
            metadata_filename="candidate_00.metadata.json",
        )
        context.artifacts.write_stage_json(
            self.name,
            "candidate_00.raw_response.json",
            {"deterministic": True, "operation": "flip_masked_patch_horizontally"},
        )
        candidates.append(
            Candidate(
                id="candidate_00",
                image_path=patch_flip_path,
                metadata=patch_flip_metadata,
            )
        )

        for index, item in enumerate(generated):
            candidate_id = f"candidate_{index + 1:02d}"
            context.artifacts.save_image(
                self.name,
                f"{candidate_id}.crop.png",
                item.image,
                item.metadata,
                metadata_filename=f"{candidate_id}.crop.metadata.json",
            )
            full_candidate = paste_crop_with_mask(
                base=baseline,
                edited_crop=item.image,
                crop_region=crop_region,
                crop_mask=crop_mask,
            )
            metadata = {
                **item.metadata,
                "edit_mode": "crop_local",
                "crop_region": crop_region.to_dict(),
                "crop_output_size": item.image.size,
                "full_candidate_size": full_candidate.size,
            }
            image_path = context.artifacts.save_image(
                self.name,
                f"{candidate_id}.png",
                full_candidate,
                metadata,
                metadata_filename=f"{candidate_id}.metadata.json",
            )
            context.artifacts.write_stage_json(
                self.name,
                f"{candidate_id}.raw_response.json",
                item.raw_response,
            )
            candidates.append(
                Candidate(
                    id=candidate_id,
                    image_path=image_path,
                    metadata=metadata,
                )
            )
        context.data["edit_candidates"] = candidates

    def _write_reference_crops(
        self,
        context: PipelineContext,
        crop_region: CropRegion,
    ) -> list[Path]:
        return [
            reference.path
            for reference in self._write_reference_artifacts(context, crop_region)
        ]

    def _write_reference_artifacts(
        self,
        context: PipelineContext,
        crop_region: CropRegion,
    ) -> list[ReferenceArtifact]:
        references: list[ReferenceArtifact] = []
        if context.config.edit.use_original_reference_crop:
            reference = load_image(context.data["preprocessed_image_path"]).convert("RGBA")
            reference_box = mirrored_horizontal_box(crop_region.box, reference.width)
            reference_region = CropRegion(box=reference_box, source_size=reference.size)
            reference_crop = crop_image(reference, reference_region)
            reference_path = context.artifacts.save_image(
                self.name,
                "reference_crop_original_side.png",
                reference_crop,
                {
                    "description": "Crop from the preprocessed original image, mirrored back from the baseline crop coordinates.",
                    "crop_region": reference_region.to_dict(),
                    "source": context.data["preprocessed_image_path"],
                },
                metadata_filename="reference_crop_original_side.metadata.json",
            )
            references.append(
                ReferenceArtifact(
                    label="original-side reference crop",
                    path=reference_path,
                    kind="original_side_context",
                    caption=(
                        "Reference image 1: original-side context crop from this same product. "
                        "Use it for material, lighting, scale, and local mechanical identity."
                    ),
                )
            )
        references.extend(self._write_shape_reference_artifacts(context))
        return references

    def _write_shape_reference_artifacts(self, context: PipelineContext) -> list[ReferenceArtifact]:
        shape_path = context.config.edit.shape_reference_image_path
        if shape_path is None:
            return []
        image = load_image(shape_path).convert("RGBA")
        bbox = context.config.edit.shape_reference_bbox
        if bbox is None:
            region = CropRegion(box=(0, 0, image.width, image.height), source_size=image.size)
        else:
            pixel_box = _normalized_box_to_pixels(bbox, image.size)
            region = square_crop_around(
                pixel_box,
                image.size,
                padding=context.config.edit.shape_reference_padding_px,
            )
        crop = crop_image(image, region)
        crop_path = context.artifacts.save_image(
            self.name,
            "shape_reference_latch.png",
            crop,
            {
                "description": "Shape reference extracted from a known-correct target image. Use for latch shape only, not composition.",
                "source": shape_path,
                "normalized_bbox": bbox,
                "crop_region": region.to_dict(),
            },
            metadata_filename="shape_reference_latch.metadata.json",
        )
        edge_guide = _make_shape_edge_guide(crop)
        edge_path = context.artifacts.save_image(
            self.name,
            "shape_reference_latch_edges.png",
            edge_guide,
            {
                "description": "High-contrast shape guide derived from shape_reference_latch.png.",
                "source": crop_path,
                "normalized_bbox": bbox,
                "crop_region": region.to_dict(),
            },
            metadata_filename="shape_reference_latch_edges.metadata.json",
        )
        return [
            ReferenceArtifact(
                label="shape reference crop",
                path=crop_path,
                kind="shape_reference_crop",
                caption=(
                    "Reference image 2: shape-only reference extracted from a known-correct output. "
                    "Use only the latch tongue silhouette, broad face, side plane, bevel/curved strike face, "
                    "and thickness cues. Ignore its global composition, exact position, plate placement, "
                    "background, and crop framing."
                ),
            ),
            ReferenceArtifact(
                label="shape reference edges",
                path=edge_path,
                kind="shape_reference_edges",
                caption=(
                    "Reference image 3: edge guide for the desired latch tongue shape. "
                    "Use it as a geometry cue only; do not copy this image style."
                ),
            ),
        ]

    def _save_generated_candidates(
        self,
        *,
        context: PipelineContext,
        generated: list[object],
        metadata: dict[str, object],
    ) -> list[Candidate]:
        candidates: list[Candidate] = []
        for index, item in enumerate(generated):
            candidate_id = f"candidate_{index:02d}"
            candidate_metadata = {**item.metadata, **metadata}
            image_path = context.artifacts.save_image(
                self.name,
                f"{candidate_id}.png",
                item.image,
                candidate_metadata,
                metadata_filename=f"{candidate_id}.metadata.json",
            )
            context.artifacts.write_stage_json(
                self.name,
                f"{candidate_id}.raw_response.json",
                item.raw_response,
            )
            candidates.append(
                Candidate(
                    id=candidate_id,
                    image_path=image_path,
                    metadata=candidate_metadata,
                )
            )
        return candidates

    def _write_skipped_candidate(
        self,
        context: PipelineContext,
        baseline_path: Path,
        reason: str,
    ) -> None:
        context.artifacts.write_text(self.name, "prompt.txt", reason)
        request = EditRequest(
            image_path=baseline_path,
            mask_path=None,
            prompt=reason,
            model_id=context.config.openrouter.image_model,
            metadata={
                "candidate_count": 0,
                "edit_mode": context.config.edit.mode,
                "skipped": True,
                "reason": reason,
            },
        )
        context.artifacts.write_stage_json(self.name, "request.json", request)
        image_path = context.artifacts.save_image(
            self.name,
            "candidate_00.png",
            load_image(baseline_path),
            {
                "model": context.config.openrouter.image_model,
                "skipped": True,
                "reason": reason,
            },
            metadata_filename="candidate_00.metadata.json",
        )
        context.artifacts.write_stage_json(
            self.name,
            "candidate_00.raw_response.json",
            {"skipped": True, "reason": reason},
        )
        context.logger.warning(self.name, reason)
        context.data["edit_skipped"] = True
        context.data["edit_candidates"] = [
            Candidate(
                id="candidate_00",
                image_path=image_path,
                metadata={"skipped": True, "reason": reason},
            )
        ]


@dataclass(frozen=True)
class ReferenceArtifact:
    label: str
    path: Path
    caption: str
    kind: str


@dataclass(frozen=True)
class HybridLatchEditStage:
    editor: ImageEditor
    name: str = STAGE_REPAIR

    def run(self, context: PipelineContext) -> None:
        baseline_path = Path(context.data["baseline_image_path"])
        mask_path = Path(context.data["mask_path"])
        mask = load_image(mask_path, mode="L")
        mask_bbox = mask.getbbox()
        proposals = context.data["region_proposals"]

        if not proposals or mask_bbox is None:
            reason = "No accepted latch repair regions or non-empty mask are available."
            self._write_skipped_candidate(context, baseline_path, reason)
            return

        baseline = load_image(baseline_path).convert("RGBA")
        crop_region = square_crop_around(
            mask_bbox,
            baseline.size,
            padding=context.config.edit.crop_padding_px,
        )
        crop_input = crop_image(baseline, crop_region)
        crop_mask = crop_image(mask, crop_region)
        crop_input_path = context.artifacts.save_image(
            self.name,
            "crop_mirrored_baseline.png",
            crop_input,
            crop_region.to_dict(),
            metadata_filename="crop_mirrored_baseline.metadata.json",
        )
        crop_mask_path = context.artifacts.save_image(
            self.name,
            "crop_mask.png",
            crop_mask,
            {
                **crop_region.to_dict(),
                "source_mask": mask_path,
                "hard_mask_bbox": crop_mask.getbbox(),
            },
            metadata_filename="crop_mask.metadata.json",
        )
        crop_overlay = create_mask_overlay(crop_input, crop_mask)
        crop_overlay_path = context.artifacts.save_image(
            self.name,
            "crop_mask_overlay.png",
            crop_overlay,
            {
                **crop_region.to_dict(),
                "source": crop_input_path,
                "mask": crop_mask_path,
            },
            metadata_filename="crop_mask_overlay.metadata.json",
        )

        references = self._write_reference_artifacts(context, crop_region)
        reference_paths = [reference.path for reference in references]
        reference_captions = [reference.caption for reference in references]
        prompt = self._build_prompt(context, proposals)
        request = EditRequest(
            image_path=crop_input_path,
            mask_path=crop_mask_path,
            prompt=prompt,
            model_id=context.config.openrouter.image_model,
            metadata={
                "candidate_count": context.task.candidates,
                "repair_strategy": "hybrid_latch_edit",
                "edit_mode": "crop_local",
                "prompt_variant": "strict_latch_repair",
                "crop_region": crop_region.to_dict(),
                "reference_image_count": len(reference_paths),
                "reference_kinds": [reference.kind for reference in references],
                "production_candidate_policy": "model_outputs_only",
            },
        )
        context.artifacts.write_stage_json(self.name, "request.json", request)

        generated = self.editor.edit_masked(
            image_path=crop_input_path,
            mask_path=crop_mask_path,
            prompt=prompt,
            candidates=context.task.candidates,
            reference_image_paths=reference_paths,
            reference_image_captions=reference_captions,
        )

        baseline_items = self._write_bad_baseline_artifacts(
            context=context,
            baseline=baseline,
            crop_input=crop_input,
            crop_mask=crop_mask,
            crop_region=crop_region,
        )
        candidates = self._save_generated_candidates(
            context=context,
            generated=generated,
            baseline=baseline,
            crop_mask=crop_mask,
            crop_region=crop_region,
        )
        self._write_debug_sheet(
            context=context,
            crop_input_path=crop_input_path,
            crop_overlay_path=crop_overlay_path,
            references=references,
            baseline_items=baseline_items,
            candidates=candidates,
            crop_region=crop_region,
        )
        context.artifacts.write_stage_json(
            self.name,
            "metadata.json",
            {
                "strategy": "hybrid_latch_edit",
                "candidate_count": len(candidates),
                "crop_region": crop_region.to_dict(),
                "crop_mask_bbox": crop_mask.getbbox(),
                "reference_image_count": len(reference_paths),
                "reference_kinds": [reference.kind for reference in references],
                "saved_bad_baseline_candidate": context.config.repair.save_bad_baseline_candidate,
            },
        )
        context.data["repair_strategy"] = "hybrid_latch_edit"
        context.data["edit_candidates"] = candidates

    def _build_prompt(self, context: PipelineContext, proposals: list[object]) -> str:
        region_lines = "\n".join(
            f"- {getattr(region, 'label', 'region')}: {getattr(region, 'reason', '')}".strip()
            for region in proposals
        )
        shape_reference_instruction = ""
        if context.config.edit.shape_reference_image_path is not None:
            shape_reference_instruction = """

Additional shape-reference images are provided. Treat them as geometry evidence
only: copy the latch tongue silhouette, broad/side plane relationship, bevel or
curved strike-face orientation, and thickness cues. Do not copy their global
composition, exact position, crop, background, or surrounding faceplate.

If the current masked latch conflicts with the shape-reference latch, the
shape-reference latch is the target. Regenerate the masked latch geometry to
match that target shape while keeping the slot/root fixed in this crop.
""".rstrip()
        prompt = f"""
You are editing a tight local crop from a mirrored product photo of a door
lock/handle mechanism. The white mask is the only editable area. Everything
outside the mask must stay unchanged and must still align perfectly when the
crop is pasted back into the full image.

Task: repair the mirrored latch tongue only. The latch must remain in the same
socket and keep the same scale, metal color, lighting direction, brush texture,
shadow contact, and product-photo style.

This is not a request to flip or copy the current masked pixels. Discard the
wrong mirrored latch geometry inside the mask and synthesize a physically
correct latch face for the opposite side. The visible broad face, bevel/curved
strike face, thickness, and contact shadow should follow the original-side
reference crop when it is provided. The slot/root position must stay fixed.

Use the reference crop, when provided, as geometric/material evidence for this
specific lock. Do not copy unrelated parts, do not move the face plate, do not
change screws, holes, handles, text, background, or the crop border.
{shape_reference_instruction}

Detected repair regions:
{region_lines or "- door latch tongue"}

Return only the edited crop image.
""".strip()
        context.artifacts.write_text(self.name, "prompt.txt", prompt)
        return prompt

    def _write_reference_artifacts(
        self,
        context: PipelineContext,
        crop_region: CropRegion,
    ) -> list[ReferenceArtifact]:
        references: list[ReferenceArtifact] = []
        if context.config.edit.use_original_reference_crop:
            reference = load_image(context.data["preprocessed_image_path"]).convert("RGBA")
            reference_box = mirrored_horizontal_box(crop_region.box, reference.width)
            reference_region = CropRegion(box=reference_box, source_size=reference.size)
            reference_crop = crop_image(reference, reference_region)
            reference_path = context.artifacts.save_image(
                self.name,
                "reference_crop_original_side.png",
                reference_crop,
                {
                    "description": "Crop from the preprocessed original image, mirrored back from the baseline crop coordinates.",
                    "crop_region": reference_region.to_dict(),
                    "source": context.data["preprocessed_image_path"],
                },
                metadata_filename="reference_crop_original_side.metadata.json",
            )
            references.append(
                ReferenceArtifact(
                    label="original-side reference crop",
                    path=reference_path,
                    kind="original_side_context",
                    caption=(
                        "Reference image 1: original-side context crop from this same product. "
                        "Use it for material, lighting, scale, and local mechanical identity."
                    ),
                )
            )
        references.extend(self._write_shape_reference_artifacts(context))
        return references

    def _write_shape_reference_artifacts(self, context: PipelineContext) -> list[ReferenceArtifact]:
        shape_path = context.config.edit.shape_reference_image_path
        if shape_path is None:
            return []
        image = load_image(shape_path).convert("RGBA")
        bbox = context.config.edit.shape_reference_bbox
        if bbox is None:
            region = CropRegion(box=(0, 0, image.width, image.height), source_size=image.size)
        else:
            pixel_box = _normalized_box_to_pixels(bbox, image.size)
            region = square_crop_around(
                pixel_box,
                image.size,
                padding=context.config.edit.shape_reference_padding_px,
            )
        crop = crop_image(image, region)
        crop_path = context.artifacts.save_image(
            self.name,
            "shape_reference_latch.png",
            crop,
            {
                "description": "Shape reference extracted from a known-correct target image. Use for latch shape only, not composition.",
                "source": shape_path,
                "normalized_bbox": bbox,
                "crop_region": region.to_dict(),
            },
            metadata_filename="shape_reference_latch.metadata.json",
        )
        edge_guide = _make_shape_edge_guide(crop)
        edge_path = context.artifacts.save_image(
            self.name,
            "shape_reference_latch_edges.png",
            edge_guide,
            {
                "description": "High-contrast shape guide derived from shape_reference_latch.png.",
                "source": crop_path,
                "normalized_bbox": bbox,
                "crop_region": region.to_dict(),
            },
            metadata_filename="shape_reference_latch_edges.metadata.json",
        )
        return [
            ReferenceArtifact(
                label="shape reference crop",
                path=crop_path,
                kind="shape_reference_crop",
                caption=(
                    "Reference image 2: shape-only reference extracted from a known-correct output. "
                    "Use only the latch tongue silhouette, broad face, side plane, bevel/curved strike face, "
                    "and thickness cues. Ignore its global composition, exact position, plate placement, "
                    "background, and crop framing."
                ),
            ),
            ReferenceArtifact(
                label="shape reference edges",
                path=edge_path,
                kind="shape_reference_edges",
                caption=(
                    "Reference image 3: edge guide for the desired latch tongue shape. "
                    "Use it as a geometry cue only; do not copy this image style."
                ),
            ),
        ]

    def _write_bad_baseline_artifacts(
        self,
        *,
        context: PipelineContext,
        baseline: Image.Image,
        crop_input: Image.Image,
        crop_mask: Image.Image,
        crop_region: CropRegion,
    ) -> list[tuple[str, Path]]:
        if not context.config.repair.save_bad_baseline_candidate:
            return []

        patch_flip_crop = flip_masked_patch_horizontally(crop_input, crop_mask)
        patch_flip_full = paste_crop_with_mask(
            base=baseline,
            edited_crop=patch_flip_crop,
            crop_region=crop_region,
            crop_mask=crop_mask,
        )
        metadata = {
            "model": "deterministic",
            "repair_strategy": "hybrid_latch_edit",
            "debug_only": True,
            "reason": "Bad baseline: mirrored local patch saved only for comparison.",
            "operation": "flip_masked_patch_horizontally",
            "crop_region": crop_region.to_dict(),
            "full_candidate_size": patch_flip_full.size,
        }
        crop_path = context.artifacts.save_image(
            self.name,
            "bad_baseline_patch_flip.crop.png",
            patch_flip_crop,
            metadata,
            metadata_filename="bad_baseline_patch_flip.crop.metadata.json",
        )
        full_path = context.artifacts.save_image(
            self.name,
            "bad_baseline_patch_flip.png",
            patch_flip_full,
            metadata,
            metadata_filename="bad_baseline_patch_flip.metadata.json",
        )
        context.artifacts.write_stage_json(
            self.name,
            "bad_baseline_patch_flip.raw_response.json",
            {"deterministic": True, "debug_only": True},
        )
        return [("bad patch flip crop", crop_path), ("bad patch flip full", full_path)]

    def _save_generated_candidates(
        self,
        *,
        context: PipelineContext,
        generated: list[object],
        baseline: Image.Image,
        crop_mask: Image.Image,
        crop_region: CropRegion,
    ) -> list[Candidate]:
        candidates: list[Candidate] = []
        full_mask = _full_size_mask_from_crop(crop_mask, crop_region, baseline.size)
        for index, item in enumerate(generated):
            candidate_id = f"candidate_{index:02d}"
            crop_path = context.artifacts.save_image(
                self.name,
                f"{candidate_id}.crop.png",
                item.image,
                item.metadata,
                metadata_filename=f"{candidate_id}.crop.metadata.json",
            )
            full_candidate = paste_crop_with_mask(
                base=baseline,
                edited_crop=item.image,
                crop_region=crop_region,
                crop_mask=crop_mask,
            )
            candidate_mask_path = context.artifacts.save_image(
                self.name,
                f"{candidate_id}.composite_mask.png",
                full_mask,
                {
                    "source_crop_mask": crop_region.to_dict(),
                    "hard_mask_bbox": full_mask.getbbox(),
                    "candidate_id": candidate_id,
                },
                metadata_filename=f"{candidate_id}.composite_mask.metadata.json",
            )
            candidate_overlay_path = context.artifacts.save_image(
                self.name,
                f"{candidate_id}.composite_mask_overlay.png",
                create_mask_overlay(baseline, full_mask),
                {
                    "source": context.data["baseline_image_path"],
                    "mask": candidate_mask_path,
                    "candidate_id": candidate_id,
                },
                metadata_filename=f"{candidate_id}.composite_mask_overlay.metadata.json",
            )
            metadata = {
                **item.metadata,
                "repair_strategy": "hybrid_latch_edit",
                "edit_mode": "crop_local",
                "prompt_variant": "strict_latch_repair",
                "crop_region": crop_region.to_dict(),
                "generated_crop_path": crop_path,
                "composite_mask_path": candidate_mask_path,
                "composite_mask_overlay_path": candidate_overlay_path,
                "crop_output_size": item.image.size,
                "full_candidate_size": full_candidate.size,
                "candidate_index": index,
            }
            image_path = context.artifacts.save_image(
                self.name,
                f"{candidate_id}.png",
                full_candidate,
                metadata,
                metadata_filename=f"{candidate_id}.metadata.json",
            )
            context.artifacts.write_stage_json(
                self.name,
                f"{candidate_id}.raw_response.json",
                item.raw_response,
            )
            candidates.append(
                Candidate(
                    id=candidate_id,
                    image_path=image_path,
                    metadata=metadata,
                )
            )
        return candidates

    def _write_debug_sheet(
        self,
        *,
        context: PipelineContext,
        crop_input_path: Path,
        crop_overlay_path: Path,
        references: list[ReferenceArtifact],
        baseline_items: list[tuple[str, Path]],
        candidates: list[Candidate],
        crop_region: CropRegion,
    ) -> None:
        items: list[tuple[str, Image.Image]] = [
            ("mirrored crop", load_image(crop_input_path)),
            ("crop mask", load_image(crop_overlay_path)),
        ]
        items.extend((reference.label, load_image(reference.path)) for reference in references)
        items.extend((label, load_image(path)) for label, path in baseline_items)
        for candidate in candidates:
            generated_crop_path = _candidate_path(candidate, "generated_crop_path", candidate.image_path)
            items.append((f"{candidate.id} crop", load_image(generated_crop_path)))
            items.append((f"{candidate.id} full crop", crop_image(load_image(candidate.image_path), crop_region)))

        debug_sheet = make_debug_sheet(items)
        context.artifacts.save_image(
            self.name,
            "debug_sheet.png",
            debug_sheet,
            {
                "item_count": len(items),
                "crop_region": crop_region.to_dict(),
                "strategy": "hybrid_latch_edit",
            },
            metadata_filename="debug_sheet.metadata.json",
        )

    def _write_skipped_candidate(
        self,
        context: PipelineContext,
        baseline_path: Path,
        reason: str,
    ) -> None:
        context.artifacts.write_text(self.name, "prompt.txt", reason)
        request = EditRequest(
            image_path=baseline_path,
            mask_path=None,
            prompt=reason,
            model_id=context.config.openrouter.image_model,
            metadata={
                "candidate_count": 0,
                "repair_strategy": "hybrid_latch_edit",
                "edit_mode": "crop_local",
                "skipped": True,
                "reason": reason,
            },
        )
        context.artifacts.write_stage_json(self.name, "request.json", request)
        image_path = context.artifacts.save_image(
            self.name,
            "candidate_00.png",
            load_image(baseline_path),
            {
                "model": context.config.openrouter.image_model,
                "repair_strategy": "hybrid_latch_edit",
                "skipped": True,
                "reason": reason,
            },
            metadata_filename="candidate_00.metadata.json",
        )
        context.artifacts.write_stage_json(
            self.name,
            "candidate_00.raw_response.json",
            {"skipped": True, "reason": reason},
        )
        context.logger.warning(self.name, reason)
        context.data["edit_skipped"] = True
        context.data["repair_strategy"] = "hybrid_latch_edit"
        context.data["edit_candidates"] = [
            Candidate(
                id="candidate_00",
                image_path=image_path,
                metadata={"skipped": True, "reason": reason},
            )
        ]


@dataclass(frozen=True)
class CompositeStage:
    name: str = STAGE_COMPOSITE

    def run(self, context: PipelineContext) -> None:
        baseline = load_image(context.data["baseline_image_path"])
        compositor = MaskedCompositor()

        composited: list[Candidate] = []
        metadata: list[dict[str, object]] = []
        for candidate in context.data["edit_candidates"]:
            mask_path = _candidate_path(candidate, "composite_mask_path", context.data["mask_path"])
            mask = load_image(mask_path, mode="L")
            edited = load_image(candidate.image_path)
            result = compositor.composite(baseline, edited, mask)
            composite_metadata = {
                **result.metadata,
                "composite_mask_path": mask_path,
                "composite_mask_bbox": mask.getbbox(),
            }
            final_path = context.artifacts.save_image(
                self.name,
                f"final_{candidate.id}.png",
                result.image,
                composite_metadata,
                metadata_filename=f"final_{candidate.id}.metadata.json",
            )
            composited_candidate = Candidate(
                id=candidate.id,
                image_path=final_path,
                metadata={
                    **candidate.metadata,
                    "composite": composite_metadata,
                    "composite_mask_path": mask_path,
                },
            )
            composited.append(composited_candidate)
            metadata.append(to_jsonable(composited_candidate))
        context.artifacts.write_stage_json(self.name, "metadata.json", {"candidates": metadata})
        context.data["composited_candidates"] = composited


@dataclass(frozen=True)
class ValidationStage:
    validator: CandidateValidator
    name: str = STAGE_VALIDATION

    def run(self, context: PipelineContext) -> None:
        baseline = load_image(context.data["baseline_image_path"])
        validations = []

        prompt = context.domain.validation_prompt(context.task)
        context.artifacts.write_text(self.name, "prompt.txt", prompt)

        for candidate in context.data["composited_candidates"]:
            candidate_image = load_image(candidate.image_path)
            mask_path = _candidate_path(candidate, "composite_mask_path", context.data["mask_path"])
            mask_overlay_path = _candidate_path(
                candidate,
                "composite_mask_overlay_path",
                context.data["mask_overlay_path"],
            )
            mask = load_image(mask_path, mode="L")
            result = self.validator.validate(
                candidate_id=candidate.id,
                candidate_image_path=candidate.image_path,
                baseline_image_path=context.data["baseline_image_path"],
                mask_overlay_path=mask_overlay_path,
                baseline=baseline,
                candidate=candidate_image,
                mask=mask,
                task=context.task,
                domain=context.domain,
                skip_vlm=bool(candidate.metadata.get("skipped")),
            )
            vlm_result = dict(result.vlm_result)
            raw_response = vlm_result.pop("raw_response", None)
            if raw_response is not None:
                context.artifacts.write_stage_json(
                    self.name,
                    f"{candidate.id}.raw_response.json",
                    raw_response,
                )
            validation_result = result.result
            if candidate.metadata.get("skipped"):
                reason = str(candidate.metadata.get("reason", "Image edit was skipped."))
                validation_result = ValidationResult(
                    passed=False,
                    checklist={
                        **result.result.checklist,
                        "edit_attempted": False,
                    },
                    notes=reason,
                    metrics=result.result.metrics,
                )
                vlm_result = {
                    **vlm_result,
                    "passed": False,
                    "notes": reason,
                }
            diff_path = context.artifacts.save_image(
                self.name,
                f"diff_outside_mask_{candidate.id}.png",
                result.metrics.diff_image,
                result.metrics.to_dict(),
                metadata_filename=f"diff_outside_mask_{candidate.id}.metadata.json",
            )
            validations.append(
                {
                    "candidate_id": candidate.id,
                    "image_path": candidate.image_path,
                    "mask_path": mask_path,
                    "mask_overlay_path": mask_overlay_path,
                    "diff_path": diff_path,
                    "result": validation_result,
                    "vlm_result": vlm_result,
                }
            )

        selected = _select_candidate(validations)
        selected_passed = bool(getattr(selected["result"], "passed", False))
        context.artifacts.write_stage_json(
            self.name,
            "validation.json",
            {
                "selected_candidate_id": selected["candidate_id"],
                "selected_candidate_passed": selected_passed,
                "validations": validations,
            },
        )
        context.data["validation_summary"] = validations
        context.data["selected_candidate_id"] = selected["candidate_id"]
        context.data["selected_candidate_path"] = selected["image_path"]
        context.data["selected_candidate_passed"] = selected_passed


@dataclass(frozen=True)
class FinalStage:
    name: str = STAGE_FINAL

    def run(self, context: PipelineContext) -> None:
        selected_path = Path(context.data["selected_candidate_path"])
        selected_passed = bool(context.data.get("selected_candidate_passed", False))
        filename = "final.png" if selected_passed else "rejected.png"
        output_path = context.artifacts.path(self.name, filename)
        shutil.copy2(selected_path, output_path)
        context.logger.artifact_saved(
            self.name,
            output_path.relative_to(context.artifacts.run_root),
            "image",
        )
        context.artifacts.write_stage_json(
            self.name,
            "final_report.json",
            {
                "final_image": output_path if selected_passed else None,
                "rejected_image": None if selected_passed else output_path,
                "selected_candidate_id": context.data["selected_candidate_id"],
                "selected_candidate_passed": selected_passed,
                "validation": context.data["validation_summary"],
            },
        )
        if selected_passed:
            context.data["final_image_path"] = output_path
        else:
            context.data["final_image_path"] = None
            context.data["rejected_image_path"] = output_path


def build_reverse_side_pipeline(
    *,
    config: AppConfig,
    domain: DomainProfile,
) -> SemanticRepairPipeline:
    client = OpenRouterClient(config.openrouter)
    analyzer = VisionLanguageAnalyzer(
        client=client,
        model_id=config.openrouter.vlm_model,
        dry_run=config.dry_run,
    )
    editor = ImageEditor(
        client=client,
        model_id=config.openrouter.image_model,
        dry_run=config.dry_run,
    )
    validator = CandidateValidator(
        analyzer=analyzer,
        config=config.validation,
        dry_run=config.dry_run,
    )
    if config.repair.strategy == "parametric_latch":
        repair_stage = ParametricRepairStage(ParametricLatchRepairer())
    elif config.repair.strategy == "image_edit":
        repair_stage = ImageEditStage(editor)
    elif config.repair.strategy == "hybrid_latch_edit":
        repair_stage = HybridLatchEditStage(editor)
    else:
        raise ValueError(f"Unsupported repair strategy: {config.repair.strategy}")

    stages = [
        InputStage(),
        PreprocessStage(),
        MirrorStage(),
        RegionProposalStage(RegionProposer(analyzer)),
        ProposalSanitizerStage(),
        ProposalRefinerStage(),
        MaskBuilderStage(),
        repair_stage,
        CompositeStage(),
        ValidationStage(validator),
        FinalStage(),
    ]
    providers = {
        "vlm": f"openrouter/{config.openrouter.vlm_model}",
        "image_editor": f"openrouter/{config.openrouter.image_model}",
        "repair_strategy": config.repair.strategy,
    }
    return SemanticRepairPipeline(
        stages=stages,
        config=config,
        domain=domain,
        providers=providers,
    )


def _select_candidate(validations: list[dict[str, object]]) -> dict[str, object]:
    if not validations:
        raise RuntimeError("No candidates available for validation.")

    def sort_key(item: dict[str, object]) -> tuple[int, float]:
        result = item["result"]
        passed = bool(getattr(result, "passed", False))
        metrics = getattr(result, "metrics", {})
        mean = float(metrics.get("mean_abs_diff", 999999.0))
        return (0 if passed else 1, mean)

    return sorted(validations, key=sort_key)[0]


def _candidate_path(candidate: Candidate, metadata_key: str, fallback: object) -> Path:
    value = candidate.metadata.get(metadata_key)
    if value is None:
        value = fallback
    return value if isinstance(value, Path) else Path(str(value))


def _full_size_mask_from_crop(
    crop_mask: Image.Image,
    crop_region: CropRegion,
    image_size: tuple[int, int],
) -> Image.Image:
    full_mask = Image.new("L", image_size, 0)
    alpha = crop_mask.convert("L")
    if alpha.size != crop_region.size:
        alpha = alpha.resize(crop_region.size, Image.Resampling.BILINEAR)
    full_mask.paste(alpha, crop_region.box[:2])
    return full_mask


def _normalized_box_to_pixels(
    box: tuple[float, float, float, float],
    image_size: tuple[int, int],
) -> tuple[int, int, int, int]:
    width, height = image_size
    x1, y1, x2, y2 = box
    return (
        max(0, min(width, int(round(x1 * width)))),
        max(0, min(height, int(round(y1 * height)))),
        max(0, min(width, int(round(x2 * width)))),
        max(0, min(height, int(round(y2 * height)))),
    )


def _make_shape_edge_guide(image: Image.Image) -> Image.Image:
    gray = ImageOps.grayscale(image.convert("RGB"))
    edges = gray.filter(ImageFilter.FIND_EDGES)
    edges = ImageOps.autocontrast(edges)
    edges = edges.filter(ImageFilter.MaxFilter(3))
    guide = ImageOps.invert(edges).convert("RGBA")
    return guide
