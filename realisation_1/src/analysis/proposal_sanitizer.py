from __future__ import annotations

from dataclasses import dataclass

from src.core.config import ProposalConfig
from src.core.schemas import RegionProposal, to_jsonable


@dataclass(frozen=True)
class ProposalDecision:
    proposal: RegionProposal
    accepted: bool
    reasons: list[str]
    metrics: dict[str, object]

    def to_dict(self) -> dict[str, object]:
        return {
            "proposal": to_jsonable(self.proposal),
            "accepted": self.accepted,
            "reasons": self.reasons,
            "metrics": self.metrics,
        }


@dataclass(frozen=True)
class ProposalSanitizerResult:
    accepted: list[RegionProposal]
    rejected: list[ProposalDecision]
    decisions: list[ProposalDecision]
    metadata: dict[str, object]


class ProposalSanitizer:
    def __init__(self, config: ProposalConfig) -> None:
        self._config = config

    def sanitize(
        self,
        proposals: list[RegionProposal],
        image_size: tuple[int, int],
    ) -> ProposalSanitizerResult:
        accepted: list[RegionProposal] = []
        rejected: list[ProposalDecision] = []
        decisions: list[ProposalDecision] = []

        ranked = sorted(proposals, key=lambda proposal: proposal.confidence, reverse=True)
        for proposal in ranked:
            reasons = self._rejection_reasons(proposal, image_size, accepted)
            if reasons:
                decision = self._decision(proposal, accepted=False, reasons=reasons, image_size=image_size)
                rejected.append(decision)
                decisions.append(decision)
                continue
            if len(accepted) >= self._config.max_regions:
                decision = self._decision(
                    proposal,
                    accepted=False,
                    reasons=["max_regions_reached"],
                    image_size=image_size,
                )
                rejected.append(decision)
                decisions.append(decision)
                continue

            accepted.append(proposal)
            decisions.append(self._decision(proposal, accepted=True, reasons=[], image_size=image_size))

        return ProposalSanitizerResult(
            accepted=accepted,
            rejected=rejected,
            decisions=decisions,
            metadata={
                "input_count": len(proposals),
                "accepted_count": len(accepted),
                "rejected_count": len(rejected),
                "config": to_jsonable(self._config),
            },
        )

    def _rejection_reasons(
        self,
        proposal: RegionProposal,
        image_size: tuple[int, int],
        accepted: list[RegionProposal],
    ) -> list[str]:
        width, height = image_size
        box = proposal.bbox
        box_px = box.to_pixels(width, height)
        box_width_px = box_px[2] - box_px[0]
        box_height_px = box_px[3] - box_px[1]
        reasons: list[str] = []

        if box.is_empty():
            reasons.append("empty_bbox")
        if proposal.confidence < self._config.min_confidence:
            reasons.append("confidence_below_threshold")
        if not self._config.allow_text_regions and _is_text_like(proposal.label):
            reasons.append("text_regions_disabled")
        if box.area() < self._config.min_area_ratio:
            reasons.append("area_below_threshold")
        if box.area() > self._config.max_area_ratio:
            reasons.append("area_above_threshold")
        if box_width_px < self._config.min_side_px or box_height_px < self._config.min_side_px:
            reasons.append("side_below_threshold")
        if self._touches_full_span(box.width(), box.height()):
            reasons.append("full_span_like_bbox")

        for prior in accepted:
            if box.iou(prior.bbox) > self._config.max_duplicate_iou:
                reasons.append(f"duplicate_of:{prior.id}")
                break

        return reasons

    def _touches_full_span(self, width: float, height: float) -> bool:
        return (
            width >= self._config.full_span_threshold
            or height >= self._config.full_span_threshold
        )

    def _decision(
        self,
        proposal: RegionProposal,
        *,
        accepted: bool,
        reasons: list[str],
        image_size: tuple[int, int],
    ) -> ProposalDecision:
        width, height = image_size
        box = proposal.bbox
        box_px = box.to_pixels(width, height)
        return ProposalDecision(
            proposal=proposal,
            accepted=accepted,
            reasons=reasons,
            metrics={
                "area_ratio": box.area(),
                "width_ratio": box.width(),
                "height_ratio": box.height(),
                "bbox_px": box_px,
                "confidence": proposal.confidence,
            },
        )


def _is_text_like(label: str) -> bool:
    normalized = label.lower()
    return any(marker in normalized for marker in ("text", "logo", "letter", "word"))
