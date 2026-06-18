from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

from src.image_ops.io import load_image
from src.providers.openrouter_client import OpenRouterClient


@dataclass(frozen=True)
class GeneratedCandidate:
    image: Image.Image
    raw_response: dict[str, Any]
    text: str
    metadata: dict[str, Any]


class ImageEditor:
    def __init__(self, client: OpenRouterClient, model_id: str, dry_run: bool) -> None:
        self._client = client
        self._model_id = model_id
        self._dry_run = dry_run

    def edit_masked(
        self,
        *,
        image_path: Path,
        mask_path: Path | None,
        prompt: str,
        candidates: int,
        reference_image_paths: list[Path] | None = None,
        reference_image_captions: list[str] | None = None,
    ) -> list[GeneratedCandidate]:
        if self._dry_run:
            image = load_image(image_path)
            return [
                GeneratedCandidate(
                    image=image.copy(),
                    raw_response={"dry_run": True},
                    text="Image editing skipped in dry run.",
                    metadata={
                        "model": self._model_id,
                        "dry_run": True,
                        "candidate_index": 0,
                        "reference_image_count": len(reference_image_paths or []),
                    },
                )
            ]

        generated: list[GeneratedCandidate] = []
        for index in range(candidates):
            result = self._client.generate_image(
                model=self._model_id,
                prompt=prompt,
                image_path=image_path,
                mask_path=mask_path,
                reference_image_paths=reference_image_paths,
                reference_image_captions=reference_image_captions,
                seed=index,
            )
            if not result.images:
                raise RuntimeError("OpenRouter image edit returned no image output.")
            generated.append(
                GeneratedCandidate(
                    image=result.images[0],
                    raw_response=result.raw,
                    text=result.text,
                    metadata={
                        "model": self._model_id,
                        "candidate_index": index,
                        "reference_image_count": len(reference_image_paths or []),
                        "image_source_count": len(result.image_sources),
                        "image_source_types": [
                            _image_source_type(source) for source in result.image_sources
                        ],
                    },
                )
            )
        return generated


def _image_source_type(source: str) -> str:
    if source.startswith("data:image/"):
        prefix = source.split(";", 1)[0]
        return prefix.removeprefix("data:image/")
    if source.startswith("http://") or source.startswith("https://"):
        return "remote_url"
    return "unknown"
