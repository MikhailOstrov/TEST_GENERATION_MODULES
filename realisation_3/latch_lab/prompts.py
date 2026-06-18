from __future__ import annotations

import json

from .config import InputSpec, StrategySpec


TARGET_LANGUAGE = """The desired part is a thin spring-latch tongue, not a deadbolt.
Use shape language, not generic "flat block" language:
- smooth satin-silver main face aimed toward the camera;
- thin sheet-metal spring-latch family;
- crescent-like root cutouts/notches at the upper and lower root;
- rounded outer edges and subtle thickness;
- curved or sloped transition into the faceplate slot;
- realistic brushed-metal highlights and a small contact shadow.
Avoid wording that turns it into a plain rectangular slab, cuboid, thick block,
or square deadbolt."""


def build_analysis_prompt(input_spec: InputSpec) -> str:
    return f"""You are a mechanical visual analyst. Do not edit the image.

Images:
1. current mirrored product image;
2. current mirrored latch crop;
3. full input_0 before-reference;
4. full output_0 after-reference;
5. output_0 latch crop.

Current input file: {input_spec.name}
Known latch family hint: {input_spec.latch_hint}

The current product photo has been horizontally mirrored. The latch tongue is in
the correct location, but the visible side/orientation may be physically wrong
after mirroring.

Write the target latch geometry for the generation step. You must predict the
correct physical opposite-side view, not merely describe the current mirrored
latch.

Important language:
{TARGET_LANGUAGE}

Return a precise English technical specification with:
- root attachment and protrusion direction in image coordinates;
- target visible side/orientation;
- main face, root cutouts, top/bottom contour, free edge, thickness, bevel or
  curved transition;
- material, brushed-metal texture, highlights, shadows, contact occlusion;
- what must be preserved from the current product;
- negative constraints that prevent a blocky latch.
"""


def build_generation_prompt(
    *,
    strategy: StrategySpec,
    input_spec: InputSpec,
    target_spec: str | None,
    repair_feedback: str | None,
) -> str:
    if strategy.prompt_kind == "simple_geo":
        body = f"""Edit the mirrored product image. Correct only the latch tongue so it shows the physically correct side after mirroring.
Preserve the rest of the door-lock mechanism, camera angle, crop, lighting, metal texture, screws, handles, faceplate, and background.
Keep the output as the same full photograph, not a new composition."""
    else:
        spec_block = target_spec or TARGET_LANGUAGE
        body = f"""Edit Image 1, the mirrored full-frame product photo.

Image 1 is the only editable canvas. All reference images are evidence for the
latch geometry only. Do not copy their crop, pose, handle arrangement, white
background, or full composition.

The output must remain the same full photograph as Image 1: same aspect ratio,
same crop, same object position, same background, same handles, same screws,
same holes, same faceplate, same engraving, same lock body, same lighting. The
only intended change is the latch tongue side/orientation.

Target latch blueprint:
{spec_block}

Generation constraints:
- keep the latch root attached to the same faceplate slot;
- keep scale, perspective, and protrusion direction consistent with Image 1;
- use the same product's material and lighting;
- do not redesign handles, rosettes, screws, faceplate, holes, background, crop,
  engraving, lock body, or global camera angle;
- do not copy or rotate wrong latch pixels;
- do not generate a generic rectangular deadbolt, cuboid, slab, box, or thick
  plate;
- preserve spring-latch character: shaped root cutouts, rounded edges, subtle
  thickness, and curved/sloped root transition;
- if unsure, preserve Image 1 more strongly and make a smaller latch-only edit."""

    reference_note = reference_note_for(strategy.reference_set)
    repair_note = ""
    if repair_feedback:
        repair_note = f"""

Previous attempt failed. Regenerate from Image 1 and fix exactly these issues:
{repair_feedback}

Do not overcorrect by changing the whole product. Keep all correct parts of
Image 1 as-is and adjust only the latch nuance described above."""
    return f"""{body}

{reference_note}
{repair_note}

Return one edited full-frame product image only."""


def reference_note_for(reference_set: str) -> str:
    if reference_set == "none":
        return "No external visual references are provided. Use the prompt precisely."
    if reference_set == "output_full":
        return """Reference images after Image 1:
Image 2: full output_0 after-reference. Use it only for latch-side logic and realism. Do not copy its full composition or white background."""
    if reference_set == "output_full_crop":
        return """Reference images after Image 1:
Image 2: full output_0 after-reference. Use it only for latch-side logic and realism.
Image 3: tight output_0 latch crop. Use it for latch family, root cutouts, contour, and material.
Do not copy the full reference composition or white background."""
    if reference_set == "before_after_full":
        return """Reference images after Image 1:
Image 2: full input_0 before-reference.
Image 3: full output_0 after-reference.
Learn only the latch-side transformation from Image 2 to Image 3, then apply that transformation to Image 1. Do not copy their crop or global composition."""
    if reference_set == "before_after_crop":
        return """Reference images after Image 1:
Image 2: full input_0 before-reference.
Image 3: full output_0 after-reference.
Image 4: tight output_0 latch crop.
Learn the latch-side transformation from Image 2 to Image 3 and use Image 4 only for the small latch geometry/material. Do not copy reference crop, background, or full composition."""
    return ""


def build_validation_prompt(
    *,
    input_spec: InputSpec,
    strategy: StrategySpec,
    target_spec: str | None,
    metrics: dict[str, float],
    attempt: int,
) -> str:
    return f"""You are a strict visual QA reviewer for a product-photo edit.

Images:
1. mirrored baseline full image;
2. generated candidate full image;
3. mirrored baseline latch crop;
4. generated candidate latch crop;
5. full output_0 target reference;
6. output_0 target latch crop.

Input file: {input_spec.name}
Strategy: {strategy.name}
Attempt: {attempt}
Pixel diff metrics against mirrored baseline: {json.dumps(metrics, ensure_ascii=False)}

Target latch language:
{target_spec or TARGET_LANGUAGE}

Judge whether the candidate solved the latch correction while preserving the product.

For the latch, check:
- correct physical side/orientation;
- thin spring-latch family, not deadbolt/cuboid/slab;
- smooth satin-silver main face;
- crescent-like root cutouts/notches at top and bottom;
- rounded outer edges and subtle thickness;
- curved/sloped root transition into the faceplate slot;
- same root attachment, scale, perspective, material, and shadows.

For the full product, check:
- same crop, camera angle, handles, rosettes, screws, holes, faceplate, engraving,
  lock body, background, and lighting except the latch.

Return strict JSON only:
{{
  "passed": true or false,
  "global_composition_ok": true or false,
  "latch_location_ok": true or false,
  "latch_family_ok": true or false,
  "latch_geometry_ok": true or false,
  "latch_orientation_ok": true or false,
  "material_lighting_ok": true or false,
  "scores": {{
    "global_composition": 0-5,
    "latch_geometry": 0-5,
    "latch_orientation": 0-5,
    "material_lighting": 0-5
  }},
  "blocking_issues": ["specific issue"],
  "positive_notes": ["specific strength"],
  "repair_prompt": "concise next-attempt instruction with exact geometry corrections"
}}"""


def build_repair_feedback(validation: dict[str, object], metrics: dict[str, float]) -> str:
    changed_ratio = float(metrics.get("changed_channel_ratio", 1.0))
    lines = []
    if changed_ratio > 0.90 and validation.get("global_composition_ok") is not True:
        lines.append(
            f"The full image changed too much (changed_channel_ratio={changed_ratio:.3f}). Preserve the original product, crop, background, handles, screws, holes, faceplate, and lighting."
        )
    issues = validation.get("blocking_issues")
    if isinstance(issues, list):
        lines.extend(f"- {issue}" for issue in issues)
    repair_prompt = validation.get("repair_prompt")
    if isinstance(repair_prompt, str) and repair_prompt.strip():
        cleaned = repair_prompt.strip().replace("mask", "latch area").replace("Mask", "Latch area")
        lines.append(cleaned)
    if not lines:
        lines.append("The latch still needs correction. Keep the same product and improve only the latch geometry.")
    return "\n".join(lines)
