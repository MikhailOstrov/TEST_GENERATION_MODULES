from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from src.core.config import load_config
from src.core.schemas import to_jsonable
from src.experiments.latch_variant_lab import DEFAULT_ANNOTATIONS, InputAnnotation
from src.image_ops.debug import make_debug_sheet
from src.image_ops.io import load_image, save_image
from src.image_ops.preprocess import ImagePreprocessor
from src.image_ops.transforms import mirror_horizontal
from src.providers.openrouter_client import OpenRouterClient

SRC_ROOT = Path(__file__).resolve().parents[1]
REALISATION_ROOT = SRC_ROOT.parent
PROJECT_ROOT = REALISATION_ROOT.parent
PHOTO_DIR = PROJECT_ROOT / "test_work" / "photos"


@dataclass(frozen=True)
class PromptVariation:
    name: str
    prompt: str
    reference_paths: list[Path]
    reference_captions: list[str]


@dataclass(frozen=True)
class PreparedInput:
    annotation: InputAnnotation
    original: Image.Image
    preprocessed: Image.Image
    mirrored: Image.Image
    mirrored_path: Path
    mask: Image.Image
    mask_path: Path
    crop_box: tuple[int, int, int, int]


MANUAL_REFERENCE_SPEC = """Target latch tongue shape:
- a spring latch tongue, not a deadbolt and not a rectangular brick;
- attached to the vertical faceplate slot on its root side and protruding horizontally outward;
- one broad satin-silver front face is visible to the camera;
- the front face is mostly flat/slightly convex, with soft rounded bevels;
- the free outer end has only a narrow rounded vertical side bevel;
- near the faceplate slot, the top and bottom edges have shallow crescent/scallop cutouts;
- the part is thin and sheet-like, not a thick square block;
- brushed metal grain and soft product-photo shadows match the current lock."""


def main() -> None:
    args = _parse_args()
    config = load_config(config_path=args.config, env_path=args.env)
    client = OpenRouterClient(config.openrouter)

    output_root = args.output_root if args.output_root.is_absolute() else Path.cwd() / args.output_root
    run_root = _make_run_root(output_root, args.run_id)
    run_root.mkdir(parents=True, exist_ok=False)

    input_dir = args.input_dir.resolve()
    reference_image_path = args.reference_image.resolve()
    reference_dir = run_root / "00_reference"
    reference_crop_path = _save_reference_crop(
        reference_image_path=reference_image_path,
        bbox=_parse_bbox(args.reference_bbox),
        output_dir=reference_dir,
    )
    reference_spec = (
        _generate_reference_spec(
            client=client,
            model=config.openrouter.vlm_model,
            reference_crop_path=reference_crop_path,
            output_dir=reference_dir,
        )
        if args.generate_reference_spec
        else MANUAL_REFERENCE_SPEC
    )
    (reference_dir / "reference_latch_spec.txt").write_text(reference_spec, encoding="utf-8")

    records: list[dict[str, Any]] = []
    top_debug_items: list[tuple[str, Image.Image]] = [
        ("reference latch crop", load_image(reference_crop_path)),
    ]
    selected_inputs = set(args.only_inputs or [])

    for annotation in DEFAULT_ANNOTATIONS:
        if selected_inputs and annotation.input_name not in selected_inputs:
            continue
        input_path = input_dir / annotation.input_name
        if not input_path.exists():
            continue
        prepared = _prepare_input(
            input_path=input_path,
            annotation=annotation,
            max_side=args.max_side,
            run_root=run_root,
            mask_expand=args.mask_expand,
        )
        variations = _variations_for_input(
            annotation=annotation,
            reference_crop_path=reference_crop_path,
            reference_spec=reference_spec,
            sweep_input0=args.sweep_input0,
            force_variation=args.force_variation,
        )
        input_records = []
        input_debug_items: list[tuple[str, Image.Image]] = [
            ("original", prepared.original),
            ("mirrored baseline", prepared.mirrored),
            ("focus mask", ImageOps.colorize(prepared.mask, black="black", white="white").convert("RGBA")),
        ]
        for variation_index, variation in enumerate(variations):
            variation_record = _run_variation(
                client=client,
                model=config.openrouter.image_model,
                prepared=prepared,
                variation=variation,
                variation_index=variation_index,
                input_root=run_root / annotation.input_name.removesuffix(".png"),
                aspect_ratio=args.aspect_ratio,
                image_size=args.image_size,
            )
            input_records.append(variation_record)
            top_debug_items.append(
                (
                    f"{annotation.input_name} {variation.name}",
                    load_image(Path(str(variation_record["candidate"]))),
                )
            )
            input_debug_items.extend(
                [
                    (variation.name, load_image(Path(str(variation_record["candidate"])))),
                    (f"{variation.name} latch crop", load_image(Path(str(variation_record["latch_crop"])))),
                    (f"{variation.name} diff", load_image(Path(str(variation_record["diff"])))),
                ]
            )

        input_debug_path = save_image(
            make_debug_sheet(input_debug_items, columns=3),
            run_root / annotation.input_name.removesuffix(".png") / "debug_sheet.png",
        )
        records.append(
            {
                "input": input_path,
                "annotation": annotation,
                "debug_sheet": input_debug_path,
                "variations": input_records,
            }
        )

    summary = {
        "created_at": datetime.now().astimezone().isoformat(),
        "purpose": "Prompt engineering lab for full-frame mirrored latch regeneration.",
        "reference_image": reference_image_path,
        "reference_crop": reference_crop_path,
        "reference_spec": reference_dir / "reference_latch_spec.txt",
        "model": config.openrouter.image_model,
        "vlm_model": config.openrouter.vlm_model,
        "max_side": args.max_side,
        "mask_expand": args.mask_expand,
        "records": records,
    }
    _write_json(run_root / "summary.json", summary)
    save_image(make_debug_sheet(top_debug_items, columns=3), run_root / "debug_sheet.png")
    print(f"Run directory: {run_root}")
    print(f"Summary: {run_root / 'summary.json'}")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prompt lab for latch full-frame image edits.")
    parser.add_argument("--input-dir", default=PHOTO_DIR, type=Path)
    parser.add_argument("--reference-image", default=PHOTO_DIR / "output_0.png", type=Path)
    parser.add_argument("--reference-bbox", default="0.74,0.47,0.86,0.66")
    parser.add_argument("--config", default=REALISATION_ROOT / "configs" / "default.yaml", type=Path)
    parser.add_argument("--env", default=PROJECT_ROOT / ".env", type=Path)
    parser.add_argument("--output-root", default=REALISATION_ROOT / "runs", type=Path)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--max-side", default=1024, type=int)
    parser.add_argument("--mask-expand", default=0.018, type=float)
    parser.add_argument("--aspect-ratio", default="1:1")
    parser.add_argument("--image-size", default="2K")
    parser.add_argument("--generate-reference-spec", action="store_true")
    parser.add_argument(
        "--only-inputs",
        nargs="*",
        default=None,
        help="Optional input filenames to run, e.g. input_3.png.",
    )
    parser.add_argument(
        "--sweep-input0",
        action="store_true",
        help="Run extra prompt variants on input_0 where output_0 is available.",
    )
    parser.add_argument(
        "--force-variation",
        choices=[
            "strict_reference_shape",
            "preserve_silhouette_surface_turn",
            "two_stage_blueprint_reference",
            "preserve_latch_family",
        ],
        default=None,
    )
    return parser.parse_args()


def _save_reference_crop(
    *,
    reference_image_path: Path,
    bbox: tuple[float, float, float, float],
    output_dir: Path,
) -> Path:
    reference = load_image(reference_image_path)
    crop_box = _normalized_to_pixels(_expand_bbox(bbox, 0.025), reference.size)
    crop = reference.crop(crop_box)
    crop_path = save_image(crop, output_dir / "reference_latch_crop.png")
    _write_json(
        output_dir / "metadata.json",
        {"reference_image": reference_image_path, "bbox": bbox, "crop_box": crop_box},
    )
    return crop_path


def _generate_reference_spec(
    *,
    client: OpenRouterClient,
    model: str,
    reference_crop_path: Path,
    output_dir: Path,
) -> str:
    prompt = """Describe this door-latch tongue as a target for an image-edit model.

Focus only on geometry, orientation, visible faces, bevels, notches, material, and contact shadows.
Do not describe the whole lock.
Mention negative constraints: what this latch is not.
Return a compact, precise technical description in English bullet points."""
    result = client.complete_text_with_images(
        model=model,
        prompt=prompt,
        image_paths=[reference_crop_path],
        json_response=False,
    )
    _write_json(output_dir / "reference_spec.raw_response.json", result.raw)
    return result.text.strip() or MANUAL_REFERENCE_SPEC


def _prepare_input(
    *,
    input_path: Path,
    annotation: InputAnnotation,
    max_side: int,
    run_root: Path,
    mask_expand: float,
) -> PreparedInput:
    input_root = run_root / annotation.input_name.removesuffix(".png")
    original = load_image(input_path)
    preprocessed = ImagePreprocessor(max_side=max_side).run(original).image
    mirrored, _ = mirror_horizontal(preprocessed)
    mirrored_path = save_image(mirrored, input_root / "02_mirrored_baseline.png")
    save_image(original, input_root / "00_original.png")
    save_image(preprocessed, input_root / "01_preprocessed.png")
    mask_bbox = _expand_bbox(annotation.latch_bbox, mask_expand)
    mask = _mask_from_bbox(mirrored.size, mask_bbox, blur=2)
    mask_path = save_image(mask, input_root / "03_focus_mask.png")
    crop_box = _normalized_to_pixels(_expand_bbox(annotation.latch_bbox, mask_expand * 2.5), mirrored.size)
    _write_json(
        input_root / "metadata.json",
        {
            "input": input_path,
            "annotation": annotation,
            "mask_bbox": mask_bbox,
            "crop_box": crop_box,
        },
    )
    return PreparedInput(
        annotation=annotation,
        original=original,
        preprocessed=preprocessed,
        mirrored=mirrored,
        mirrored_path=mirrored_path,
        mask=mask,
        mask_path=mask_path,
        crop_box=crop_box,
    )


def _variations_for_input(
    *,
    annotation: InputAnnotation,
    reference_crop_path: Path,
    reference_spec: str,
    sweep_input0: bool,
    force_variation: str | None,
) -> list[PromptVariation]:
    if force_variation == "strict_reference_shape":
        return [_strict_reference_prompt(annotation, reference_crop_path, reference_spec)]
    if force_variation == "preserve_silhouette_surface_turn":
        return [_preserve_silhouette_prompt(annotation)]
    if force_variation == "two_stage_blueprint_reference":
        return [_two_stage_spec_prompt(annotation, reference_crop_path, reference_spec)]
    if force_variation == "preserve_latch_family":
        return [_preserve_family_prompt(annotation)]
    if annotation.input_name == "input_0.png" and sweep_input0:
        return [
            _strict_reference_prompt(annotation, reference_crop_path, reference_spec),
            _preserve_silhouette_prompt(annotation),
            _two_stage_spec_prompt(annotation, reference_crop_path, reference_spec),
        ]
    if "curved_spring_latch" in annotation.latch_type:
        return [_strict_reference_prompt(annotation, reference_crop_path, reference_spec)]
    return [_preserve_family_prompt(annotation)]


def _strict_reference_prompt(
    annotation: InputAnnotation,
    reference_crop_path: Path,
    reference_spec: str,
) -> PromptVariation:
    prompt = _prompt_header(annotation) + f"""

Target shape reference:
{reference_spec}

Critical orientation:
- keep the latch root attached to the exact same slot on the faceplate;
- keep the protrusion direction unchanged in the image;
- rotate the latch's visible side only: the broad, flatter outer face must face the camera;
- the narrow rounded vertical bevel belongs on the free outer tip;
- the shallow crescent cutouts stay near the faceplate/root side;
- hide the mirrored curved/back ramp side.

Negative constraints:
- do not create a square deadbolt, cube, brick, or thick rectangular block;
- do not make the latch longer, taller, or thicker than the original latch region;
- do not remove the small scalloped top/bottom cutouts;
- do not add horizontal grooves, seams, extra steps, or mechanical cuts;
- do not copy the surrounding reference lock, only the tongue shape.

Return the edited full-frame image."""
    return PromptVariation(
        name="strict_reference_shape",
        prompt=prompt,
        reference_paths=[reference_crop_path],
        reference_captions=[
            "Close-up reference of the desired latch tongue shape only. Do not copy composition or surrounding lock details."
        ],
    )


def _preserve_silhouette_prompt(annotation: InputAnnotation) -> PromptVariation:
    prompt = _prompt_header(annotation) + """

Preserve the current latch silhouette and footprint as much as possible. Do not replace it with a different latch type.

The edit is mostly a surface/orientation correction:
- keep the same height, width, root position, and protrusion length;
- keep the curved/scalloped top and bottom outline;
- change the visible side from the mirrored curved/back face into the correct flatter outer face;
- add only subtle bevels, brushed metal/plastic texture, and contact shadow that match the product photo.

Negative constraints:
- no deadbolt;
- no square block;
- no cuboid brick;
- no extra grooves or two-piece split;
- no copied patch look.

Return the edited full-frame image."""
    return PromptVariation(
        name="preserve_silhouette_surface_turn",
        prompt=prompt,
        reference_paths=[],
        reference_captions=[],
    )


def _two_stage_spec_prompt(
    annotation: InputAnnotation,
    reference_crop_path: Path,
    reference_spec: str,
) -> PromptVariation:
    prompt = _prompt_header(annotation) + f"""

First, internally use this exact latch target description as a blueprint:
{reference_spec}

Then edit the masked latch to match that blueprint while staying attached to the same slot.

Most important:
1. The object remains a thin spring-latch tongue.
2. The face visible to the camera is broad and softly flat, not a protruding cuboid.
3. The free end has a narrow rounded side bevel.
4. The top and bottom near the faceplate have shallow crescent notches.
5. The latch remains the same scale and material as the input.

Do not invent a new mechanism. Do not render a generic rectangular bolt.
Return only the edited full-frame image."""
    return PromptVariation(
        name="two_stage_blueprint_reference",
        prompt=prompt,
        reference_paths=[reference_crop_path],
        reference_captions=[
            "Shape-only close-up reference for the target latch tongue. Ignore the crop background."
        ],
    )


def _preserve_family_prompt(annotation: InputAnnotation) -> PromptVariation:
    prompt = _prompt_header(annotation) + f"""

This input uses latch family `{annotation.latch_type}`.
Do not copy the curved latch from any other product. Preserve this product's own latch family, material, scale, and slot.

Task:
- keep the latch attached to the exact same faceplate slot;
- keep the protrusion direction unchanged after mirroring;
- regenerate only the latch's visible side so it looks physically correct from the opposite side;
- preserve the same material: {annotation.material_hint};
- keep the latch size close to the current masked region;
- match the local light, shadows, and product-photo texture.

Negative constraints:
- no unrelated latch type;
- no oversized cuboid;
- no new holes, seams, labels, or extra parts;
- no redesign of the lock/handle.

Return the edited full-frame image."""
    return PromptVariation(
        name="preserve_latch_family",
        prompt=prompt,
        reference_paths=[],
        reference_captions=[],
    )


def _prompt_header(annotation: InputAnnotation) -> str:
    return f"""You are editing a full-frame mirrored product photo of a door lock/handle.

Only the masked latch tongue region should change. The rest of the image should stay pixel-aligned and visually unchanged.

The image has already been mirrored to show the opposite side. The latch tongue is in the correct location, but the visible side/orientation of the latch is wrong because a simple mirror shows the wrong side.

Input identity:
- file: {annotation.input_name}
- latch family: {annotation.latch_type}
- material hint: {annotation.material_hint}
- notes: {annotation.notes}"""


def _run_variation(
    *,
    client: OpenRouterClient,
    model: str,
    prepared: PreparedInput,
    variation: PromptVariation,
    variation_index: int,
    input_root: Path,
    aspect_ratio: str,
    image_size: str,
) -> dict[str, Any]:
    variation_root = input_root / f"04_prompt_lab_{variation_index:02d}_{variation.name}"
    variation_root.mkdir(parents=True, exist_ok=False)
    prompt_path = variation_root / "prompt.txt"
    prompt_path.write_text(variation.prompt, encoding="utf-8")
    raw_path = variation_root / "raw_response.json"
    try:
        result = client.generate_image(
            model=model,
            prompt=variation.prompt,
            image_path=prepared.mirrored_path,
            mask_path=prepared.mask_path,
            reference_image_paths=variation.reference_paths,
            reference_image_captions=variation.reference_captions,
            aspect_ratio=aspect_ratio,
            image_size=image_size,
            seed=variation_index,
        )
    except Exception as exc:
        record = {
            "variation": variation.name,
            "prompt": prompt_path,
            "raw_response": None,
            "error": f"{type(exc).__name__}: {exc}",
        }
        _write_json(variation_root / "metadata.json", record)
        return record
    _write_json(raw_path, result.raw)
    if not result.images:
        record = {
            "variation": variation.name,
            "prompt": prompt_path,
            "raw_response": raw_path,
            "error": "OpenRouter returned no image output.",
        }
        _write_json(variation_root / "metadata.json", record)
        return record

    candidate = _fit_to_baseline(result.images[0], prepared.mirrored.size)
    candidate_path = save_image(candidate, variation_root / "candidate_00.png")
    diff = _difference_image(prepared.mirrored, candidate)
    diff_path = save_image(diff, variation_root / "diff_from_mirror.png")
    latch_crop_path = save_image(candidate.crop(prepared.crop_box), variation_root / "latch_crop.png")
    baseline_crop_path = save_image(
        prepared.mirrored.crop(prepared.crop_box),
        variation_root / "baseline_latch_crop.png",
    )
    debug_path = save_image(
        make_debug_sheet(
            [
                ("baseline crop", load_image(baseline_crop_path)),
                ("candidate crop", load_image(latch_crop_path)),
                ("full candidate", candidate),
                ("diff", diff),
            ],
            columns=2,
        ),
        variation_root / "debug_sheet.png",
    )
    record = {
        "variation": variation.name,
        "prompt": prompt_path,
        "raw_response": raw_path,
        "candidate": candidate_path,
        "baseline_latch_crop": baseline_crop_path,
        "latch_crop": latch_crop_path,
        "diff": diff_path,
        "debug_sheet": debug_path,
        "reference_count": len(variation.reference_paths),
        "image_source_count": len(result.image_sources),
        "metrics": _diff_metrics(prepared.mirrored, candidate),
    }
    _write_json(variation_root / "metadata.json", record)
    return record


def _make_run_root(output_root: Path, run_id: str | None) -> Path:
    if run_id:
        return output_root / run_id
    numeric_ids = [
        int(path.name)
        for path in output_root.iterdir()
        if path.is_dir() and path.name.isdigit()
    ] if output_root.exists() else []
    return output_root / str(max(numeric_ids, default=0) + 1)


def _parse_bbox(value: str) -> tuple[float, float, float, float]:
    parts = [float(part.strip()) for part in value.split(",")]
    if len(parts) != 4:
        raise ValueError("BBox must contain x1,y1,x2,y2.")
    x1, y1, x2, y2 = parts
    if any(part < 0.0 or part > 1.0 for part in parts):
        raise ValueError("BBox values must be normalized to [0, 1].")
    if x2 <= x1 or y2 <= y1:
        raise ValueError("BBox must have x2 > x1 and y2 > y1.")
    return x1, y1, x2, y2


def _expand_bbox(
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


def _normalized_to_pixels(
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


def _mask_from_bbox(
    size: tuple[int, int],
    bbox: tuple[float, float, float, float],
    blur: int,
) -> Image.Image:
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rectangle(_normalized_to_pixels(bbox, size), fill=255)
    if blur > 0:
        mask = mask.filter(ImageFilter.GaussianBlur(blur))
    return mask


def _fit_to_baseline(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    working = image.convert("RGBA")
    if working.size == size:
        return working
    return ImageOps.fit(working, size, method=Image.Resampling.LANCZOS)


def _difference_image(a: Image.Image, b: Image.Image) -> Image.Image:
    diff = ImageChops.difference(a.convert("RGBA"), b.convert("RGBA"))
    alpha = diff.getchannel("A")
    rgb = diff.convert("RGB")
    enhanced = ImageOps.autocontrast(rgb)
    return Image.merge("RGBA", (*enhanced.split(), alpha))


def _diff_metrics(a: Image.Image, b: Image.Image) -> dict[str, float]:
    diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
    histogram = diff.histogram()
    total = a.width * a.height
    channel_sums = []
    changed = 0
    for channel in range(3):
        offset = channel * 256
        channel_sums.append(
            sum(value * histogram[offset + value] for value in range(256)) / total
        )
    for value in range(1, 256):
        changed += histogram[value] + histogram[256 + value] + histogram[512 + value]
    return {
        "mean_abs_diff_r": channel_sums[0],
        "mean_abs_diff_g": channel_sums[1],
        "mean_abs_diff_b": channel_sums[2],
        "changed_channel_ratio": changed / float(total * 3),
    }


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(to_jsonable(payload), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
