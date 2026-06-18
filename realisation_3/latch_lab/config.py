from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class InputSpec:
    name: str
    latch_bbox: tuple[float, float, float, float]
    latch_hint: str


@dataclass(frozen=True)
class RunConfig:
    input_dir: Path
    output_dir: Path
    reference_input: Path
    reference_output: Path
    reference_latch_bbox: tuple[float, float, float, float]
    analysis_model: str
    image_model: str
    max_side: int
    image_size: str
    image_aspect_ratio: str
    validate: bool
    critique_attempts: int
    timeout_seconds: int


@dataclass(frozen=True)
class StrategySpec:
    name: str
    description: str
    prompt_kind: str
    reference_set: str
    needs_analysis: bool = False
    use_previous_candidate_base: bool = False
    attempts: int = 1


DEFAULT_INPUTS = [
    InputSpec(
        name="input_0.png",
        latch_bbox=(0.816, 0.502, 0.908, 0.642),
        latch_hint="thin satin-silver spring latch, same family as output_0",
    ),
    InputSpec(
        name="input_1.png",
        latch_bbox=(0.902, 0.465, 0.996, 0.705),
        latch_hint="rough silver rectangular latch/bolt on a white-handle lock",
    ),
    InputSpec(
        name="input_2.png",
        latch_bbox=(0.835, 0.590, 0.945, 0.765),
        latch_hint="small pale latch on a brass/gold lock mechanism",
    ),
    InputSpec(
        name="input_3.png",
        latch_bbox=(0.785, 0.465, 0.890, 0.655),
        latch_hint="white curved spring latch on a dark lock mechanism",
    ),
]


STRATEGY_LADDER = [
    StrategySpec(
        name="01_geo_prompt_only",
        description="Text-only baseline: mirror plus concise geometry instruction, no references.",
        prompt_kind="simple_geo",
        reference_set="none",
    ),
    StrategySpec(
        name="02_precision_no_flat_prompt",
        description="Detailed geometry prompt that avoids over-weighting the word flat.",
        prompt_kind="precision_geo",
        reference_set="none",
    ),
    StrategySpec(
        name="03_full_output_ref",
        description="Precision prompt plus full output_0 reference only.",
        prompt_kind="precision_geo",
        reference_set="output_full",
    ),
    StrategySpec(
        name="04_full_output_and_crop_ref",
        description="Precision prompt plus full output_0 and tight output_0 latch crop.",
        prompt_kind="precision_geo",
        reference_set="output_full_crop",
    ),
    StrategySpec(
        name="05_before_after_full_ref",
        description="Use full input_0 -> output_0 before/after references.",
        prompt_kind="precision_geo",
        reference_set="before_after_full",
    ),
    StrategySpec(
        name="06_vlm_spec_full_crop_ref",
        description="VLM writes target geometry, generator receives full/crop references and that spec.",
        prompt_kind="vlm_spec",
        reference_set="before_after_crop",
        needs_analysis=True,
    ),
    StrategySpec(
        name="07_critique_candidate_loop",
        description="Generate full image, validate, then retry from the previous candidate with targeted feedback.",
        prompt_kind="vlm_spec",
        reference_set="before_after_crop",
        needs_analysis=True,
        use_previous_candidate_base=True,
        attempts=3,
    ),
    StrategySpec(
        name="08_precision_candidate_loop",
        description="Start with precision prompt only, then refine the previous candidate using validator feedback.",
        prompt_kind="precision_geo",
        reference_set="none",
        use_previous_candidate_base=True,
        attempts=3,
    ),
    StrategySpec(
        name="09_vlm_spec_text_only",
        description="VLM sees references and writes the geometry, but generator receives only mirrored image plus text.",
        prompt_kind="vlm_spec",
        reference_set="none",
        needs_analysis=True,
    ),
    StrategySpec(
        name="10_vlm_spec_text_only_candidate_loop",
        description="VLM spec text-only generation, then refine previous candidate with targeted feedback.",
        prompt_kind="vlm_spec",
        reference_set="none",
        needs_analysis=True,
        use_previous_candidate_base=True,
        attempts=3,
    ),
    StrategySpec(
        name="11_full_output_ref_candidate_loop",
        description="Full output_0 reference only, then refine previous candidate with targeted feedback.",
        prompt_kind="precision_geo",
        reference_set="output_full",
        use_previous_candidate_base=True,
        attempts=3,
    ),
]
