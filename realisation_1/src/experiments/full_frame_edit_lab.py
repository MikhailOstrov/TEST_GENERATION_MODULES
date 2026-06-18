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
from src.image_ops.debug import make_debug_sheet
from src.image_ops.io import load_image, save_image
from src.image_ops.preprocess import ImagePreprocessor
from src.image_ops.transforms import mirror_horizontal
from src.providers.openrouter_client import OpenRouterClient

SRC_ROOT = Path(__file__).resolve().parents[1]
REALISATION_ROOT = SRC_ROOT.parent
PROJECT_ROOT = REALISATION_ROOT.parent


@dataclass(frozen=True)
class FullFrameVariation:
    name: str
    prompt: str
    mask_path: Path | None
    reference_paths: list[Path]
    reference_captions: list[str]


def main() -> None:
    args = _parse_args()
    config = load_config(config_path=args.config, env_path=args.env)
    if args.max_side is not None:
        max_side = args.max_side
    else:
        max_side = config.max_image_side

    output_root = args.output_root if args.output_root.is_absolute() else Path.cwd() / args.output_root
    run_root = _make_run_root(output_root, args.run_id)
    run_root.mkdir(parents=True, exist_ok=False)

    input_path = args.input.resolve()
    reference_path = args.reference_image.resolve() if args.reference_image is not None else None
    client = OpenRouterClient(config.openrouter)

    original = load_image(input_path)
    preprocessed = ImagePreprocessor(max_side=max_side).run(original)
    mirrored, transform = mirror_horizontal(preprocessed.image)

    input_dir = run_root / "00_input"
    preprocess_dir = run_root / "01_preprocess"
    mirror_dir = run_root / "02_transform_mirror"
    edit_dir = run_root / "03_full_frame_edit"
    input_saved = save_image(original, input_dir / "input.png")
    preprocessed_saved = save_image(preprocessed.image, preprocess_dir / "image.png")
    mirrored_saved = save_image(mirrored, mirror_dir / "image.png")
    mask_saved = _make_focus_mask(mirrored.size, args.mask_bbox, mirror_dir)

    _write_json(
        input_dir / "metadata.json",
        {"source": input_path, "size": original.size},
    )
    _write_json(preprocess_dir / "metadata.json", preprocessed.metadata)
    _write_json(mirror_dir / "metadata.json", transform)

    variations = _build_variations(
        reference_path=reference_path,
        mask_path=mask_saved,
        masked_only=args.masked_only,
    )
    records: list[dict[str, Any]] = []
    debug_items: list[tuple[str, Image.Image]] = [
        ("input", original),
        ("preprocessed", preprocessed.image),
        ("mirrored baseline", mirrored),
    ]

    for variation_index, variation in enumerate(variations):
        variation_dir = edit_dir / f"{variation_index:02d}_{variation.name}"
        variation_dir.mkdir(parents=True, exist_ok=False)
        prompt_path = variation_dir / "prompt.txt"
        prompt_path.write_text(variation.prompt, encoding="utf-8")

        result = client.generate_image(
            model=config.openrouter.image_model,
            prompt=variation.prompt,
            image_path=mirrored_saved,
            mask_path=variation.mask_path,
            reference_image_paths=variation.reference_paths,
            reference_image_captions=variation.reference_captions,
            aspect_ratio=args.aspect_ratio,
            image_size=args.image_size,
            seed=variation_index,
        )
        raw_path = variation_dir / "raw_response.json"
        _write_json(raw_path, result.raw)

        if not result.images:
            record = {
                "variation": variation.name,
                "prompt": prompt_path,
                "raw_response": raw_path,
                "image_count": 0,
                "text": result.text,
                "error": "OpenRouter returned no image output.",
            }
            records.append(record)
            _write_json(variation_dir / "metadata.json", record)
            continue

        candidate = _fit_to_baseline(result.images[0], mirrored.size)
        candidate_path = save_image(candidate, variation_dir / "candidate_00.png")
        diff = _difference_image(mirrored, candidate)
        diff_path = save_image(diff, variation_dir / "diff_from_mirror.png")
        debug_path = save_image(
            make_debug_sheet(
                [
                    ("mirrored baseline", mirrored),
                    (f"{variation.name} candidate", candidate),
                    (f"{variation.name} diff", diff),
                ],
                columns=3,
            ),
            variation_dir / "debug_sheet.png",
        )
        metrics = _diff_metrics(mirrored, candidate)
        record = {
            "variation": variation.name,
            "prompt": prompt_path,
            "raw_response": raw_path,
            "candidate": candidate_path,
            "diff_from_mirror": diff_path,
            "debug_sheet": debug_path,
            "text": result.text,
            "model": config.openrouter.image_model,
            "reference_count": len(variation.reference_paths),
            "mask_path": variation.mask_path,
            "image_source_count": len(result.image_sources),
            "metrics": metrics,
        }
        records.append(record)
        _write_json(variation_dir / "metadata.json", record)
        debug_items.append((variation.name, candidate))
        debug_items.append((f"{variation.name} diff", diff))

    summary = {
        "created_at": datetime.now().astimezone().isoformat(),
        "purpose": "Full-frame mirrored image edit: ask image model to correct the latch tongue in context.",
        "input": input_path,
        "reference_image": reference_path,
        "model": config.openrouter.image_model,
        "max_side": max_side,
        "aspect_ratio": args.aspect_ratio,
        "image_size": args.image_size,
        "run_root": run_root,
        "artifacts": {
            "input": input_saved,
            "preprocessed": preprocessed_saved,
            "mirrored": mirrored_saved,
            "focus_mask": mask_saved,
        },
        "variations": records,
    }
    _write_json(run_root / "summary.json", summary)
    save_image(make_debug_sheet(debug_items, columns=3), run_root / "debug_sheet.png")
    print(f"Run directory: {run_root}")
    print(f"Summary: {run_root / 'summary.json'}")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Full-frame reverse-side image-edit experiment.")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--reference-image", default=None, type=Path)
    parser.add_argument("--config", default=REALISATION_ROOT / "configs" / "default.yaml", type=Path)
    parser.add_argument("--env", default=PROJECT_ROOT / ".env", type=Path)
    parser.add_argument("--output-root", default=REALISATION_ROOT / "runs", type=Path)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--max-side", default=None, type=int)
    parser.add_argument(
        "--mask-bbox",
        default=None,
        help="Optional normalized full-frame focus mask bbox: x1,y1,x2,y2.",
    )
    parser.add_argument(
        "--masked-only",
        action="store_true",
        help="Run only the full-frame masked variation.",
    )
    parser.add_argument("--aspect-ratio", default="1:1")
    parser.add_argument("--image-size", default="2K")
    return parser.parse_args()


def _build_variations(
    *,
    reference_path: Path | None,
    mask_path: Path | None,
    masked_only: bool,
) -> list[FullFrameVariation]:
    base_prompt = """You are editing a full-frame product photo of a door lock/handle mechanism.

The input image is already horizontally mirrored to show the opposite side of the product. Most of the mirrored product is correct and must stay visually unchanged.

The only semantic problem is the latch tongue protruding from the faceplate/lock edge: after mirroring, the latch tongue has the wrong visible side and wrong physical orientation.

Task:
- regenerate the latch tongue so it looks like a physically plausible reverse-side latch;
- the visible protruding face should look like the correct flat/outer side, not the mirrored curved/back side;
- keep the latch attached to the same slot on the faceplate, with believable bevels, contact shadow, and matching material/lighting;
- preserve the product crop, perspective, handles, rosettes, screws, holes, faceplate, markings, background, transparency, and all other details.

Do not copy, rotate, or paste the current wrong latch pixels. Do not redesign the lock. Return one edited full-frame product image."""

    variations: list[FullFrameVariation] = []
    if not masked_only:
        variations.append(
            FullFrameVariation(
                name="no_reference",
                prompt=base_prompt,
                mask_path=None,
                reference_paths=[],
                reference_captions=[],
            )
        )
    if reference_path is not None and not masked_only:
        variations.append(
            FullFrameVariation(
                name="with_output0_reference",
                prompt=base_prompt
                + """

Use the additional reference image only to understand the target latch tongue geometry and orientation. Do not copy its full composition, camera crop, background, or surrounding lock body. The edited output must keep the input image composition and only correct the latch tongue.""",
                mask_path=None,
                reference_paths=[reference_path],
                reference_captions=[
                    "Reference for the correct latch tongue shape/orientation only. Preserve the input composition, not this reference composition."
                ],
            )
        )
    if mask_path is not None:
        reference_paths = [reference_path] if reference_path is not None else []
        reference_captions = (
            [
                "Reference for the correct latch tongue shape/orientation only. Preserve the input composition, not this reference composition."
            ]
            if reference_path is not None
            else []
        )
        variations.append(
            FullFrameVariation(
                name="masked_full_frame_with_reference" if reference_path else "masked_full_frame",
                prompt=base_prompt
                + """

The next image is a strict edit mask. White pixels mark the only area that may change. Keep all black/unmasked pixels pixel-aligned and visually unchanged. Use the full-frame context to synthesize only the masked latch tongue.""",
                mask_path=mask_path,
                reference_paths=reference_paths,
                reference_captions=reference_captions,
            )
        )
    return variations


def _make_focus_mask(
    size: tuple[int, int],
    bbox_arg: str | None,
    output_dir: Path,
) -> Path | None:
    if bbox_arg is None:
        return None
    x1, y1, x2, y2 = _parse_bbox(bbox_arg)
    width, height = size
    box = (
        int(round(x1 * width)),
        int(round(y1 * height)),
        int(round(x2 * width)),
        int(round(y2 * height)),
    )
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rectangle(box, fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(2))
    return save_image(mask, output_dir / "focus_mask.png")


def _parse_bbox(value: str) -> tuple[float, float, float, float]:
    parts = [float(part.strip()) for part in value.split(",")]
    if len(parts) != 4:
        raise ValueError("--mask-bbox must contain x1,y1,x2,y2.")
    x1, y1, x2, y2 = parts
    if any(part < 0.0 or part > 1.0 for part in parts):
        raise ValueError("--mask-bbox values must be normalized to [0, 1].")
    if x2 <= x1 or y2 <= y1:
        raise ValueError("--mask-bbox must have x2 > x1 and y2 > y1.")
    return x1, y1, x2, y2


def _make_run_root(output_root: Path, run_id: str | None) -> Path:
    if run_id:
        return output_root / run_id
    numeric_ids = [
        int(path.name)
        for path in output_root.iterdir()
        if path.is_dir() and path.name.isdigit()
    ] if output_root.exists() else []
    return output_root / str(max(numeric_ids, default=0) + 1)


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
        changed += (
            histogram[value]
            + histogram[256 + value]
            + histogram[512 + value]
        )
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
