from __future__ import annotations

from dataclasses import dataclass, replace

from PIL import Image, ImageChops

from src.core.schemas import BBox, RegionProposal, to_jsonable


@dataclass(frozen=True)
class ProposalRefinement:
    original: RegionProposal
    refined: RegionProposal
    changed: bool
    reason: str
    metrics: dict[str, object]

    def to_dict(self) -> dict[str, object]:
        return {
            "original": to_jsonable(self.original),
            "refined": to_jsonable(self.refined),
            "changed": self.changed,
            "reason": self.reason,
            "metrics": self.metrics,
        }


@dataclass(frozen=True)
class ProposalRefinementResult:
    proposals: list[RegionProposal]
    refinements: list[ProposalRefinement]
    metadata: dict[str, object]


class AlphaProtrusionRefiner:
    _LATCH_MARKERS = ("latch", "tongue", "bevel")

    def __init__(
        self,
        *,
        broad_height_threshold: float = 0.25,
        broad_area_threshold: float = 0.025,
        min_right_extent_ratio: float = 0.92,
        min_band_height_px: int = 8,
        padding_px: int = 8,
    ) -> None:
        self._broad_height_threshold = broad_height_threshold
        self._broad_area_threshold = broad_area_threshold
        self._min_right_extent_ratio = min_right_extent_ratio
        self._min_band_height_px = min_band_height_px
        self._padding_px = padding_px

    def refine(
        self,
        image: Image.Image,
        proposals: list[RegionProposal],
    ) -> ProposalRefinementResult:
        mask = _object_mask(image)
        refinements: list[ProposalRefinement] = []
        refined_proposals: list[RegionProposal] = []

        for proposal in proposals:
            refinement = self._refine_one(mask, proposal)
            refinements.append(refinement)
            refined_proposals.append(refinement.refined)

        return ProposalRefinementResult(
            proposals=refined_proposals,
            refinements=refinements,
            metadata={
                "input_count": len(proposals),
                "changed_count": sum(1 for item in refinements if item.changed),
                "strategy": "alpha_protrusion_for_broad_latch_regions",
            },
        )

    def _refine_one(self, mask: Image.Image, proposal: RegionProposal) -> ProposalRefinement:
        if not self._is_latch_like(proposal.label):
            return self._unchanged(proposal, "label_not_latch_like")

        refined_bbox, metrics = self._find_bottom_right_protrusion(mask, proposal.bbox)
        if refined_bbox is None:
            return self._unchanged(proposal, "no_alpha_protrusion_found", metrics)
        if refined_bbox.iou(proposal.bbox) > 0.95:
            return self._unchanged(proposal, "alpha_refinement_matches_original", metrics)

        refined = replace(
            proposal,
            bbox=refined_bbox,
            source=f"{proposal.source}+alpha_protrusion_refiner",
            reason=f"{proposal.reason} Refined to the visible protruding latch silhouette.",
        )
        return ProposalRefinement(
            original=proposal,
            refined=refined,
            changed=True,
            reason="broad_latch_bbox_refined_to_bottom_right_protrusion",
            metrics=metrics,
        )

    def _find_bottom_right_protrusion(
        self,
        mask: Image.Image,
        bbox: BBox,
    ) -> tuple[BBox | None, dict[str, object]]:
        width, height = mask.size
        left, top, _right, bottom = bbox.to_pixels(width, height)
        right_extent_px = int(round(width * self._min_right_extent_ratio))
        rows: list[tuple[int, int, int]] = []

        pixels = mask.load()
        for y in range(top, bottom):
            xs = [x for x in range(left, width) if pixels[x, y] > 16]
            if not xs:
                continue
            min_x = min(xs)
            max_x = max(xs)
            if max_x >= right_extent_px:
                rows.append((y, min_x, max_x))

        bands = _contiguous_bands(rows)
        bands = [
            band
            for band in bands
            if band["bottom"] - band["top"] + 1 >= self._min_band_height_px
        ]
        metrics: dict[str, object] = {
            "row_count": len(rows),
            "band_count": len(bands),
            "bands": bands,
            "right_extent_px": right_extent_px,
            "search_left_px": left,
        }
        if not bands:
            return None, metrics

        selected = max(bands, key=lambda band: band["bottom"])
        refined = _box_from_pixels(
            (
                selected["min_x"] - self._padding_px,
                selected["top"] - self._padding_px,
                selected["max_x"] + self._padding_px,
                selected["bottom"] + self._padding_px,
            ),
            mask.size,
        )
        metrics["selected_band"] = selected
        metrics["refined_bbox"] = to_jsonable(refined)
        return refined, metrics

    def _is_latch_like(self, label: str) -> bool:
        normalized = label.lower()
        return any(marker in normalized for marker in self._LATCH_MARKERS)

    def _unchanged(
        self,
        proposal: RegionProposal,
        reason: str,
        metrics: dict[str, object] | None = None,
    ) -> ProposalRefinement:
        return ProposalRefinement(
            original=proposal,
            refined=proposal,
            changed=False,
            reason=reason,
            metrics=metrics or {},
        )


def _object_mask(image: Image.Image) -> Image.Image:
    rgba = image.convert("RGBA")
    alpha = rgba.getchannel("A")
    if alpha.getbbox() is not None:
        return alpha
    background = Image.new("RGBA", rgba.size, rgba.getpixel((0, 0)))
    diff = ImageChops.difference(rgba, background).convert("L")
    return diff.point(lambda value: 255 if value > 12 else 0)


def _contiguous_bands(rows: list[tuple[int, int, int]]) -> list[dict[str, int]]:
    if not rows:
        return []
    bands: list[dict[str, int]] = []
    current = {
        "top": rows[0][0],
        "bottom": rows[0][0],
        "min_x": rows[0][1],
        "max_x": rows[0][2],
    }
    previous_y = rows[0][0]
    for y, min_x, max_x in rows[1:]:
        if y == previous_y + 1:
            current["bottom"] = y
            current["min_x"] = min(current["min_x"], min_x)
            current["max_x"] = max(current["max_x"], max_x)
        else:
            bands.append(current)
            current = {"top": y, "bottom": y, "min_x": min_x, "max_x": max_x}
        previous_y = y
    bands.append(current)
    return bands


def _box_from_pixels(box: tuple[int, int, int, int], image_size: tuple[int, int]) -> BBox:
    width, height = image_size
    left, top, right, bottom = box
    left = max(0, min(width, left))
    right = max(0, min(width, right))
    top = max(0, min(height, top))
    bottom = max(0, min(height, bottom))
    return BBox(
        x1=left / width,
        y1=top / height,
        x2=right / width,
        y2=bottom / height,
    ).clamped()
