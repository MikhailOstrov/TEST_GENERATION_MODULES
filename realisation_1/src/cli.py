from __future__ import annotations

import argparse
import json
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from src.core.config import load_config
from src.core.schemas import ImageTask, to_jsonable
from src.domains.door_handle import get_domain
from src.tasks.reverse_side import build_reverse_side_pipeline

SRC_ROOT = Path(__file__).resolve().parent
REALISATION_ROOT = SRC_ROOT.parent
PROJECT_ROOT = REALISATION_ROOT.parent


def main() -> None:
    parser = argparse.ArgumentParser(description="Semantic image repair pipeline.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    reverse = subparsers.add_parser("reverse-side", help="Mirror image and repair wrong regions.")
    reverse.add_argument("--input", required=True, type=Path, help="Input image path.")
    _add_common_run_args(reverse)

    batch = subparsers.add_parser(
        "reverse-side-batch",
        help="Run reverse-side pipeline for multiple inputs and write a batch summary.",
    )
    batch.add_argument("--inputs", required=True, nargs="+", type=Path, help="Input image paths.")
    _add_common_run_args(batch)

    args = parser.parse_args()
    if args.command == "reverse-side":
        run_reverse_side(args)
    elif args.command == "reverse-side-batch":
        run_reverse_side_batch(args)


def run_reverse_side(args: argparse.Namespace) -> None:
    config = _load_runtime_config(args)
    domain = get_domain(args.domain)
    input_path = args.input.resolve()
    output_root = _resolve_output_root(config.runs_dir)

    task = ImageTask(
        input_path=input_path,
        task_type="reverse_side",
        domain=domain.name,
        output_root=output_root,
        config_path=args.config,
        candidates=config.candidates,
        dry_run=config.dry_run,
    )
    pipeline = build_reverse_side_pipeline(config=config, domain=domain)
    context = pipeline.run(task)
    print(f"Run directory: {context.artifacts.run_root}")
    print(f"Final image: {context.data.get('final_image_path')}")
    if context.data.get("rejected_image_path") is not None:
        print(f"Rejected image: {context.data.get('rejected_image_path')}")


def run_reverse_side_batch(args: argparse.Namespace) -> None:
    config = _load_runtime_config(args)
    domain = get_domain(args.domain)
    output_root = _resolve_output_root(config.runs_dir)
    batch_root = output_root / f"batch_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    batch_root.mkdir(parents=True, exist_ok=False)

    pipeline = build_reverse_side_pipeline(config=config, domain=domain)
    records: list[dict[str, object]] = []
    for input_arg in args.inputs:
        input_path = input_arg.resolve()
        task = ImageTask(
            input_path=input_path,
            task_type="reverse_side",
            domain=domain.name,
            output_root=output_root,
            config_path=args.config,
            candidates=config.candidates,
            dry_run=config.dry_run,
        )
        context = pipeline.run(task)
        records.append(
            {
                "input_path": input_path,
                "run_root": context.artifacts.run_root,
                "selected_candidate_id": context.data.get("selected_candidate_id"),
                "selected_candidate_passed": context.data.get("selected_candidate_passed"),
                "final_image": context.data.get("final_image_path"),
                "rejected_image": context.data.get("rejected_image_path"),
                "validation_summary": context.data.get("validation_summary"),
            }
        )
        print(
            "Completed "
            f"{input_path.name}: {context.artifacts.run_root} "
            f"passed={context.data.get('selected_candidate_passed')}"
        )

    summary = {
        "created_at": datetime.now().astimezone().isoformat(),
        "domain": domain.name,
        "dry_run": config.dry_run,
        "candidate_count": config.candidates,
        "input_count": len(args.inputs),
        "records": records,
    }
    summary_path = batch_root / "summary.json"
    summary_path.write_text(
        json.dumps(to_jsonable(summary), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Batch summary: {summary_path}")


def _add_common_run_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--domain", default="door_handle", help="Domain profile name.")
    parser.add_argument("--config", default=REALISATION_ROOT / "configs" / "default.yaml", type=Path)
    parser.add_argument("--env", default=PROJECT_ROOT / ".env", type=Path)
    parser.add_argument("--output-root", default=None, type=Path)
    parser.add_argument("--candidates", default=None, type=int)
    parser.add_argument("--max-side", default=None, type=int)
    parser.add_argument(
        "--shape-reference-image",
        default=None,
        type=Path,
        help="Optional image that contains the correct target shape, used only as a shape reference.",
    )
    parser.add_argument(
        "--shape-reference-bbox",
        default=None,
        help="Optional normalized bbox for the target shape: x1,y1,x2,y2.",
    )
    parser.add_argument(
        "--shape-reference-padding",
        default=None,
        type=int,
        help="Pixel padding around the shape reference bbox.",
    )
    parser.add_argument("--dry-run", action="store_true")


def _load_runtime_config(args: argparse.Namespace):
    config = load_config(config_path=args.config, env_path=args.env)
    if args.output_root is not None:
        config = replace(config, runs_dir=args.output_root)
    if args.candidates is not None:
        if args.candidates < 1:
            raise ValueError("--candidates must be >= 1.")
        config = replace(config, candidates=args.candidates)
    if args.max_side is not None:
        config = replace(config, max_image_side=args.max_side)
    if (
        args.shape_reference_image is not None
        or args.shape_reference_bbox is not None
        or args.shape_reference_padding is not None
    ):
        config = replace(
            config,
            edit=replace(
                config.edit,
                shape_reference_image_path=(
                    args.shape_reference_image.resolve()
                    if args.shape_reference_image is not None
                    else config.edit.shape_reference_image_path
                ),
                shape_reference_bbox=(
                    _parse_normalized_bbox(args.shape_reference_bbox)
                    if args.shape_reference_bbox is not None
                    else config.edit.shape_reference_bbox
                ),
                shape_reference_padding_px=(
                    args.shape_reference_padding
                    if args.shape_reference_padding is not None
                    else config.edit.shape_reference_padding_px
                ),
            ),
        )
    if args.dry_run:
        config = replace(config, dry_run=True)
    return config


def _resolve_output_root(path: Path) -> Path:
    return path if path.is_absolute() else Path.cwd() / path


def _parse_normalized_bbox(value: str) -> tuple[float, float, float, float]:
    parts = [part.strip() for part in value.split(",")]
    if len(parts) != 4:
        raise ValueError("--shape-reference-bbox must contain x1,y1,x2,y2.")
    x1, y1, x2, y2 = (float(part) for part in parts)
    if any(number < 0.0 or number > 1.0 for number in (x1, y1, x2, y2)):
        raise ValueError("--shape-reference-bbox values must be normalized to [0, 1].")
    if x2 <= x1 or y2 <= y1:
        raise ValueError("--shape-reference-bbox must have x2 > x1 and y2 > y1.")
    return (x1, y1, x2, y2)


if __name__ == "__main__":
    main()
