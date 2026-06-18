from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from src.core.schemas import Candidate, PipelineContext, RegionProposal
from src.image_ops.crops import mirrored_horizontal_box
from src.image_ops.io import load_image
from src.image_ops.masks import create_mask_overlay


@dataclass(frozen=True)
class Point:
    x: float
    y: float

    def as_tuple(self) -> tuple[float, float]:
        return (self.x, self.y)


@dataclass(frozen=True)
class Line:
    a: Point
    b: Point


@dataclass(frozen=True)
class LatchKeypoints:
    base_top: Point
    base_bottom: Point
    tip_top: Point
    tip_bottom: Point
    bevel_line: Line | None
    direction: str
    confidence: float
    source_box: tuple[int, int, int, int]
    label: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "base_top": self.base_top.as_tuple(),
            "base_bottom": self.base_bottom.as_tuple(),
            "tip_top": self.tip_top.as_tuple(),
            "tip_bottom": self.tip_bottom.as_tuple(),
            "bevel_line": None
            if self.bevel_line is None
            else {
                "a": self.bevel_line.a.as_tuple(),
                "b": self.bevel_line.b.as_tuple(),
            },
            "direction": self.direction,
            "confidence": self.confidence,
            "source_box": self.source_box,
            "label": self.label,
        }


@dataclass(frozen=True)
class TargetLatchGeometry:
    flat_box: tuple[int, int, int, int]
    bevel_polygon: list[tuple[int, int]]
    alpha_polygon: list[tuple[int, int]]
    direction: str
    confidence: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "flat_box": self.flat_box,
            "bevel_polygon": self.bevel_polygon,
            "alpha_polygon": self.alpha_polygon,
            "direction": self.direction,
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class ParametricRepairResult:
    candidate: Candidate
    keypoints: LatchKeypoints
    geometry: TargetLatchGeometry


class ParametricLatchRepairer:
    """Builds a deterministic 2.5D latch candidate from the detected latch ROI."""

    def repair(self, context: PipelineContext, stage_name: str) -> ParametricRepairResult | None:
        baseline = load_image(context.data["baseline_image_path"]).convert("RGBA")
        source = load_image(context.data["preprocessed_image_path"]).convert("RGBA")
        mask = load_image(context.data["mask_path"], mode="L")
        proposals = list(context.data.get("region_proposals") or [])

        keypoints = fit_latch_keypoints(mask, proposals, baseline.size)
        if keypoints is None:
            return None

        geometry = build_target_geometry(keypoints, baseline.size)
        source_box = mirrored_horizontal_box(keypoints.source_box, source.width)
        donor_patch = _safe_crop(source, _expand_box(source_box, source.size, 12))
        flat_texture = synthesize_flat_texture(
            donor_patch,
            size=_box_size(geometry.flat_box),
            direction=geometry.direction,
        )
        clean_body, fill_color = remove_wrong_latch(baseline, mask, keypoints.source_box)
        rendered_latch = render_latch_layer(
            image_size=baseline.size,
            geometry=geometry,
            flat_texture=flat_texture,
            base_color=fill_color,
        )
        candidate_image = Image.alpha_composite(clean_body, rendered_latch)
        repair_mask = target_geometry_mask(baseline.size, geometry)
        repair_mask_path = context.artifacts.save_image(
            stage_name,
            "parametric_composite_mask.png",
            repair_mask,
            {
                "source": "target_latch_geometry",
                "target_geometry": geometry.to_dict(),
            },
            metadata_filename="parametric_composite_mask.metadata.json",
        )
        repair_overlay_path = context.artifacts.save_image(
            stage_name,
            "parametric_composite_mask_overlay.png",
            create_mask_overlay(baseline, repair_mask),
            {
                "source": context.data.get("baseline_image_path"),
                "mask": repair_mask_path,
            },
            metadata_filename="parametric_composite_mask_overlay.metadata.json",
        )

        _write_debug_artifacts(
            context=context,
            stage_name=stage_name,
            baseline=baseline,
            clean_body=clean_body,
            donor_patch=donor_patch,
            flat_texture=flat_texture,
            rendered_latch=rendered_latch,
            keypoints=keypoints,
            geometry=geometry,
        )

        metadata = {
            "model": "deterministic:parametric_latch_renderer",
            "repair_strategy": "parametric_latch",
            "geometry_confidence": keypoints.confidence,
            "target_geometry_confidence": geometry.confidence,
            "source_box": keypoints.source_box,
            "source_texture_box": source_box,
            "candidate_strategy": "single_parametric_latch_candidate",
        }
        image_path = context.artifacts.save_image(
            stage_name,
            "candidate_00.png",
            candidate_image,
            metadata,
            metadata_filename="candidate_00.metadata.json",
        )
        context.artifacts.write_stage_json(
            stage_name,
            "candidate_00.raw_response.json",
            {
                "deterministic": True,
                "operation": "parametric_latch_render",
                "keypoints": keypoints.to_dict(),
                "target_geometry": geometry.to_dict(),
            },
        )
        return ParametricRepairResult(
            candidate=Candidate(id="candidate_00", image_path=image_path, metadata=metadata),
            keypoints=keypoints,
            geometry=geometry,
        )


def fit_latch_keypoints(
    mask: Image.Image,
    proposals: list[RegionProposal],
    image_size: tuple[int, int],
) -> LatchKeypoints | None:
    width, height = image_size
    proposal = _select_latch_proposal(proposals)
    box = _proposal_box(proposal, image_size) if proposal else _threshold_bbox(mask)
    if box is None:
        return None
    x1, y1, x2, y2 = _clamp_box(box, image_size)
    if x2 - x1 < 3 or y2 - y1 < 3:
        return None

    direction = "right" if (x1 + x2) / 2.0 >= width / 2.0 else "left"
    raw_height = y2 - y1
    vertical_inset = max(1, int(round(raw_height * 0.08)))
    y_top = y1 + vertical_inset
    y_bottom = y2 - vertical_inset

    if direction == "right":
        base_x, tip_x = x1, x2
    else:
        base_x, tip_x = x2, x1

    bevel_line = _bevel_line_from_polygon(proposal, image_size, direction) if proposal else None
    confidence = _keypoint_confidence(proposal, box, image_size)
    label = proposal.label if proposal else "mask"
    return LatchKeypoints(
        base_top=Point(base_x, y_top),
        base_bottom=Point(base_x, y_bottom),
        tip_top=Point(tip_x, y_top),
        tip_bottom=Point(tip_x, y_bottom),
        bevel_line=bevel_line,
        direction=direction,
        confidence=confidence,
        source_box=(x1, y1, x2, y2),
        label=label,
    )


def build_target_geometry(
    keypoints: LatchKeypoints,
    image_size: tuple[int, int],
) -> TargetLatchGeometry:
    x1, y1, x2, y2 = keypoints.source_box
    width = max(3, x2 - x1)
    height = max(3, y2 - y1)
    y_mid = (keypoints.base_top.y + keypoints.base_bottom.y) / 2.0
    target_height = max(4, int(round(height * 0.70)))
    top = int(round(y_mid - target_height / 2.0))
    bottom = int(round(y_mid + target_height / 2.0))
    bevel_width = max(2, int(round(width * 0.16)))

    if keypoints.direction == "right":
        base = int(round(x1 + width * 0.32))
        tip = int(round(keypoints.tip_top.x))
        flat_right = max(base + 2, tip - bevel_width)
        flat_box = (base, top, flat_right, bottom)
        bevel_polygon = [
            (flat_right, top),
            (tip, top + max(1, target_height // 5)),
            (tip, bottom - max(1, target_height // 5)),
            (flat_right, bottom),
        ]
        alpha_polygon = [(base, top), (flat_right, top), *bevel_polygon[1:3], (flat_right, bottom), (base, bottom)]
    else:
        base = int(round(x2 - width * 0.32))
        tip = int(round(keypoints.tip_top.x))
        flat_left = min(base - 2, tip + bevel_width)
        flat_box = (flat_left, top, base, bottom)
        bevel_polygon = [
            (flat_left, top),
            (tip, top + max(1, target_height // 5)),
            (tip, bottom - max(1, target_height // 5)),
            (flat_left, bottom),
        ]
        alpha_polygon = [(base, top), (flat_left, top), *bevel_polygon[1:3], (flat_left, bottom), (base, bottom)]

    flat_box = _normalize_box(flat_box)
    flat_box = _clamp_box(flat_box, image_size)
    alpha_polygon = [_clamp_point(point, image_size) for point in alpha_polygon]
    bevel_polygon = [_clamp_point(point, image_size) for point in bevel_polygon]
    return TargetLatchGeometry(
        flat_box=flat_box,
        bevel_polygon=bevel_polygon,
        alpha_polygon=alpha_polygon,
        direction=keypoints.direction,
        confidence=keypoints.confidence,
    )


def synthesize_flat_texture(
    donor_patch: Image.Image,
    size: tuple[int, int],
    direction: str = "right",
) -> Image.Image:
    width, height = max(1, size[0]), max(1, size[1])
    donor = donor_patch.convert("RGBA").resize((width, height), Image.Resampling.BICUBIC)
    blur_radius = max(1.0, min(width, height) / 7.0)
    low = donor.filter(ImageFilter.GaussianBlur(blur_radius)).convert("RGBA")
    base_color = _average_metal_color(donor) or (180, 180, 176, 255)

    out = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    donor_px = donor.load()
    low_px = low.load()
    out_px = out.load()
    for y in range(height):
        y_factor = (y / max(1, height - 1)) - 0.5
        for x in range(width):
            t = x / max(1, width - 1)
            if direction == "left":
                t = 1.0 - t
            shade = 0.88 + 0.18 * t - 0.06 * y_factor
            src = donor_px[x, y]
            smooth = low_px[x, y]
            channels = []
            for index in range(3):
                high = src[index] - smooth[index]
                value = base_color[index] * shade + high * 0.45
                channels.append(_clamp_int(value))
            out_px[x, y] = (channels[0], channels[1], channels[2], 255)
    return out


def remove_wrong_latch(
    baseline: Image.Image,
    mask: Image.Image,
    source_box: tuple[int, int, int, int],
) -> tuple[Image.Image, tuple[int, int, int, int]]:
    clean = baseline.copy().convert("RGBA")
    fill_color = _sample_adjacent_color(baseline, source_box) or (170, 170, 166, 255)
    hard_mask = mask.point(lambda value: 255 if value > 8 else 0)
    box = hard_mask.getbbox()
    if box is None:
        return clean, fill_color
    pixels = clean.load()
    mask_pixels = hard_mask.load()
    for y in range(box[1], box[3]):
        for x in range(box[0], box[2]):
            if mask_pixels[x, y]:
                pixels[x, y] = fill_color
    return clean, fill_color


def render_latch_layer(
    *,
    image_size: tuple[int, int],
    geometry: TargetLatchGeometry,
    flat_texture: Image.Image,
    base_color: tuple[int, int, int, int],
) -> Image.Image:
    layer = Image.new("RGBA", image_size, (0, 0, 0, 0))
    alpha_box = _polygon_bbox(geometry.alpha_polygon)
    if alpha_box is None:
        return layer
    flat_box = geometry.flat_box
    flat_w, flat_h = _box_size(alpha_box)

    flat_mask = Image.new("L", image_size, 0)
    mask_draw = ImageDraw.Draw(flat_mask)
    mask_draw.polygon(geometry.alpha_polygon, fill=255)
    layer.alpha_composite(flat_texture.resize((flat_w, flat_h), Image.Resampling.BICUBIC), alpha_box[:2])
    layer.putalpha(ImageChops.multiply(layer.getchannel("A"), flat_mask))

    draw = ImageDraw.Draw(layer, "RGBA")
    highlight = (255, 255, 255, 46)
    shadow = (35, 35, 35, 46)
    width = max(1, flat_h // 16)

    left, top, right, bottom = alpha_box
    draw.line([(left, top), (right, top)], fill=highlight, width=width)
    draw.line([(left, bottom), (right, bottom)], fill=shadow, width=width)
    draw.line(geometry.alpha_polygon + [geometry.alpha_polygon[0]], fill=(60, 60, 60, 34), width=1)

    return layer.filter(ImageFilter.GaussianBlur(0.15))


def target_geometry_mask(image_size: tuple[int, int], geometry: TargetLatchGeometry) -> Image.Image:
    mask = Image.new("L", image_size, 0)
    draw = ImageDraw.Draw(mask)
    if geometry.alpha_polygon:
        draw.polygon(geometry.alpha_polygon, fill=255)
    return mask.filter(ImageFilter.GaussianBlur(1.2))


def _polygon_bbox(points: list[tuple[int, int]]) -> tuple[int, int, int, int] | None:
    if not points:
        return None
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return (min(xs), min(ys), max(xs), max(ys))


def _write_debug_artifacts(
    *,
    context: PipelineContext,
    stage_name: str,
    baseline: Image.Image,
    clean_body: Image.Image,
    donor_patch: Image.Image,
    flat_texture: Image.Image,
    rendered_latch: Image.Image,
    keypoints: LatchKeypoints,
    geometry: TargetLatchGeometry,
) -> None:
    overlay = baseline.copy().convert("RGBA")
    draw = ImageDraw.Draw(overlay, "RGBA")
    draw.rectangle(keypoints.source_box, outline=(255, 0, 0, 255), width=3)
    for point in (keypoints.base_top, keypoints.base_bottom, keypoints.tip_top, keypoints.tip_bottom):
        _draw_point(draw, point, fill=(0, 255, 255, 255))
    draw.line([keypoints.base_top.as_tuple(), keypoints.base_bottom.as_tuple()], fill=(0, 255, 0, 255), width=3)
    draw.line([keypoints.tip_top.as_tuple(), keypoints.tip_bottom.as_tuple()], fill=(255, 255, 0, 255), width=3)

    target_overlay = baseline.copy().convert("RGBA")
    target_draw = ImageDraw.Draw(target_overlay, "RGBA")
    target_draw.rectangle(geometry.flat_box, outline=(0, 255, 0, 255), width=3)
    if geometry.bevel_polygon:
        target_draw.line(geometry.bevel_polygon + [geometry.bevel_polygon[0]], fill=(255, 255, 0, 255), width=3)
    if geometry.alpha_polygon:
        target_draw.line(geometry.alpha_polygon + [geometry.alpha_polygon[0]], fill=(0, 180, 255, 255), width=2)

    context.artifacts.write_stage_json(
        stage_name,
        "parametric_geometry.json",
        {"keypoints": keypoints.to_dict(), "target_geometry": geometry.to_dict()},
    )
    context.artifacts.save_image(stage_name, "parametric_keypoints_overlay.png", overlay, None)
    context.artifacts.save_image(stage_name, "parametric_target_overlay.png", target_overlay, None)
    context.artifacts.save_image(stage_name, "parametric_clean_body.png", clean_body, None)
    context.artifacts.save_image(stage_name, "parametric_donor_patch.png", donor_patch, None)
    context.artifacts.save_image(stage_name, "parametric_flat_texture.png", flat_texture, None)
    context.artifacts.save_image(stage_name, "parametric_rendered_latch.png", rendered_latch, None)


def _select_latch_proposal(proposals: list[RegionProposal]) -> RegionProposal | None:
    if not proposals:
        return None
    preferred = [
        proposal
        for proposal in proposals
        if any(token in proposal.label.lower() for token in ("latch", "tongue", "bolt"))
    ]
    return max(preferred or proposals, key=lambda item: item.confidence)


def _proposal_box(
    proposal: RegionProposal,
    image_size: tuple[int, int],
) -> tuple[int, int, int, int]:
    if proposal.polygon:
        points = [(int(round(x * image_size[0])), int(round(y * image_size[1]))) for x, y in proposal.polygon]
        xs = [point[0] for point in points]
        ys = [point[1] for point in points]
        return (min(xs), min(ys), max(xs), max(ys))
    return proposal.bbox.to_pixels(image_size[0], image_size[1])


def _threshold_bbox(mask: Image.Image) -> tuple[int, int, int, int] | None:
    hard = mask.point(lambda value: 255 if value > 32 else 0)
    return hard.getbbox()


def _bevel_line_from_polygon(
    proposal: RegionProposal,
    image_size: tuple[int, int],
    direction: str,
) -> Line | None:
    if not proposal.polygon or len(proposal.polygon) < 3:
        return None
    points = [Point(x * image_size[0], y * image_size[1]) for x, y in proposal.polygon]
    if direction == "right":
        edge_points = sorted(points, key=lambda point: point.x, reverse=True)[:2]
    else:
        edge_points = sorted(points, key=lambda point: point.x)[:2]
    if len(edge_points) != 2:
        return None
    return Line(edge_points[0], edge_points[1])


def _keypoint_confidence(
    proposal: RegionProposal | None,
    box: tuple[int, int, int, int],
    image_size: tuple[int, int],
) -> float:
    width = max(1, box[2] - box[0])
    height = max(1, box[3] - box[1])
    area_ratio = (width * height) / max(1, image_size[0] * image_size[1])
    aspect_bonus = 0.15 if width >= height * 0.6 else 0.0
    proposal_bonus = 0.15 if proposal is not None else 0.0
    polygon_bonus = 0.1 if proposal is not None and proposal.polygon else 0.0
    size_bonus = 0.1 if 0.00002 <= area_ratio <= 0.03 else 0.0
    label_bonus = (
        0.1
        if proposal is not None
        and any(token in proposal.label.lower() for token in ("latch", "tongue", "bolt"))
        else 0.0
    )
    return min(0.95, 0.35 + aspect_bonus + proposal_bonus + polygon_bonus + size_bonus + label_bonus)


def _safe_crop(image: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
    box = _clamp_box(box, image.size)
    if box[2] <= box[0] or box[3] <= box[1]:
        return Image.new("RGBA", (8, 8), (170, 170, 166, 255))
    return image.crop(box)


def _expand_box(
    box: tuple[int, int, int, int],
    image_size: tuple[int, int],
    padding: int,
) -> tuple[int, int, int, int]:
    return _clamp_box((box[0] - padding, box[1] - padding, box[2] + padding, box[3] + padding), image_size)


def _normalize_box(box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    x1, y1, x2, y2 = box
    if x2 < x1:
        x1, x2 = x2, x1
    if y2 < y1:
        y1, y2 = y2, y1
    return (x1, y1, x2, y2)


def _clamp_box(
    box: tuple[int, int, int, int],
    image_size: tuple[int, int],
) -> tuple[int, int, int, int]:
    x1, y1, x2, y2 = _normalize_box(box)
    width, height = image_size
    return (
        max(0, min(width, x1)),
        max(0, min(height, y1)),
        max(0, min(width, x2)),
        max(0, min(height, y2)),
    )


def _clamp_point(point: tuple[int, int], image_size: tuple[int, int]) -> tuple[int, int]:
    return (
        max(0, min(image_size[0], int(point[0]))),
        max(0, min(image_size[1], int(point[1]))),
    )


def _box_size(box: tuple[int, int, int, int]) -> tuple[int, int]:
    return (max(1, box[2] - box[0]), max(1, box[3] - box[1]))


def _average_metal_color(image: Image.Image) -> tuple[int, int, int, int] | None:
    rgba = image.convert("RGBA")
    source = rgba.load()
    pixels = []
    for y in range(rgba.height):
        for x in range(rgba.width):
            r, g, b, a = source[x, y]
            if a < 64:
                continue
            brightness = (r + g + b) / 3.0
            saturation = max(r, g, b) - min(r, g, b)
            if 35 <= brightness <= 238 and saturation <= 75:
                pixels.append((r, g, b, a))
    if not pixels:
        for y in range(rgba.height):
            for x in range(rgba.width):
                pixel = source[x, y]
                if pixel[3] >= 64:
                    pixels.append(pixel)
    if not pixels:
        return None
    pixels = pixels[:4000]
    return (
        sum(pixel[0] for pixel in pixels) // len(pixels),
        sum(pixel[1] for pixel in pixels) // len(pixels),
        sum(pixel[2] for pixel in pixels) // len(pixels),
        255,
    )


def _sample_adjacent_color(
    image: Image.Image,
    box: tuple[int, int, int, int],
) -> tuple[int, int, int, int] | None:
    x1, y1, x2, y2 = _clamp_box(box, image.size)
    pad = max(3, min(12, (y2 - y1) // 3))
    strips = [
        _clamp_box((x1 - pad, y1, x1, y2), image.size),
        _clamp_box((x2, y1, x2 + pad, y2), image.size),
        _clamp_box((x1, y1 - pad, x2, y1), image.size),
        _clamp_box((x1, y2, x2, y2 + pad), image.size),
    ]
    patches = [_safe_crop(image, strip) for strip in strips if strip[2] > strip[0] and strip[3] > strip[1]]
    if not patches:
        return None
    canvas_width = sum(patch.width for patch in patches)
    canvas_height = max(patch.height for patch in patches)
    canvas = Image.new("RGBA", (canvas_width, canvas_height), (0, 0, 0, 0))
    offset = 0
    for patch in patches:
        canvas.alpha_composite(patch, (offset, 0))
        offset += patch.width
    return _average_metal_color(canvas)


def _shade_color(color: tuple[int, int, int, int], factor: float) -> tuple[int, int, int, int]:
    return (_clamp_int(color[0] * factor), _clamp_int(color[1] * factor), _clamp_int(color[2] * factor), color[3])


def _clamp_int(value: float) -> int:
    return max(0, min(255, int(round(value))))


def _draw_point(draw: ImageDraw.ImageDraw, point: Point, fill: tuple[int, int, int, int]) -> None:
    radius = 5
    draw.ellipse((point.x - radius, point.y - radius, point.x + radius, point.y + radius), fill=fill)
