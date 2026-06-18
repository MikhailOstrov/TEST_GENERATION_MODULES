from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.core.schemas import RegionProposal
from src.providers.openrouter_client import OpenRouterClient, OpenRouterResult


@dataclass(frozen=True)
class RegionAnalysis:
    prompt: str
    raw_response: dict[str, Any]
    text: str
    proposals: list[RegionProposal]


class VisionLanguageAnalyzer:
    def __init__(self, client: OpenRouterClient, model_id: str, dry_run: bool) -> None:
        self._client = client
        self._model_id = model_id
        self._dry_run = dry_run

    def propose_regions(self, image_path: Path, prompt: str) -> RegionAnalysis:
        if self._dry_run:
            return RegionAnalysis(
                prompt=prompt,
                raw_response={"dry_run": True, "regions": []},
                text='{"regions": []}',
                proposals=[],
            )

        result = self._client.complete_text_with_images(
            model=self._model_id,
            prompt=prompt,
            image_paths=[image_path],
            json_response=True,
        )
        return self._parse_regions(prompt, result)

    def validate_image(self, image_path: Path, prompt: str) -> dict[str, Any]:
        return self.validate_images([image_path], prompt)

    def validate_images(self, image_paths: list[Path], prompt: str) -> dict[str, Any]:
        if self._dry_run:
            return {
                "dry_run": True,
                "passed": True,
                "notes": "VLM validation skipped in dry run.",
                "checklist": {},
            }
        result = self._client.complete_text_with_images(
            model=self._model_id,
            prompt=prompt,
            image_paths=image_paths,
            json_response=True,
        )
        parsed = _extract_json_object(result.text)
        parsed["raw_text"] = result.text
        parsed["raw_response"] = result.raw
        return parsed

    def _parse_regions(self, prompt: str, result: OpenRouterResult) -> RegionAnalysis:
        parsed = _extract_json_object(result.text)
        raw_regions = parsed.get("regions", [])
        if not isinstance(raw_regions, list):
            raw_regions = []
        proposals: list[RegionProposal] = []
        for index, item in enumerate(raw_regions):
            if not isinstance(item, dict):
                continue
            item = _normalize_vlm_region_geometry(item)
            try:
                proposal = RegionProposal.from_mapping(item, index)
            except (KeyError, TypeError, ValueError):
                continue
            if proposal.bbox.is_empty():
                continue
            proposals.append(proposal)
        return RegionAnalysis(
            prompt=prompt,
            raw_response=result.raw,
            text=result.text,
            proposals=proposals,
        )


def _extract_json_object(text: str) -> dict[str, Any]:
    text = text.strip()
    if not text:
        return {}
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL)
    if fenced:
        text = fenced.group(1)
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            return {}
        parsed = json.loads(text[start : end + 1])
    if isinstance(parsed, dict):
        return parsed
    if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
        return parsed[0]
    return {}


def _normalize_vlm_region_geometry(item: dict[str, Any]) -> dict[str, Any]:
    copy = dict(item)
    changed = False

    bbox = item.get("bbox") or item.get("box")
    if isinstance(bbox, dict):
        normalized = dict(bbox)
        for key in ("x1", "y1", "x2", "y2"):
            if key not in normalized:
                continue
            normalized_value, value_changed = _normalize_coordinate(normalized[key])
            normalized[key] = normalized_value
            changed = changed or value_changed
        copy["bbox"] = normalized

    normalized_polygon: list[Any] | None = None
    polygon = item.get("polygon")
    if isinstance(polygon, list):
        normalized_polygon = []
        for point in polygon:
            if isinstance(point, dict):
                x_value = point.get("x")
                y_value = point.get("y")
                x, x_changed = _normalize_coordinate(x_value)
                y, y_changed = _normalize_coordinate(y_value)
                normalized_polygon.append({"x": x, "y": y})
                changed = changed or x_changed or y_changed
            elif isinstance(point, (list, tuple)) and len(point) == 2:
                x, x_changed = _normalize_coordinate(point[0])
                y, y_changed = _normalize_coordinate(point[1])
                normalized_polygon.append([x, y])
                changed = changed or x_changed or y_changed
            else:
                normalized_polygon.append(point)
        copy["polygon"] = normalized_polygon

    bbox_copy = copy.get("bbox")
    if isinstance(bbox_copy, dict) and normalized_polygon:
        polygon_bbox = _bbox_from_polygon(normalized_polygon)
        if polygon_bbox is not None and _is_full_span_like_bbox(bbox_copy):
            copy["bbox"] = polygon_bbox
            changed = True

    if not changed:
        return item
    copy["source"] = f"{item.get('source') or 'vlm'}+bbox_normalizer"
    return copy


def _normalize_coordinate(value: Any) -> tuple[Any, bool]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return value, False
    if 1.0 < number <= 10.0:
        return number / 10.0, True
    if 10.0 < number <= 100.0:
        return number / 100.0, True
    if 100.0 < number <= 1000.0:
        return number / 1000.0, True
    return value, False


def _bbox_from_polygon(polygon: list[Any]) -> dict[str, float] | None:
    points = []
    for point in polygon:
        if isinstance(point, dict):
            x = point.get("x")
            y = point.get("y")
        elif isinstance(point, (list, tuple)) and len(point) == 2:
            x, y = point
        else:
            continue
        try:
            points.append((float(x), float(y)))
        except (TypeError, ValueError):
            continue
    if len(points) < 3:
        return None
    xs = [min(max(point[0], 0.0), 1.0) for point in points]
    ys = [min(max(point[1], 0.0), 1.0) for point in points]
    if max(xs) <= min(xs) or max(ys) <= min(ys):
        return None
    return {"x1": min(xs), "y1": min(ys), "x2": max(xs), "y2": max(ys)}


def _is_full_span_like_bbox(bbox: dict[str, Any]) -> bool:
    try:
        x1 = float(bbox["x1"])
        y1 = float(bbox["y1"])
        x2 = float(bbox["x2"])
        y2 = float(bbox["y2"])
    except (KeyError, TypeError, ValueError):
        return False
    width = max(0.0, x2 - x1)
    height = max(0.0, y2 - y1)
    return width >= 0.92 or height >= 0.92
