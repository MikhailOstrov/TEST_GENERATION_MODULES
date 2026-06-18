from __future__ import annotations

from abc import ABC, abstractmethod

from src.core.schemas import ImageTask, RegionProposal


class DomainProfile(ABC):
    name: str

    @abstractmethod
    def analysis_prompt(self, task: ImageTask) -> str:
        raise NotImplementedError

    @abstractmethod
    def mandatory_region_queries(self) -> list[str]:
        raise NotImplementedError

    @abstractmethod
    def edit_prompt(self, task: ImageTask, regions: list[RegionProposal]) -> str:
        raise NotImplementedError

    @abstractmethod
    def validation_prompt(self, task: ImageTask) -> str:
        raise NotImplementedError

    @abstractmethod
    def preserve_list(self) -> list[str]:
        raise NotImplementedError
