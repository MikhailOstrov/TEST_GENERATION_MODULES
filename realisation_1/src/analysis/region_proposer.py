from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.core.schemas import ImageTask, RegionProposal
from src.domains.base import DomainProfile
from src.providers.vlm import VisionLanguageAnalyzer


@dataclass(frozen=True)
class RegionProposalResult:
    prompt: str
    raw_response: dict[str, Any]
    text: str
    proposals: list[RegionProposal]


class RegionProposer:
    def __init__(self, analyzer: VisionLanguageAnalyzer) -> None:
        self._analyzer = analyzer

    def propose(
        self,
        image_path: Path,
        task: ImageTask,
        domain: DomainProfile,
    ) -> RegionProposalResult:
        prompt = domain.analysis_prompt(task)
        analysis = self._analyzer.propose_regions(image_path, prompt)
        return RegionProposalResult(
            prompt=analysis.prompt,
            raw_response=analysis.raw_response,
            text=analysis.text,
            proposals=analysis.proposals,
        )
