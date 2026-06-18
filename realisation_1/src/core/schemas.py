from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from pathlib import Path
from typing import Any, Protocol


JsonDict = dict[str, Any]


def to_jsonable(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if is_dataclass(value):
        return to_jsonable(asdict(value))
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(item) for item in value]
    return value


@dataclass(frozen=True)
class BBox:
    x1: float
    y1: float
    x2: float
    y2: float

    @classmethod
    def from_mapping(cls, data: JsonDict | list[Any] | tuple[Any, ...]) -> "BBox":
        if isinstance(data, (list, tuple)) and len(data) == 4:
            return cls._from_values(float(data[0]), float(data[1]), float(data[2]), float(data[3]))
        if not isinstance(data, dict):
            raise ValueError("BBox must be a mapping or a 4-item list.")
        return cls._from_values(
            float(data["x1"]),
            float(data["y1"]),
            float(data["x2"]),
            float(data["y2"]),
        )

    @classmethod
    def _from_values(cls, x1: float, y1: float, x2: float, y2: float) -> "BBox":
        values = (x1, y1, x2, y2)
        if any(value < -0.001 or value > 1.001 for value in values):
            raise ValueError("BBox coordinates must be normalized values in [0, 1].")
        return cls(x1=x1, y1=y1, x2=x2, y2=y2).clamped()

    def clamped(self) -> "BBox":
        x1 = min(max(self.x1, 0.0), 1.0)
        y1 = min(max(self.y1, 0.0), 1.0)
        x2 = min(max(self.x2, 0.0), 1.0)
        y2 = min(max(self.y2, 0.0), 1.0)
        if x2 < x1:
            x1, x2 = x2, x1
        if y2 < y1:
            y1, y2 = y2, y1
        return BBox(x1=x1, y1=y1, x2=x2, y2=y2)

    def to_pixels(self, width: int, height: int, padding: int = 0) -> tuple[int, int, int, int]:
        box = self.clamped()
        x1 = int(round(box.x1 * width)) - padding
        y1 = int(round(box.y1 * height)) - padding
        x2 = int(round(box.x2 * width)) + padding
        y2 = int(round(box.y2 * height)) + padding
        return (
            max(0, min(width, x1)),
            max(0, min(height, y1)),
            max(0, min(width, x2)),
            max(0, min(height, y2)),
        )

    def is_empty(self) -> bool:
        box = self.clamped()
        return box.x2 <= box.x1 or box.y2 <= box.y1

    def width(self) -> float:
        box = self.clamped()
        return max(0.0, box.x2 - box.x1)

    def height(self) -> float:
        box = self.clamped()
        return max(0.0, box.y2 - box.y1)

    def area(self) -> float:
        return self.width() * self.height()

    def iou(self, other: "BBox") -> float:
        left = max(self.x1, other.x1)
        top = max(self.y1, other.y1)
        right = min(self.x2, other.x2)
        bottom = min(self.y2, other.y2)
        intersection = max(0.0, right - left) * max(0.0, bottom - top)
        union = self.area() + other.area() - intersection
        if union <= 0.0:
            return 0.0
        return intersection / union


@dataclass(frozen=True)
class ImageTask:
    input_path: Path
    task_type: str
    domain: str
    output_root: Path
    config_path: Path | None = None
    run_id: str | None = None
    candidates: int = 1
    dry_run: bool = False


@dataclass(frozen=True)
class TransformSpec:
    operation: str
    metadata: JsonDict = field(default_factory=dict)


@dataclass(frozen=True)
class RegionProposal:
    id: str
    label: str
    bbox: BBox
    reason: str
    confidence: float
    source: str
    edit_instruction: str | None = None
    polygon: list[tuple[float, float]] | None = None

    @classmethod
    def from_mapping(cls, data: JsonDict, index: int) -> "RegionProposal":
        bbox_data = data.get("bbox") or data.get("box")
        return cls(
            id=str(data.get("id") or f"region_{index:02d}"),
            label=str(data.get("label") or data.get("name") or "unknown"),
            bbox=BBox.from_mapping(bbox_data),
            reason=str(data.get("reason") or ""),
            confidence=float(data.get("confidence", 0.0)),
            source=str(data.get("source") or "vlm"),
            edit_instruction=data.get("edit_instruction"),
            polygon=_parse_polygon(data.get("polygon")),
        )


def _parse_polygon(value: Any) -> list[tuple[float, float]] | None:
    if not isinstance(value, list) or len(value) < 3:
        return None
    points: list[tuple[float, float]] = []
    for item in value:
        if isinstance(item, dict):
            x = float(item["x"])
            y = float(item["y"])
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            x = float(item[0])
            y = float(item[1])
        else:
            return None
        if x < -0.001 or x > 1.001 or y < -0.001 or y > 1.001:
            return None
        points.append((min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)))
    return points


@dataclass(frozen=True)
class MaskSpec:
    path: Path
    overlay_path: Path
    source_region_ids: list[str]
    dilation_px: int
    feather_px: int


@dataclass(frozen=True)
class EditRequest:
    image_path: Path
    mask_path: Path | None
    prompt: str
    model_id: str
    provider: str = "openrouter"
    metadata: JsonDict = field(default_factory=dict)


@dataclass(frozen=True)
class Candidate:
    id: str
    image_path: Path
    metadata: JsonDict = field(default_factory=dict)
    score: float | None = None


@dataclass(frozen=True)
class ValidationResult:
    passed: bool
    checklist: JsonDict
    notes: str
    metrics: JsonDict = field(default_factory=dict)
    raw_response_path: Path | None = None


@dataclass(frozen=True)
class Artifact:
    stage: str
    module: str
    path: Path
    kind: str
    metadata: JsonDict = field(default_factory=dict)


@dataclass
class PipelineContext:
    task: ImageTask
    config: Any
    domain: Any
    artifacts: Any
    logger: Any
    data: JsonDict = field(default_factory=dict)


class PipelineStage(Protocol):
    name: str

    def run(self, context: PipelineContext) -> None:
        ...
