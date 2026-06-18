from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any


try:
    import yaml
except ImportError:  # pragma: no cover - optional dependency fallback
    yaml = None


@dataclass(frozen=True)
class OpenRouterConfig:
    api_key: str | None
    vlm_model: str
    image_model: str
    timeout_seconds: int
    max_retries: int
    site_url: str
    app_name: str


@dataclass(frozen=True)
class MaskConfig:
    dilation_px: int
    feather_px: int


@dataclass(frozen=True)
class ProposalConfig:
    min_confidence: float
    min_area_ratio: float
    max_area_ratio: float
    max_regions: int
    min_side_px: int
    max_duplicate_iou: float
    full_span_threshold: float
    allow_text_regions: bool


@dataclass(frozen=True)
class EditConfig:
    mode: str
    crop_padding_px: int
    use_original_reference_crop: bool
    shape_reference_image_path: Path | None
    shape_reference_bbox: tuple[float, float, float, float] | None
    shape_reference_padding_px: int


@dataclass(frozen=True)
class RepairConfig:
    strategy: str
    min_geometry_confidence: float
    save_bad_baseline_candidate: bool


@dataclass(frozen=True)
class ValidationConfig:
    max_outside_mask_mean_abs_diff: float
    max_outside_mask_changed_ratio: float


@dataclass(frozen=True)
class AppConfig:
    runs_dir: Path
    max_image_side: int
    candidates: int
    dry_run: bool
    openrouter: OpenRouterConfig
    mask: MaskConfig
    proposal: ProposalConfig
    edit: EditConfig
    repair: RepairConfig
    validation: ValidationConfig


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _load_yaml(path: Path | None) -> dict[str, Any]:
    if path is None or not path.exists():
        return {}
    if yaml is None:
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Config file must contain a mapping: {path}")
    return data


def _nested(data: dict[str, Any], key: str, default: Any = None) -> Any:
    current: Any = data
    for part in key.split("."):
        if not isinstance(current, dict) or part not in current:
            return default
        current = current[part]
    return current


def load_config(config_path: Path | None = None, env_path: Path | None = None) -> AppConfig:
    if env_path is not None:
        load_dotenv(env_path)

    raw = _load_yaml(config_path)
    runs_dir = Path(str(raw.get("runs_dir", "runs")))

    openrouter = OpenRouterConfig(
        api_key=os.getenv("OPENROUTER_API_KEY") or None,
        vlm_model=os.getenv(
            "OPENROUTER_VLM_MODEL",
            str(_nested(raw, "openrouter.vlm_model", "google/gemini-3.1-pro-preview")),
        ),
        image_model=os.getenv(
            "OPENROUTER_IMAGE_MODEL",
            str(_nested(raw, "openrouter.image_model", "google/gemini-3-pro-image-preview")),
        ),
        timeout_seconds=int(
            os.getenv(
                "OPENROUTER_TIMEOUT_SECONDS",
                str(_nested(raw, "openrouter.timeout_seconds", 120)),
            )
        ),
        max_retries=max(
            0,
            int(
                os.getenv(
                    "OPENROUTER_MAX_RETRIES",
                    str(_nested(raw, "openrouter.max_retries", 2)),
                )
            ),
        ),
        site_url=os.getenv(
            "OPENROUTER_SITE_URL",
            str(_nested(raw, "openrouter.site_url", "http://localhost")),
        ),
        app_name=os.getenv(
            "OPENROUTER_APP_NAME",
            str(_nested(raw, "openrouter.app_name", "semantic-repair-tool")),
        ),
    )

    return AppConfig(
        runs_dir=runs_dir,
        max_image_side=int(raw.get("max_image_side", 1536)),
        candidates=max(1, int(raw.get("candidates", 1))),
        dry_run=bool(raw.get("dry_run", False)),
        openrouter=openrouter,
        mask=MaskConfig(
            dilation_px=int(_nested(raw, "mask.dilation_px", 16)),
            feather_px=int(_nested(raw, "mask.feather_px", 10)),
        ),
        proposal=ProposalConfig(
            min_confidence=float(_nested(raw, "proposal.min_confidence", 0.1)),
            min_area_ratio=float(_nested(raw, "proposal.min_area_ratio", 0.00002)),
            max_area_ratio=float(_nested(raw, "proposal.max_area_ratio", 0.12)),
            max_regions=int(_nested(raw, "proposal.max_regions", 4)),
            min_side_px=int(_nested(raw, "proposal.min_side_px", 4)),
            max_duplicate_iou=float(_nested(raw, "proposal.max_duplicate_iou", 0.85)),
            full_span_threshold=float(_nested(raw, "proposal.full_span_threshold", 0.92)),
            allow_text_regions=bool(_nested(raw, "proposal.allow_text_regions", False)),
        ),
        edit=EditConfig(
            mode=str(_nested(raw, "edit.mode", "crop_local")),
            crop_padding_px=int(_nested(raw, "edit.crop_padding_px", 64)),
            use_original_reference_crop=bool(_nested(raw, "edit.use_original_reference_crop", True)),
            shape_reference_image_path=_optional_path(
                _nested(raw, "edit.shape_reference_image_path", None),
                config_path,
            ),
            shape_reference_bbox=_optional_bbox(_nested(raw, "edit.shape_reference_bbox", None)),
            shape_reference_padding_px=int(_nested(raw, "edit.shape_reference_padding_px", 24)),
        ),
        repair=RepairConfig(
            strategy=str(_nested(raw, "repair.strategy", "hybrid_latch_edit")),
            min_geometry_confidence=float(_nested(raw, "repair.min_geometry_confidence", 0.45)),
            save_bad_baseline_candidate=bool(
                _nested(raw, "repair.save_bad_baseline_candidate", True)
            ),
        ),
        validation=ValidationConfig(
            max_outside_mask_mean_abs_diff=float(
                _nested(raw, "validation.max_outside_mask_mean_abs_diff", 1.0)
            ),
            max_outside_mask_changed_ratio=float(
                _nested(raw, "validation.max_outside_mask_changed_ratio", 0.002)
            ),
        ),
    )


def _optional_path(value: Any, config_path: Path | None) -> Path | None:
    if value is None or str(value).strip() == "":
        return None
    path = Path(str(value))
    if path.is_absolute() or config_path is None:
        return path
    return (config_path.parent / path).resolve()


def _optional_bbox(value: Any) -> tuple[float, float, float, float] | None:
    if value is None or value == "":
        return None
    if isinstance(value, str):
        parts = [part.strip() for part in value.split(",")]
    elif isinstance(value, (list, tuple)):
        parts = list(value)
    else:
        raise ValueError("Optional bbox must be a comma-separated string or a 4-item list.")
    if len(parts) != 4:
        raise ValueError("Optional bbox must contain exactly four normalized values.")
    bbox = tuple(float(part) for part in parts)
    if any(number < 0.0 or number > 1.0 for number in bbox):
        raise ValueError("Optional bbox values must be normalized to [0, 1].")
    x1, y1, x2, y2 = bbox
    if x2 <= x1 or y2 <= y1:
        raise ValueError("Optional bbox must have x2 > x1 and y2 > y1.")
    return (x1, y1, x2, y2)
