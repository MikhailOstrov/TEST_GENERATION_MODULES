from __future__ import annotations

import argparse
import base64
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, is_dataclass
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageOps


OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent
PHOTO_DIR = PROJECT_ROOT / "test_work" / "photos"


@dataclass(frozen=True)
class InputSpec:
    name: str
    latch_bbox: tuple[float, float, float, float]
    latch_hint: str


@dataclass(frozen=True)
class RunConfig:
    analysis_model: str
    image_models: list[str]
    input_dir: Path
    output_dir: Path
    reference_input: Path
    reference_output: Path
    reference_latch_bbox: tuple[float, float, float, float]
    max_side: int
    image_size: str
    image_aspect_ratio: str
    mode: str
    max_attempts: int
    timeout_seconds: int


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


def main() -> None:
    load_env(PROJECT_ROOT / ".env")
    args = parse_args()

    config = RunConfig(
        analysis_model=args.analysis_model or env("OPENROUTER_ANALYSIS_MODEL", "google/gemini-3.1-pro-preview"),
        image_models=args.image_models or parse_models(env("OPENROUTER_IMAGE_MODELS", "openai/gpt-5.4-image-2,google/gemini-3-pro-image-preview")),
        input_dir=args.input_dir.resolve(),
        output_dir=args.output_dir.resolve(),
        reference_input=args.reference_input.resolve(),
        reference_output=args.reference_output.resolve(),
        reference_latch_bbox=parse_bbox(args.reference_latch_bbox),
        max_side=args.max_side,
        image_size=args.image_size,
        image_aspect_ratio=args.image_aspect_ratio,
        mode=args.mode,
        max_attempts=args.max_attempts,
        timeout_seconds=args.timeout_seconds,
    )

    api_key = env("OPENROUTER_API_KEY", "")
    if not api_key:
        raise RuntimeError(f"OPENROUTER_API_KEY is missing. Put it into {PROJECT_ROOT / '.env'}.")

    run_root = make_run_root(config.output_dir, args.run_id)
    run_root.mkdir(parents=True, exist_ok=False)
    reference_root = run_root / "00_references"
    reference_root.mkdir(parents=True, exist_ok=True)
    reference_latch_crop = save_reference_assets(config, reference_root)

    summary: dict[str, Any] = {
        "created_at": datetime.now().astimezone().isoformat(),
        "purpose": "Mirror -> detailed latch prediction -> regeneration, without main pipeline or masks.",
        "config": config,
        "reference_latch_crop": reference_latch_crop,
        "records": [],
    }

    selected_names = set(args.only_inputs or [])
    for input_spec in DEFAULT_INPUTS:
        if selected_names and input_spec.name not in selected_names:
            continue
        input_path = config.input_dir / input_spec.name
        if not input_path.exists():
            continue
        record = run_one_input(
            api_key=api_key,
            config=config,
            input_spec=input_spec,
            input_path=input_path,
            run_root=run_root,
            reference_latch_crop=reference_latch_crop,
        )
        summary["records"].append(record)
        write_json(run_root / "summary.partial.json", summary)

    write_json(run_root / "summary.json", summary)
    make_top_sheet(run_root, summary)
    print(f"Run directory: {run_root}")
    print(f"Summary: {run_root / 'summary.json'}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Minimal latch prompt flow.")
    parser.add_argument("--input-dir", default=PHOTO_DIR, type=Path)
    parser.add_argument("--output-dir", default=ROOT / "runs", type=Path)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--reference-input", default=PHOTO_DIR / "input_0.png", type=Path)
    parser.add_argument("--reference-output", default=PHOTO_DIR / "output_0.png", type=Path)
    parser.add_argument("--reference-latch-bbox", default="0.74,0.47,0.86,0.66")
    parser.add_argument("--analysis-model", default=None)
    parser.add_argument("--image-models", nargs="*", default=None)
    parser.add_argument(
        "--mode",
        choices=["no_refs", "with_example_refs", "both"],
        default="both",
    )
    parser.add_argument("--only-inputs", nargs="*", default=None)
    parser.add_argument("--max-side", default=int(env("MAX_SIDE", "768")), type=int)
    parser.add_argument("--image-size", default=env("IMAGE_SIZE", "1K"))
    parser.add_argument("--image-aspect-ratio", default=env("IMAGE_ASPECT_RATIO", "none"))
    parser.add_argument("--max-attempts", default=3, type=int)
    parser.add_argument("--timeout-seconds", default=int(env("TIMEOUT_SECONDS", "180")), type=int)
    return parser.parse_args()


def run_one_input(
    *,
    api_key: str,
    config: RunConfig,
    input_spec: InputSpec,
    input_path: Path,
    run_root: Path,
    reference_latch_crop: Path,
) -> dict[str, Any]:
    input_root = run_root / input_spec.name.removesuffix(".png")
    input_root.mkdir(parents=True, exist_ok=True)
    original = load_image(input_path)
    preprocessed = fit_max_side(original, config.max_side)
    mirrored = ImageOps.mirror(preprocessed)

    original_path = save_image(original, input_root / "00_original.png")
    mirrored_path = save_image(mirrored, input_root / "01_mirrored.png")
    crop_box = normalized_to_pixels(expand_bbox(input_spec.latch_bbox, 0.045), mirrored.size)
    mirrored_crop_path = save_image(mirrored.crop(crop_box), input_root / "02_mirrored_latch_crop.png")

    mode_names = ["no_refs", "with_example_refs"] if config.mode == "both" else [config.mode]
    mode_records = []
    for mode_name in mode_names:
        mode_root = input_root / f"03_analysis_{mode_name}"
        mode_root.mkdir(parents=True, exist_ok=True)
        analysis_prompt = build_analysis_prompt(input_spec=input_spec, mode_name=mode_name)
        (mode_root / "analysis_prompt.txt").write_text(analysis_prompt, encoding="utf-8")
        analysis_images = [mirrored_path, mirrored_crop_path]
        if mode_name == "with_example_refs":
            analysis_images.extend([config.reference_input, config.reference_output, reference_latch_crop])
        analysis = complete_text_with_images(
            api_key=api_key,
            model=config.analysis_model,
            prompt=analysis_prompt,
            image_paths=analysis_images,
            timeout_seconds=config.timeout_seconds,
        )
        write_json(mode_root / "analysis.raw_response.json", analysis["raw"])
        (mode_root / "target_latch_spec.txt").write_text(analysis["text"], encoding="utf-8")

        generation_records = []
        for model_index, image_model in enumerate(config.image_models):
            generation_root = input_root / f"04_generate_{mode_name}_{safe_name(image_model)}"
            generation_root.mkdir(parents=True, exist_ok=True)
            generation_record = run_generation_loop(
                api_key=api_key,
                config=config,
                input_spec=input_spec,
                mode_name=mode_name,
                target_spec=analysis["text"],
                image_model=image_model,
                model_index=model_index,
                generation_root=generation_root,
                mirrored=mirrored,
                mirrored_path=mirrored_path,
                mirrored_crop_path=mirrored_crop_path,
                crop_box=crop_box,
                reference_latch_crop=reference_latch_crop,
            )
            write_json(generation_root / "metadata.json", generation_record)
            generation_records.append(generation_record)

        mode_record = {
            "mode": mode_name,
            "analysis_prompt": mode_root / "analysis_prompt.txt",
            "target_latch_spec": mode_root / "target_latch_spec.txt",
            "generations": generation_records,
        }
        mode_records.append(mode_record)

    input_record = {
        "input": input_path,
        "annotation": input_spec,
        "original": original_path,
        "mirrored": mirrored_path,
        "mirrored_latch_crop": mirrored_crop_path,
        "crop_box": crop_box,
        "modes": mode_records,
    }
    write_json(input_root / "metadata.json", input_record)
    make_input_sheet(input_root, input_record)
    return input_record


def build_analysis_prompt(*, input_spec: InputSpec, mode_name: str) -> str:
    reference_note = ""
    if mode_name == "with_example_refs":
        reference_note = """

Additional images are provided after the current mirrored input:
1. Example original input_0 before correction.
2. Example output_0 after correction.
3. A tight crop of the correct output_0 latch tongue.
Use these only to infer the correction logic and target latch-side geometry. Do not force every product to become the same latch family."""

    return f"""You are a mechanical visual analyst. Do not edit the image.

Analyze the current mirrored door-lock product photo and predict exactly how the latch tongue should look after correcting the simple mirror error.

Current input file: {input_spec.name}
Known latch family hint: {input_spec.latch_hint}

The image has already been horizontally mirrored. The latch is in the correct location, but a simple mirror shows the wrong physical side of the latch tongue.

Your task is to write a precise target specification for the image generation step.

Describe in detail:
- which part is the latch tongue and where its root attaches to the faceplate slot;
- what visible face should face the camera after correction;
- protrusion direction in image coordinates;
- broad face shape, free-end shape, root-side shape, top/bottom contour;
- bevels, rounded corners, scallops/cutouts, ramps, thickness;
- material, brushing, roughness, highlights, shadows, contact occlusion;
- how to preserve the current product's latch family, scale, perspective, and surrounding lock;
- negative constraints: what wrong latch types must not be generated.

Important: predict the correct latch for this specific product, not a generic latch.
If the latch is a spring latch, keep it thin and shaped; if it is a rectangular bolt, keep that family.
Do not ask for a cuboid/deadbolt unless the current product actually has that family.

Do not merely describe the currently visible mirrored latch. Mentally reconstruct
the physically correct opposite-side view first, then describe that target. For
the output_0-like spring latch family, the main camera-facing area should be a
broad flat plane, while the rear/root side should transition with a sloped or
curved bevel into the faceplate; it must not read as a straight cuboid wall.
{reference_note}

Return only a detailed technical target spec in English. No JSON."""


def build_generation_prompt(
    *,
    input_spec: InputSpec,
    mode_name: str,
    target_spec: str,
    repair_feedback: str | None = None,
) -> str:
    reference_note = ""
    if mode_name == "with_example_refs":
        reference_note = """

Additional reference images are provided only for task logic and latch-shape guidance. Keep the current input composition, not the reference composition."""
    repair_note = ""
    if repair_feedback:
        repair_note = f"""

Previous attempt failed validation. Do not continue editing the failed attempt.
Start again from the mirrored baseline image and fix only these issues:

{repair_feedback}

Pay special attention to exact latch geometry: the correct latch should not be a
plain rectangular cuboid. If this is an output_0-like spring latch, keep a broad
flat visible main plane, root-side scallops/cutouts, and a sloped/curved rear
transition toward the faceplate slot."""

    return f"""Edit this mirrored full-frame product photo.

The image has already been mirrored. Keep the whole product composition and camera view. The only semantic correction is the latch tongue side/orientation.

Use this target latch specification as the blueprint:

{target_spec}

Hard constraints:
- keep the latch root attached to the same faceplate slot;
- keep protrusion direction and scale consistent with the current image;
- do not redesign handles, rosettes, screws, faceplate, holes, background, or crop;
- do not generate a generic rectangular cuboid unless the target spec says this product is a rectangular bolt;
- do not copy/rotate the existing wrong latch pixels;
- keep material and lighting from the current product.
{reference_note}
{repair_note}

Return one edited full-frame product image."""


def run_generation_loop(
    *,
    api_key: str,
    config: RunConfig,
    input_spec: InputSpec,
    mode_name: str,
    target_spec: str,
    image_model: str,
    model_index: int,
    generation_root: Path,
    mirrored: Image.Image,
    mirrored_path: Path,
    mirrored_crop_path: Path,
    crop_box: tuple[int, int, int, int],
    reference_latch_crop: Path,
) -> dict[str, Any]:
    attempts: list[dict[str, Any]] = []
    repair_feedback: str | None = None
    previous_candidate_path: Path | None = None
    selected_attempt: int | None = None

    for attempt_index in range(max(1, config.max_attempts)):
        attempt_root = generation_root / f"attempt_{attempt_index:02d}"
        attempt_root.mkdir(parents=True, exist_ok=True)
        generation_prompt = build_generation_prompt(
            input_spec=input_spec,
            mode_name=mode_name,
            target_spec=target_spec,
            repair_feedback=repair_feedback,
        )
        (attempt_root / "generation_prompt.txt").write_text(generation_prompt, encoding="utf-8")

        reference_paths, captions = generation_references(
            config=config,
            mode_name=mode_name,
            reference_latch_crop=reference_latch_crop,
            previous_candidate_path=previous_candidate_path,
        )
        try:
            result = generate_image(
                api_key=api_key,
                model=image_model,
                prompt=generation_prompt,
                image_path=mirrored_path,
                reference_image_paths=reference_paths,
                reference_captions=captions,
                image_size=config.image_size,
                image_aspect_ratio=config.image_aspect_ratio,
                seed=model_index * 100 + attempt_index,
                timeout_seconds=config.timeout_seconds,
            )
        except Exception as exc:
            attempt_record = {
                "attempt": attempt_index,
                "error": f"{type(exc).__name__}: {exc}",
            }
            write_json(attempt_root / "metadata.json", attempt_record)
            attempts.append(attempt_record)
            break

        write_json(attempt_root / "raw_response.json", result["raw"])
        if not result["images"]:
            attempt_record = {
                "attempt": attempt_index,
                "error": "No image output returned.",
                "text": result["text"],
            }
            write_json(attempt_root / "metadata.json", attempt_record)
            attempts.append(attempt_record)
            break

        candidate = fit_to_size(result["images"][0], mirrored.size)
        candidate_path = save_image(candidate, attempt_root / "candidate_00.png")
        candidate_crop = candidate.crop(crop_box)
        candidate_crop_path = save_image(candidate_crop, attempt_root / "candidate_latch_crop.png")
        diff = diff_image(mirrored, candidate)
        diff_path = save_image(diff, attempt_root / "diff_from_mirror.png")
        metrics = diff_metrics(mirrored, candidate)
        debug_path = save_image(
            make_debug_sheet(
                [
                    ("mirrored baseline", mirrored),
                    ("mirrored latch zoom", load_image(mirrored_crop_path)),
                    (f"attempt {attempt_index}", candidate),
                    (f"attempt {attempt_index} latch zoom", candidate_crop),
                    ("diff from mirror", diff),
                ],
                columns=3,
            ),
            attempt_root / "debug_sheet.png",
        )

        validation = validate_candidate(
            api_key=api_key,
            config=config,
            input_spec=input_spec,
            mode_name=mode_name,
            target_spec=target_spec,
            mirrored_path=mirrored_path,
            mirrored_crop_path=mirrored_crop_path,
            candidate_path=candidate_path,
            candidate_crop_path=candidate_crop_path,
            reference_latch_crop=reference_latch_crop,
            metrics=metrics,
            attempt_index=attempt_index,
            output_dir=attempt_root,
        )
        auto_passed = bool(validation["parsed"].get("passed")) and metrics.get(
            "changed_channel_ratio",
            1.0,
        ) <= 0.85

        attempt_record = {
            "attempt": attempt_index,
            "candidate": candidate_path,
            "candidate_latch_crop": candidate_crop_path,
            "diff": diff_path,
            "debug_sheet": debug_path,
            "metrics": metrics,
            "text": result["text"],
            "image_source_count": len(result["image_sources"]),
            "validation": validation["parsed"],
            "validation_raw_response": validation["raw_response"],
            "validation_prompt": validation["prompt"],
            "auto_passed": auto_passed,
        }
        write_json(attempt_root / "metadata.json", attempt_record)
        attempts.append(attempt_record)

        if auto_passed:
            selected_attempt = attempt_index
            break

        repair_feedback = build_repair_feedback(validation["parsed"], metrics)
        previous_candidate_path = candidate_path

    if selected_attempt is None:
        selected_attempt = best_attempt_index(attempts)

    selected = attempts[selected_attempt] if attempts and selected_attempt is not None else {}
    record = {
        "model": image_model,
        "max_attempts": config.max_attempts,
        "passed": bool(selected.get("auto_passed")),
        "selected_attempt": selected_attempt,
        "attempts": attempts,
    }
    for key in ["candidate", "candidate_latch_crop", "diff", "debug_sheet", "metrics"]:
        if key in selected:
            record[key] = selected[key]

    make_generation_sheet(generation_root, mirrored_crop_path, attempts)
    return record


def generation_references(
    *,
    config: RunConfig,
    mode_name: str,
    reference_latch_crop: Path,
    previous_candidate_path: Path | None,
) -> tuple[list[Path], list[str]]:
    reference_paths: list[Path] = []
    captions: list[str] = []
    if mode_name == "with_example_refs":
        reference_paths.extend([config.reference_input, config.reference_output, reference_latch_crop])
        captions.extend(
            [
                "Example input before correction. Use only to understand the task.",
                "Example target after correction. Use only for latch-side logic and shape, not composition.",
                "Close-up reference crop of the desired latch tongue shape. Use shape only.",
            ]
        )
    if previous_candidate_path is not None:
        reference_paths.append(previous_candidate_path)
        captions.append(
            "Failed previous attempt. Do not copy it. Use it only to understand what the validation critique refers to."
        )
    return reference_paths, captions


def validate_candidate(
    *,
    api_key: str,
    config: RunConfig,
    input_spec: InputSpec,
    mode_name: str,
    target_spec: str,
    mirrored_path: Path,
    mirrored_crop_path: Path,
    candidate_path: Path,
    candidate_crop_path: Path,
    reference_latch_crop: Path,
    metrics: dict[str, float],
    attempt_index: int,
    output_dir: Path,
) -> dict[str, Any]:
    prompt = build_validation_prompt(
        input_spec=input_spec,
        mode_name=mode_name,
        target_spec=target_spec,
        metrics=metrics,
        attempt_index=attempt_index,
    )
    prompt_path = output_dir / "validation_prompt.txt"
    prompt_path.write_text(prompt, encoding="utf-8")
    images = [mirrored_path, candidate_path, mirrored_crop_path, candidate_crop_path]
    if mode_name == "with_example_refs":
        images.extend([config.reference_input, config.reference_output, reference_latch_crop])
    try:
        result = complete_text_with_images(
            api_key=api_key,
            model=config.analysis_model,
            prompt=prompt,
            image_paths=images,
            timeout_seconds=config.timeout_seconds,
            json_response=True,
        )
    except Exception as exc:
        parsed = {
            "passed": False,
            "blocking_issues": [f"Validation failed: {type(exc).__name__}: {exc}"],
            "repair_prompt": "Validation failed. Regenerate from the mirrored baseline while preserving composition and correcting only the latch.",
        }
        return {
            "parsed": parsed,
            "raw_response": None,
            "prompt": prompt_path,
        }

    raw_path = output_dir / "validation.raw_response.json"
    write_json(raw_path, result["raw"])
    parsed = parse_json_object(result["text"])
    if not parsed:
        parsed = {
            "passed": False,
            "blocking_issues": ["Validator did not return parseable JSON."],
            "repair_prompt": result["text"][:1200],
            "raw_text": result["text"],
        }
    write_json(output_dir / "validation.json", parsed)
    return {
        "parsed": parsed,
        "raw_response": raw_path,
        "prompt": prompt_path,
    }


def build_validation_prompt(
    *,
    input_spec: InputSpec,
    mode_name: str,
    target_spec: str,
    metrics: dict[str, float],
    attempt_index: int,
) -> str:
    reference_note = ""
    if mode_name == "with_example_refs":
        reference_note = """

Images 5-7 are task references: original input_0, target output_0, and target latch crop.
Use them only to validate correction logic and shape where relevant."""
    return f"""You are a strict visual QA reviewer for a product photo edit.

Images are provided in this order:
1. Mirrored baseline full image.
2. Candidate full image.
3. Mirrored baseline latch zoom.
4. Candidate latch zoom.
{reference_note}

Input file: {input_spec.name}
Latch family hint: {input_spec.latch_hint}
Attempt index: {attempt_index}
Pixel diff metrics against mirrored baseline: {json.dumps(metrics, ensure_ascii=False)}

Target latch specification:
{target_spec}

Judge the candidate as a full product image, not just as a crop. The composition
must remain the mirrored baseline composition: same object position, same crop,
same faceplate, handles, screws, holes, material, and background except for the
latch correction.

For the latch itself, be precise about geometry. The correct latch must match
the target spec, including:
- correct root attachment in the same faceplate slot;
- correct protrusion direction;
- correct visible side/orientation;
- broad main camera-facing plane where required;
- rear/root-side bevel or curved transition where required, not a straight
  cuboid wall;
- scallops/cutouts, rounded corners, thickness, material, and shadows where
  the target spec requires them.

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
  "blocking_issues": ["specific issue 1", "specific issue 2"],
  "positive_notes": ["what is already correct"],
  "repair_prompt": "One concise but detailed prompt for the next attempt. It must say exactly what to change in geometry and what to preserve."
}}

Set "passed" to true only if the candidate is acceptable as a final product
image and needs no more regeneration."""


def build_repair_feedback(validation: dict[str, Any], metrics: dict[str, float]) -> str:
    changed_ratio = metrics.get("changed_channel_ratio", 1.0)
    if bool(validation.get("passed")) and changed_ratio > 0.85:
        return (
            "The latch geometry was judged acceptable, but the full image changed too much "
            f"(changed_channel_ratio={changed_ratio:.3f}). Regenerate from the mirrored baseline. "
            "Preserve the exact original composition, object position, crop, background/alpha, "
            "faceplate, handles, screws, text/engraving, holes, lock body, lighting, and material. "
            "Only the latch tongue geometry may change. Keep the accepted latch traits: flat "
            "camera-facing main plane, correct root scallops/cutouts, rightward protrusion, satin "
            "silver material, and hidden rear-side bevel/transition."
        )
    repair_prompt = str(validation.get("repair_prompt") or "").strip()
    issues = validation.get("blocking_issues")
    if isinstance(issues, list) and issues:
        issue_text = "\n".join(f"- {issue}" for issue in issues)
    else:
        issue_text = "- Candidate failed validation, but no specific issues were returned."
    if repair_prompt:
        return f"Blocking issues:\n{issue_text}\n\nNext correction:\n{repair_prompt}"
    return f"Blocking issues:\n{issue_text}"


def best_attempt_index(attempts: list[dict[str, Any]]) -> int | None:
    if not attempts:
        return None
    best_index = 0
    best_score = -1.0
    for index, attempt in enumerate(attempts):
        validation = attempt.get("validation")
        score = 0.0
        if isinstance(validation, dict):
            scores = validation.get("scores")
            if isinstance(scores, dict):
                for key in ["global_composition", "latch_geometry", "latch_orientation", "material_lighting"]:
                    try:
                        score += float(scores.get(key, 0))
                    except (TypeError, ValueError):
                        pass
        if "candidate" in attempt and score >= best_score:
            best_score = score
            best_index = index
    return best_index


def make_generation_sheet(
    generation_root: Path,
    mirrored_crop_path: Path,
    attempts: list[dict[str, Any]],
) -> None:
    items: list[tuple[str, Image.Image]] = [("mirrored latch zoom", load_image(mirrored_crop_path))]
    for attempt in attempts:
        if "candidate_latch_crop" in attempt:
            crop_path = Path(str(attempt["candidate_latch_crop"]))
            items.append((f"attempt {attempt['attempt']} crop", load_image(crop_path)))
        if "candidate" in attempt:
            candidate_path = Path(str(attempt["candidate"]))
            items.append((f"attempt {attempt['attempt']} full", load_image(candidate_path)))
    if len(items) > 1:
        save_image(make_debug_sheet(items, thumb_size=(300, 260), columns=3), generation_root / "attempts_sheet.png")


def save_reference_assets(config: RunConfig, output_dir: Path) -> Path:
    reference_output = load_image(config.reference_output)
    crop_box = normalized_to_pixels(expand_bbox(config.reference_latch_bbox, 0.025), reference_output.size)
    crop = reference_output.crop(crop_box)
    crop_path = save_image(crop, output_dir / "output0_latch_crop.png")
    save_image(load_image(config.reference_input), output_dir / "input0_reference.png")
    save_image(reference_output, output_dir / "output0_reference.png")
    write_json(
        output_dir / "metadata.json",
        {
            "reference_input": config.reference_input,
            "reference_output": config.reference_output,
            "reference_latch_bbox": config.reference_latch_bbox,
            "crop_box": crop_box,
            "crop": crop_path,
        },
    )
    return crop_path


def complete_text_with_images(
    *,
    api_key: str,
    model: str,
    prompt: str,
    image_paths: list[Path],
    timeout_seconds: int,
    json_response: bool = False,
) -> dict[str, Any]:
    content = [{"type": "text", "text": prompt}]
    content.extend(image_content(path) for path in image_paths)
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
    }
    if json_response:
        payload["response_format"] = {"type": "json_object"}
    raw = post_openrouter(api_key, payload, timeout_seconds)
    return {
        "raw": raw,
        "text": extract_text(raw),
    }


def generate_image(
    *,
    api_key: str,
    model: str,
    prompt: str,
    image_path: Path,
    reference_image_paths: list[Path],
    reference_captions: list[str],
    image_size: str,
    image_aspect_ratio: str,
    seed: int,
    timeout_seconds: int,
) -> dict[str, Any]:
    content = [{"type": "text", "text": prompt}, image_content(image_path)]
    for index, path in enumerate(reference_image_paths):
        if index < len(reference_captions):
            content.append({"type": "text", "text": reference_captions[index]})
        content.append(image_content(path))
    image_config: dict[str, Any] = {"image_size": image_size}
    if image_aspect_ratio.lower() not in {"", "none", "auto", "preserve"}:
        image_config["aspect_ratio"] = image_aspect_ratio

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "modalities": ["image", "text"],
        "image_config": image_config,
        "seed": seed,
    }
    raw = post_openrouter(api_key, payload, timeout_seconds)
    sources = extract_image_sources(raw)
    images = [source_to_image(source, timeout_seconds) for source in sources]
    return {
        "raw": raw,
        "text": extract_text(raw),
        "image_sources": sources,
        "images": images,
    }


def post_openrouter(api_key: str, payload: dict[str, Any], timeout_seconds: int) -> dict[str, Any]:
    request = urllib.request.Request(
        OPENROUTER_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": env("OPENROUTER_SITE_URL", "http://localhost"),
            "X-Title": env("OPENROUTER_APP_NAME", "door-latch-prompt-flow"),
        },
        method="POST",
    )
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            details = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"OpenRouter HTTP {exc.code}: {details}") from exc
        except Exception as exc:
            last_error = exc
            if attempt == 1:
                raise
            time.sleep(1.0)
    raise RuntimeError(f"OpenRouter request failed: {last_error}")


def image_content(path: Path) -> dict[str, Any]:
    return {
        "type": "image_url",
        "image_url": {"url": image_to_data_url(path)},
    }


def extract_text(raw: dict[str, Any]) -> str:
    choices = raw.get("choices") or []
    if not choices:
        return ""
    message = choices[0].get("message") or {}
    content = message.get("content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text") or ""))
        return "\n".join(parts)
    return ""


def parse_json_object(text: str) -> dict[str, Any]:
    stripped = text.strip()
    if not stripped:
        return {}
    candidates = [stripped]
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start >= 0 and end > start:
        candidates.append(stripped[start : end + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return {}


def extract_image_sources(raw: dict[str, Any]) -> list[str]:
    found: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, str):
            if value.startswith("data:image/") or looks_like_image_url(value):
                found.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(raw)
    deduped: list[str] = []
    seen: set[str] = set()
    for item in found:
        if item not in seen:
            deduped.append(item)
            seen.add(item)
    return deduped


def source_to_image(source: str, timeout_seconds: int) -> Image.Image:
    if source.startswith("data:image/"):
        payload = source.split(",", 1)[1]
        return Image.open(BytesIO(base64.b64decode(payload))).convert("RGBA")
    with urllib.request.urlopen(source, timeout=timeout_seconds) as response:
        return Image.open(BytesIO(response.read())).convert("RGBA")


def image_to_data_url(path: Path) -> str:
    suffix = path.suffix.lower().lstrip(".") or "png"
    mime = "jpeg" if suffix in {"jpg", "jpeg"} else suffix
    return f"data:image/{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def make_input_sheet(input_root: Path, input_record: dict[str, Any]) -> None:
    items: list[tuple[str, Image.Image]] = [
        ("mirrored", load_image(Path(str(input_record["mirrored"])))),
        ("mirrored latch crop", load_image(Path(str(input_record["mirrored_latch_crop"])))),
    ]
    for mode in input_record["modes"]:
        for generation in mode["generations"]:
            if "candidate" not in generation:
                continue
            label = f"{mode['mode']} {generation['model'].split('/')[-1]}"
            items.append((label, load_image(Path(str(generation["candidate"]))) ))
            items.append((f"{label} crop", load_image(Path(str(generation["candidate_latch_crop"]))) ))
    save_image(make_debug_sheet(items, columns=3), input_root / "debug_sheet.png")


def make_top_sheet(run_root: Path, summary: dict[str, Any]) -> None:
    items: list[tuple[str, Image.Image]] = []
    for record in summary["records"]:
        items.append((f"{Path(str(record['input'])).name} mirror", load_image(Path(str(record["mirrored_latch_crop"])))))
        for mode in record["modes"]:
            for generation in mode["generations"]:
                if "candidate_latch_crop" in generation:
                    label = f"{Path(str(record['input'])).stem} {mode['mode']} {generation['model'].split('/')[-1]}"
                    items.append((label, load_image(Path(str(generation["candidate_latch_crop"])))))
    if items:
        save_image(make_debug_sheet(items, thumb_size=(300, 260), columns=3), run_root / "latch_crop_sheet.png")


def make_debug_sheet(
    items: list[tuple[str, Image.Image]],
    *,
    thumb_size: tuple[int, int] = (320, 320),
    columns: int = 3,
) -> Image.Image:
    if not items:
        return Image.new("RGBA", thumb_size, (245, 245, 245, 255))
    label_height = 30
    rows = (len(items) + columns - 1) // columns
    sheet = Image.new(
        "RGBA",
        (columns * thumb_size[0], rows * (thumb_size[1] + label_height)),
        (245, 245, 245, 255),
    )
    draw = ImageDraw.Draw(sheet)
    for index, (label, image) in enumerate(items):
        col = index % columns
        row = index // columns
        left = col * thumb_size[0]
        top = row * (thumb_size[1] + label_height)
        draw.rectangle((left, top, left + thumb_size[0], top + label_height), fill=(225, 225, 225, 255))
        draw.text((left + 8, top + 9), label[:48], fill=(20, 20, 20, 255))
        thumb = image.copy().convert("RGBA")
        thumb.thumbnail(thumb_size, Image.Resampling.LANCZOS)
        sheet.alpha_composite(
            thumb,
            (
                left + (thumb_size[0] - thumb.width) // 2,
                top + label_height + (thumb_size[1] - thumb.height) // 2,
            ),
        )
    return sheet


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def env(key: str, default: str) -> str:
    return os.environ.get(key, default)


def parse_models(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def parse_bbox(value: str) -> tuple[float, float, float, float]:
    parts = [float(part.strip()) for part in value.split(",")]
    if len(parts) != 4:
        raise ValueError("bbox must have x1,y1,x2,y2")
    return (parts[0], parts[1], parts[2], parts[3])


def expand_bbox(
    bbox: tuple[float, float, float, float],
    amount: float,
) -> tuple[float, float, float, float]:
    x1, y1, x2, y2 = bbox
    return (
        max(0.0, x1 - amount),
        max(0.0, y1 - amount),
        min(1.0, x2 + amount),
        min(1.0, y2 + amount),
    )


def normalized_to_pixels(
    bbox: tuple[float, float, float, float],
    size: tuple[int, int],
) -> tuple[int, int, int, int]:
    width, height = size
    x1, y1, x2, y2 = bbox
    return (
        int(round(x1 * width)),
        int(round(y1 * height)),
        int(round(x2 * width)),
        int(round(y2 * height)),
    )


def fit_max_side(image: Image.Image, max_side: int) -> Image.Image:
    working = image.convert("RGBA")
    side = max(working.size)
    if side <= max_side:
        return working
    scale = max_side / float(side)
    return working.resize(
        (round(working.width * scale), round(working.height * scale)),
        Image.Resampling.LANCZOS,
    )


def fit_to_size(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    working = image.convert("RGBA")
    if working.size == size:
        return working
    return ImageOps.fit(working, size, method=Image.Resampling.LANCZOS)


def diff_image(a: Image.Image, b: Image.Image) -> Image.Image:
    diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
    return ImageOps.autocontrast(diff).convert("RGBA")


def diff_metrics(a: Image.Image, b: Image.Image) -> dict[str, float]:
    diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
    hist = diff.histogram()
    total = a.width * a.height
    changed = 0
    means = []
    for channel in range(3):
        offset = channel * 256
        means.append(sum(value * hist[offset + value] for value in range(256)) / total)
    for value in range(1, 256):
        changed += hist[value] + hist[256 + value] + hist[512 + value]
    return {
        "mean_abs_diff_r": means[0],
        "mean_abs_diff_g": means[1],
        "mean_abs_diff_b": means[2],
        "changed_channel_ratio": changed / float(total * 3),
    }


def safe_name(value: str) -> str:
    return value.replace("/", "__").replace(":", "_").replace(" ", "_")


def looks_like_image_url(value: str) -> bool:
    lower = value.lower()
    return (lower.startswith("http://") or lower.startswith("https://")) and any(
        lower.endswith(suffix) or suffix in lower
        for suffix in [".png", ".jpg", ".jpeg", ".webp"]
    )


def load_image(path: Path) -> Image.Image:
    return ImageOps.exif_transpose(Image.open(path)).convert("RGBA")


def save_image(image: Image.Image, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


def make_run_root(output_dir: Path, run_id: str | None) -> Path:
    if run_id:
        return output_dir / run_id
    output_dir.mkdir(parents=True, exist_ok=True)
    numeric = [int(path.name) for path in output_dir.iterdir() if path.is_dir() and path.name.isdigit()]
    return output_dir / str(max(numeric, default=0) + 1)


def jsonable(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if is_dataclass(value):
        return jsonable(asdict(value))
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    return value


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(jsonable(payload), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
