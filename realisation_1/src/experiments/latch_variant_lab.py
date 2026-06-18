from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps, ImageStat

from src.core.schemas import to_jsonable
from src.image_ops.debug import make_debug_sheet
from src.image_ops.io import load_image
from src.image_ops.preprocess import ImagePreprocessor
from src.image_ops.transforms import mirror_horizontal

SRC_ROOT = Path(__file__).resolve().parents[1]
REALISATION_ROOT = SRC_ROOT.parent
PROJECT_ROOT = REALISATION_ROOT.parent
PHOTO_DIR = PROJECT_ROOT / "test_work" / "photos"


PixelBox = tuple[int, int, int, int]


@dataclass(frozen=True)
class InputAnnotation:
    input_name: str
    latch_bbox: tuple[float, float, float, float]
    latch_type: str
    material_hint: str
    notes: str


@dataclass(frozen=True)
class VariantOutput:
    name: str
    crop: Image.Image
    full: Image.Image
    mask: Image.Image
    metadata: dict[str, object]


DEFAULT_ANNOTATIONS = [
    InputAnnotation(
        input_name="input_0.png",
        latch_bbox=(0.816, 0.502, 0.908, 0.642),
        latch_type="curved_spring_latch",
        material_hint="satin_silver",
        notes="Known target family; bbox from focused VLM run.",
    ),
    InputAnnotation(
        input_name="input_1.png",
        latch_bbox=(0.902, 0.465, 0.996, 0.705),
        latch_type="rectangular_bolt",
        material_hint="rough_silver",
        notes="Rectangular/deadbolt-like tongue, not the same curved latch as output_0.",
    ),
    InputAnnotation(
        input_name="input_2.png",
        latch_bbox=(0.835, 0.590, 0.945, 0.765),
        latch_type="small_rectangular_latch",
        material_hint="pale_latch_on_brass",
        notes="Small latch on gold/brass mechanism.",
    ),
    InputAnnotation(
        input_name="input_3.png",
        latch_bbox=(0.785, 0.465, 0.890, 0.655),
        latch_type="curved_spring_latch_dark_plate",
        material_hint="white_latch_dark_plate",
        notes="Curved white latch on black mechanism.",
    ),
]


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare local latch repair variants.")
    parser.add_argument("--input-dir", type=Path, default=PHOTO_DIR)
    parser.add_argument("--output-root", type=Path, default=REALISATION_ROOT / "runs")
    parser.add_argument("--reference-image", type=Path, default=PHOTO_DIR / "output_0.png")
    parser.add_argument("--reference-bbox", default="0.74,0.47,0.86,0.66")
    parser.add_argument("--max-side", type=int, default=1536)
    args = parser.parse_args()

    output_root = args.output_root
    if not output_root.is_absolute():
        output_root = Path.cwd() / output_root
    run_root = output_root / f"variant_lab_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    run_root.mkdir(parents=True, exist_ok=False)

    reference_image = load_image(args.reference_image).convert("RGBA")
    reference_bbox = _parse_bbox(args.reference_bbox)
    reference_crop = _crop_normalized(reference_image, reference_bbox, padding=24)
    reference_edges = _edge_guide(reference_crop)
    reference_crop.save(run_root / "reference_shape_crop.png")
    reference_edges.save(run_root / "reference_shape_edges.png")

    records = []
    for annotation in DEFAULT_ANNOTATIONS:
        records.append(
            _run_input(
                annotation=annotation,
                input_path=args.input_dir / annotation.input_name,
                run_root=run_root,
                reference_crop=reference_crop,
                max_side=args.max_side,
            )
        )

    summary = {
        "created_at": datetime.now().astimezone().isoformat(),
        "purpose": "Compare local latch geometry/rendering variants without API image generation.",
        "reference": {
            "image": str(args.reference_image),
            "bbox": reference_bbox,
        "crop": str(run_root / "reference_shape_crop.png"),
            "edges": str(run_root / "reference_shape_edges.png"),
        },
        "inputs": records,
        "decision_notes": _decision_notes(),
    }
    (run_root / "summary.json").write_text(
        json.dumps(to_jsonable(summary), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (run_root / "analysis.md").write_text(_analysis_markdown(summary), encoding="utf-8")
    print(run_root)


def _run_input(
    *,
    annotation: InputAnnotation,
    input_path: Path,
    run_root: Path,
    reference_crop: Image.Image,
    max_side: int,
) -> dict[str, object]:
    input_dir = run_root / annotation.input_name.removesuffix(".png")
    input_dir.mkdir(parents=True, exist_ok=True)

    original = load_image(input_path).convert("RGBA")
    preprocessed = ImagePreprocessor(max_side=max_side).run(original).image.convert("RGBA")
    mirrored, mirror_spec = mirror_horizontal(preprocessed)
    latch_box = _normalized_to_pixels(annotation.latch_bbox, mirrored.size)
    repair_box = _expand_box(latch_box, mirrored.size, padding=max(8, _box_width(latch_box) // 5))
    mask = _mask_from_box(mirrored.size, repair_box, feather=2)
    crop_box = _square_crop_box(repair_box, mirrored.size, padding=max(24, _box_width(repair_box)))

    original.save(input_dir / "00_original.png")
    preprocessed.save(input_dir / "01_preprocessed.png")
    mirrored.save(input_dir / "02_mirrored_baseline.png")
    mask.save(input_dir / "03_repair_mask.png")
    crop_image = mirrored.crop(crop_box)
    crop_mask = mask.crop(crop_box)
    crop_image.save(input_dir / "04_crop_baseline.png")
    create_overlay(crop_image, crop_mask).save(input_dir / "05_crop_mask_overlay.png")

    texture_source = _texture_source(mirrored, repair_box)
    variants = [
        _variant_baseline(mirrored, mask, crop_box),
        _variant_reference_warp(mirrored, mask, crop_box, repair_box, reference_crop, texture_source),
        _variant_vector_planes(mirrored, mask, crop_box, repair_box, annotation, texture_source),
        _variant_cad_proxy(mirrored, mask, crop_box, repair_box, annotation, texture_source),
        _variant_cad_proxy_with_notches(mirrored, mask, crop_box, repair_box, annotation, texture_source),
    ]

    variant_records = []
    sheet_items = [
        ("mirrored crop", crop_image),
        ("mask overlay", create_overlay(crop_image, crop_mask)),
    ]
    for variant in variants:
        variant_dir = input_dir / variant.name
        variant_dir.mkdir(parents=True, exist_ok=True)
        crop_path = variant_dir / "crop.png"
        full_path = variant_dir / "full.png"
        mask_path = variant_dir / "mask.png"
        debug_path = variant_dir / "debug.png"
        variant.crop.save(crop_path)
        variant.full.save(full_path)
        variant.mask.save(mask_path)
        create_overlay(variant.crop, variant.mask.crop(crop_box)).save(debug_path)
        metrics = _metrics(mirrored, variant.full, variant.mask)
        metadata = {
            **variant.metadata,
            "metrics": metrics,
            "paths": {
                "crop": str(crop_path),
                "full": str(full_path),
                "mask": str(mask_path),
                "debug": str(debug_path),
            },
        }
        (variant_dir / "metadata.json").write_text(
            json.dumps(metadata, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        variant_records.append(
            {
                "name": variant.name,
                "metrics": metrics,
                "paths": metadata["paths"],
                "notes": variant.metadata.get("notes", ""),
            }
        )
        sheet_items.append((variant.name, variant.crop))

    debug_sheet = make_debug_sheet(sheet_items, thumb_size=(280, 280), columns=3)
    debug_sheet.save(input_dir / "debug_sheet.png")
    metadata = {
        "annotation": asdict(annotation),
        "input_path": str(input_path),
        "mirror": mirror_spec,
        "latch_box": latch_box,
        "repair_box": repair_box,
        "crop_box": crop_box,
        "variants": variant_records,
    }
    (input_dir / "metadata.json").write_text(
        json.dumps(to_jsonable(metadata), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return {
        "input": annotation.input_name,
        "dir": str(input_dir),
        "debug_sheet": str(input_dir / "debug_sheet.png"),
        "annotation": asdict(annotation),
        "latch_box": latch_box,
        "repair_box": repair_box,
        "variants": variant_records,
    }


def _variant_baseline(base: Image.Image, mask: Image.Image, crop_box: PixelBox) -> VariantOutput:
    return VariantOutput(
        name="00_plain_mirror_baseline",
        crop=base.crop(crop_box),
        full=base.copy(),
        mask=mask,
        metadata={"notes": "Control image: plain mirror, no repair."},
    )


def _variant_reference_warp(
    base: Image.Image,
    mask: Image.Image,
    crop_box: PixelBox,
    repair_box: PixelBox,
    reference_crop: Image.Image,
    texture_source: Image.Image,
) -> VariantOutput:
    patch = _fit_reference_to_box(reference_crop, repair_box)
    patch = _match_patch_stats(patch, texture_source, _solid_alpha(patch.size))
    full = _paste_patch(base, patch, repair_box, mask)
    return VariantOutput(
        name="01_reference_warp",
        crop=full.crop(crop_box),
        full=full,
        mask=mask,
        metadata={
            "notes": "Warp known-correct output_0 latch crop into target box, then color-match.",
            "repair_box": repair_box,
        },
    )


def _variant_vector_planes(
    base: Image.Image,
    mask: Image.Image,
    crop_box: PixelBox,
    repair_box: PixelBox,
    annotation: InputAnnotation,
    texture_source: Image.Image,
) -> VariantOutput:
    patch, patch_mask = _render_vector_latch(repair_box, annotation, texture_source, notched=False)
    full = _paste_patch(base, patch, repair_box, _mask_patch_to_full(mask.size, patch_mask, repair_box))
    return VariantOutput(
        name="02_vector_planes",
        crop=full.crop(crop_box),
        full=full,
        mask=_mask_patch_to_full(mask.size, patch_mask, repair_box),
        metadata={
            "notes": "2D vector planes with sampled brushed texture; simple but controllable.",
            "repair_box": repair_box,
        },
    )


def _variant_cad_proxy(
    base: Image.Image,
    mask: Image.Image,
    crop_box: PixelBox,
    repair_box: PixelBox,
    annotation: InputAnnotation,
    texture_source: Image.Image,
) -> VariantOutput:
    patch, patch_mask = _render_cad_latch(repair_box, annotation, texture_source, notched=False)
    full = _paste_patch(base, patch, repair_box, _mask_patch_to_full(mask.size, patch_mask, repair_box))
    return VariantOutput(
        name="03_cad_proxy",
        crop=full.crop(crop_box),
        full=full,
        mask=_mask_patch_to_full(mask.size, patch_mask, repair_box),
        metadata={
            "notes": "Pseudo-3D/CAD proxy: front plane, side plane, bevel, shadow.",
            "repair_box": repair_box,
        },
    )


def _variant_cad_proxy_with_notches(
    base: Image.Image,
    mask: Image.Image,
    crop_box: PixelBox,
    repair_box: PixelBox,
    annotation: InputAnnotation,
    texture_source: Image.Image,
) -> VariantOutput:
    patch, patch_mask = _render_cad_latch(repair_box, annotation, texture_source, notched=True)
    full = _paste_patch(base, patch, repair_box, _mask_patch_to_full(mask.size, patch_mask, repair_box))
    return VariantOutput(
        name="04_cad_proxy_notched",
        crop=full.crop(crop_box),
        full=full,
        mask=_mask_patch_to_full(mask.size, patch_mask, repair_box),
        metadata={
            "notes": "Pseudo-3D/CAD proxy with curved/notched strike-face cues for spring latches.",
            "repair_box": repair_box,
        },
    )


def _render_vector_latch(
    repair_box: PixelBox,
    annotation: InputAnnotation,
    texture_source: Image.Image,
    *,
    notched: bool,
) -> tuple[Image.Image, Image.Image]:
    w, h = _box_width(repair_box), _box_height(repair_box)
    patch = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    face = _front_polygon(w, h, annotation, notched=notched)
    side = _side_polygon(w, h, annotation)
    draw.polygon(side, fill=210)
    draw.polygon(face, fill=255)
    texture = _brushed_texture((w, h), texture_source)
    shade = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shade_draw = ImageDraw.Draw(shade)
    shade_draw.polygon(side, fill=(40, 40, 40, 80))
    shade_draw.polygon(face, fill=(245, 245, 245, 245))
    patch = Image.composite(texture, patch, mask)
    patch = Image.alpha_composite(patch, shade)
    patch.putalpha(mask.filter(ImageFilter.GaussianBlur(0.6)))
    return patch, mask


def _render_cad_latch(
    repair_box: PixelBox,
    annotation: InputAnnotation,
    texture_source: Image.Image,
    *,
    notched: bool,
) -> tuple[Image.Image, Image.Image]:
    w, h = _box_width(repair_box), _box_height(repair_box)
    patch = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    mask = Image.new("L", (w, h), 0)
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle(
        (max(0, int(w * 0.02)), int(h * 0.12), int(w * 0.96), int(h * 0.90)),
        radius=max(2, int(min(w, h) * 0.08)),
        fill=(0, 0, 0, 70),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(max(1, int(min(w, h) * 0.035))))
    patch = Image.alpha_composite(patch, shadow)

    face = _front_polygon(w, h, annotation, notched=notched)
    side = _side_polygon(w, h, annotation)
    bevel = _bevel_polygon(w, h, annotation)
    draw_mask = ImageDraw.Draw(mask)
    draw_mask.polygon(side, fill=210)
    draw_mask.polygon(face, fill=255)
    draw_mask.polygon(bevel, fill=255)

    texture = _brushed_texture((w, h), texture_source)
    plane = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    pd = ImageDraw.Draw(plane)
    pd.polygon(side, fill=_rgba_for(annotation.material_hint, -25, 235))
    pd.polygon(face, fill=_rgba_for(annotation.material_hint, 12, 245))
    pd.polygon(bevel, fill=_rgba_for(annotation.material_hint, -5, 245))
    patch = Image.alpha_composite(patch, Image.composite(texture, Image.new("RGBA", (w, h), (0, 0, 0, 0)), mask))
    patch = Image.alpha_composite(patch, plane)
    edge = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ed = ImageDraw.Draw(edge)
    ed.line(face + [face[0]], fill=(45, 45, 45, 80), width=max(1, w // 45))
    ed.line(side + [side[0]], fill=(255, 255, 255, 80), width=max(1, w // 55))
    patch = Image.alpha_composite(patch, edge)
    patch.putalpha(mask.filter(ImageFilter.GaussianBlur(0.7)))
    return patch, mask


def _front_polygon(
    w: int,
    h: int,
    annotation: InputAnnotation,
    *,
    notched: bool,
) -> list[tuple[int, int]]:
    if "rectangular" in annotation.latch_type:
        return [
            (int(w * 0.18), int(h * 0.18)),
            (int(w * 0.77), int(h * 0.14)),
            (int(w * 0.83), int(h * 0.82)),
            (int(w * 0.20), int(h * 0.88)),
        ]
    if notched:
        return [
            (int(w * 0.20), int(h * 0.18)),
            (int(w * 0.48), int(h * 0.18)),
            (int(w * 0.60), int(h * 0.10)),
            (int(w * 0.72), int(h * 0.18)),
            (int(w * 0.84), int(h * 0.20)),
            (int(w * 0.82), int(h * 0.82)),
            (int(w * 0.68), int(h * 0.84)),
            (int(w * 0.56), int(h * 0.90)),
            (int(w * 0.43), int(h * 0.84)),
            (int(w * 0.20), int(h * 0.84)),
        ]
    return [
        (int(w * 0.22), int(h * 0.16)),
        (int(w * 0.78), int(h * 0.18)),
        (int(w * 0.80), int(h * 0.84)),
        (int(w * 0.22), int(h * 0.86)),
    ]


def _side_polygon(w: int, h: int, annotation: InputAnnotation) -> list[tuple[int, int]]:
    if "rectangular" in annotation.latch_type:
        return [
            (int(w * 0.76), int(h * 0.14)),
            (int(w * 0.98), int(h * 0.24)),
            (int(w * 0.98), int(h * 0.76)),
            (int(w * 0.82), int(h * 0.82)),
        ]
    return [
        (int(w * 0.78), int(h * 0.18)),
        (int(w * 0.97), int(h * 0.28)),
        (int(w * 0.95), int(h * 0.72)),
        (int(w * 0.80), int(h * 0.84)),
    ]


def _bevel_polygon(w: int, h: int, annotation: InputAnnotation) -> list[tuple[int, int]]:
    if "rectangular" in annotation.latch_type:
        return [
            (int(w * 0.17), int(h * 0.18)),
            (int(w * 0.28), int(h * 0.25)),
            (int(w * 0.30), int(h * 0.80)),
            (int(w * 0.18), int(h * 0.88)),
        ]
    return [
        (int(w * 0.18), int(h * 0.22)),
        (int(w * 0.30), int(h * 0.28)),
        (int(w * 0.30), int(h * 0.76)),
        (int(w * 0.18), int(h * 0.84)),
    ]


def _fit_reference_to_box(reference: Image.Image, repair_box: PixelBox) -> Image.Image:
    w, h = _box_width(repair_box), _box_height(repair_box)
    ref = reference.convert("RGBA")
    ref.thumbnail((w, h), Image.Resampling.LANCZOS)
    patch = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    patch.paste(ref, ((w - ref.width) // 2, (h - ref.height) // 2), ref)
    alpha = ImageOps.grayscale(patch.convert("RGB")).point(lambda value: 255 if value < 245 else 0)
    patch.putalpha(alpha.filter(ImageFilter.GaussianBlur(0.7)))
    return patch


def _paste_patch(base: Image.Image, patch: Image.Image, repair_box: PixelBox, mask: Image.Image) -> Image.Image:
    result = base.copy()
    patch = patch.convert("RGBA").resize((_box_width(repair_box), _box_height(repair_box)), Image.Resampling.LANCZOS)
    alpha = mask.crop(repair_box).convert("L")
    base_patch = result.crop(repair_box)
    merged = Image.composite(patch, base_patch, alpha)
    result.paste(merged, repair_box[:2])
    return result


def _texture_source(image: Image.Image, box: PixelBox) -> Image.Image:
    left, top, right, bottom = box
    pad = max(8, _box_width(box) // 2)
    source_box = _clamp_box((left - pad, top - pad, left, bottom + pad), image.size)
    if _box_width(source_box) < 2 or _box_height(source_box) < 2:
        source_box = _clamp_box((left, top - pad, right, top), image.size)
    return image.crop(source_box).convert("RGBA")


def _brushed_texture(size: tuple[int, int], texture_source: Image.Image) -> Image.Image:
    base = texture_source.resize(size, Image.Resampling.BICUBIC).convert("RGB")
    gray = ImageOps.grayscale(base)
    stat = ImageStat.Stat(base)
    mean = tuple(int(v) for v in stat.mean[:3])
    texture = Image.new("RGB", size, mean)
    pix = texture.load()
    g = gray.resize(size, Image.Resampling.BICUBIC).load()
    width, height = size
    for y in range(height):
        for x in range(width):
            line = ((x * 13 + y * 3) % 19) - 9
            source = g[x, y] - 128
            value = int(line * 1.6 + source * 0.12)
            pix[x, y] = tuple(max(0, min(255, c + value)) for c in mean)
    return texture.convert("RGBA").filter(ImageFilter.GaussianBlur(0.25))


def _match_patch_stats(patch: Image.Image, reference: Image.Image, alpha: Image.Image) -> Image.Image:
    patch_rgb = patch.convert("RGB")
    ref_rgb = reference.convert("RGB")
    src_stat = ImageStat.Stat(patch_rgb, alpha)
    ref_alpha = Image.new("L", reference.size, 255)
    ref_stat = ImageStat.Stat(ref_rgb, ref_alpha)
    src_mean = src_stat.mean[:3]
    src_std = [max(v, 1.0) for v in src_stat.stddev[:3]]
    ref_mean = ref_stat.mean[:3]
    ref_std = [max(v, 1.0) for v in ref_stat.stddev[:3]]
    pix = patch_rgb.load()
    for y in range(patch_rgb.height):
        for x in range(patch_rgb.width):
            values = []
            for value, sm, ss, rm, rs in zip(pix[x, y], src_mean, src_std, ref_mean, ref_std):
                adjusted = (value - sm) * min(rs / ss, 1.2) + rm
                values.append(max(0, min(255, int(round(adjusted)))))
            pix[x, y] = tuple(values)
    result = patch_rgb.convert("RGBA")
    result.putalpha(patch.getchannel("A"))
    return result


def _mask_patch_to_full(size: tuple[int, int], patch_mask: Image.Image, box: PixelBox) -> Image.Image:
    full = Image.new("L", size, 0)
    full.paste(patch_mask.resize((_box_width(box), _box_height(box)), Image.Resampling.BILINEAR), box[:2])
    return full


def create_overlay(image: Image.Image, mask: Image.Image) -> Image.Image:
    base = image.convert("RGBA")
    red = Image.new("RGBA", base.size, (255, 0, 0, 100))
    overlay = Image.composite(red, Image.new("RGBA", base.size, (0, 0, 0, 0)), mask.convert("L"))
    return Image.alpha_composite(base, overlay)


def _metrics(base: Image.Image, candidate: Image.Image, mask: Image.Image) -> dict[str, object]:
    diff = ImageChops.difference(base.convert("RGB"), candidate.convert("RGB"))
    inside_stat = ImageStat.Stat(diff, mask.convert("L"))
    inv_mask = ImageOps.invert(mask.convert("L"))
    outside_stat = ImageStat.Stat(diff, inv_mask)
    mask_area = sum(count for value, count in enumerate(mask.histogram()) if value > 0)
    return {
        "mean_abs_diff_inside_mask": float(sum(inside_stat.mean[:3]) / 3.0),
        "mean_abs_diff_outside_mask": float(sum(outside_stat.mean[:3]) / 3.0),
        "mask_area_ratio": mask_area / float(max(1, base.width * base.height)),
        "candidate_rgb_stddev": tuple(float(v) for v in ImageStat.Stat(candidate.convert("RGB"), mask.convert("L")).stddev[:3]),
    }


def _analysis_markdown(summary: dict[str, object]) -> str:
    lines = [
        "# Latch Variant Lab",
        "",
        "This run compares local non-API geometry/rendering variants on input_0..3.",
        "Manual normalized latch boxes are used to isolate the rendering problem from localization.",
        "",
        "## Inputs",
    ]
    for item in summary["inputs"]:
        lines.append(f"- {item['input']}: `{item['debug_sheet']}`")
    lines.extend(
        [
            "",
            "## Early Decision Notes",
            "",
            *_decision_notes(),
            "",
        ]
    )
    return "\n".join(lines)


def _decision_notes() -> list[str]:
    return [
        "- Prompt-only image editing failed earlier even with a shape reference: it changed pixels but not reliable mechanics.",
        "- Reference warp can be useful only when the target latch family matches the reference; it is brittle across input_1/input_2.",
        "- Vector/CAD proxy is the most controllable path because geometry, orientation, and masks are explicit.",
        "- 3D/CAD proxy should be the production direction if visual quality can be improved with texture projection and seam cleanup.",
    ]


def _parse_bbox(value: str) -> tuple[float, float, float, float]:
    parts = [float(part.strip()) for part in value.split(",")]
    if len(parts) != 4:
        raise ValueError("bbox must contain four comma-separated values")
    return (parts[0], parts[1], parts[2], parts[3])


def _crop_normalized(image: Image.Image, bbox: tuple[float, float, float, float], padding: int) -> Image.Image:
    box = _expand_box(_normalized_to_pixels(bbox, image.size), image.size, padding)
    return image.crop(box)


def _edge_guide(image: Image.Image) -> Image.Image:
    gray = ImageOps.grayscale(image.convert("RGB"))
    edges = ImageOps.autocontrast(gray.filter(ImageFilter.FIND_EDGES))
    return ImageOps.invert(edges.filter(ImageFilter.MaxFilter(3))).convert("RGBA")


def _normalized_to_pixels(bbox: tuple[float, float, float, float], size: tuple[int, int]) -> PixelBox:
    width, height = size
    x1, y1, x2, y2 = bbox
    return (
        int(round(x1 * width)),
        int(round(y1 * height)),
        int(round(x2 * width)),
        int(round(y2 * height)),
    )


def _mask_from_box(size: tuple[int, int], box: PixelBox, feather: int) -> Image.Image:
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=max(1, _box_height(box) // 12), fill=255)
    return mask.filter(ImageFilter.GaussianBlur(feather)) if feather else mask


def _square_crop_box(box: PixelBox, size: tuple[int, int], padding: int) -> PixelBox:
    width, height = size
    left, top, right, bottom = _expand_box(box, size, padding)
    cx = (left + right) / 2
    cy = (top + bottom) / 2
    side = min(max(right - left, bottom - top), width, height)
    crop = (
        int(round(cx - side / 2)),
        int(round(cy - side / 2)),
        int(round(cx + side / 2)),
        int(round(cy + side / 2)),
    )
    return _clamp_box(crop, size)


def _expand_box(box: PixelBox, size: tuple[int, int], padding: int) -> PixelBox:
    left, top, right, bottom = box
    return _clamp_box((left - padding, top - padding, right + padding, bottom + padding), size)


def _clamp_box(box: PixelBox, size: tuple[int, int]) -> PixelBox:
    width, height = size
    left, top, right, bottom = box
    left = max(0, min(width - 1, left))
    top = max(0, min(height - 1, top))
    right = max(left + 1, min(width, right))
    bottom = max(top + 1, min(height, bottom))
    return (left, top, right, bottom)


def _box_width(box: PixelBox) -> int:
    return max(1, box[2] - box[0])


def _box_height(box: PixelBox) -> int:
    return max(1, box[3] - box[1])


def _solid_alpha(size: tuple[int, int]) -> Image.Image:
    return Image.new("L", size, 255)


def _rgba_for(material_hint: str, offset: int, alpha: int) -> tuple[int, int, int, int]:
    if "dark" in material_hint:
        base = (85, 88, 84)
    elif "brass" in material_hint or "gold" in material_hint:
        base = (188, 155, 82)
    elif "rough" in material_hint:
        base = (176, 184, 184)
    elif "white" in material_hint:
        base = (206, 211, 207)
    else:
        base = (182, 183, 178)
    return tuple(max(0, min(255, value + offset)) for value in base) + (alpha,)


if __name__ == "__main__":
    main()
