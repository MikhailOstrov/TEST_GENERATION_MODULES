from __future__ import annotations

from dataclasses import dataclass

from PIL import Image

from src.core.schemas import RegionProposal
from src.image_ops.masks import BuiltMask, MaskBuilder


@dataclass(frozen=True)
class MaskBuildResult:
    built_mask: BuiltMask
    proposals: list[RegionProposal]


class ProposalMaskBuilder:
    def __init__(self, dilation_px: int, feather_px: int) -> None:
        self._builder = MaskBuilder(dilation_px=dilation_px, feather_px=feather_px)

    def build(self, image: Image.Image, proposals: list[RegionProposal]) -> MaskBuildResult:
        return MaskBuildResult(built_mask=self._builder.build(image, proposals), proposals=proposals)
