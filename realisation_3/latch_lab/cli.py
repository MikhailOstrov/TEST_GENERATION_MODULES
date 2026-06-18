from __future__ import annotations

import argparse
from pathlib import Path

from .config import RunConfig
from .openrouter_client import OpenRouterClient, env, load_env
from .pipeline import run_lab

PACKAGE_ROOT = Path(__file__).resolve().parent
REALISATION_ROOT = PACKAGE_ROOT.parent
PROJECT_ROOT = REALISATION_ROOT.parent
PHOTO_DIR = PROJECT_ROOT / "test_work" / "photos"


def main() -> None:
    load_env(PROJECT_ROOT / ".env")
    args = parse_args()

    api_key = env("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError(f"OPENROUTER_API_KEY is missing. Put it into {PROJECT_ROOT / '.env'}.")

    config = RunConfig(
        input_dir=args.input_dir.resolve(),
        output_dir=args.output_dir.resolve(),
        reference_input=args.reference_input.resolve(),
        reference_output=args.reference_output.resolve(),
        reference_latch_bbox=parse_bbox(args.reference_latch_bbox),
        analysis_model=args.analysis_model or env("OPENROUTER_ANALYSIS_MODEL", "google/gemini-3.1-pro-preview"),
        image_model=args.image_model or env("OPENROUTER_IMAGE_MODEL", "google/gemini-3-pro-image-preview"),
        max_side=args.max_side,
        image_size=args.image_size,
        image_aspect_ratio=args.image_aspect_ratio,
        validate=not args.no_validate,
        critique_attempts=args.critique_attempts,
        timeout_seconds=args.timeout_seconds,
    )
    client = OpenRouterClient(
        api_key,
        site_url=env("OPENROUTER_SITE_URL", "http://localhost"),
        app_name=env("OPENROUTER_APP_NAME", "door-latch-realisation-3"),
        timeout_seconds=config.timeout_seconds,
    )
    run_root = run_lab(
        client=client,
        config=config,
        selected_inputs=set(args.only_inputs or []),
        selected_strategies=set(args.strategies or ["all"]),
    )
    print(f"Run directory: {run_root}")
    print(f"Summary: {run_root / 'summary.json'}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Realisation 3 latch strategy lab.")
    parser.add_argument("--input-dir", default=PHOTO_DIR, type=Path)
    parser.add_argument("--output-dir", default=REALISATION_ROOT / "runs", type=Path)
    parser.add_argument("--reference-input", default=PHOTO_DIR / "input_0.png", type=Path)
    parser.add_argument("--reference-output", default=PHOTO_DIR / "output_0.png", type=Path)
    parser.add_argument("--reference-latch-bbox", default="0.74,0.47,0.86,0.66")
    parser.add_argument("--analysis-model", default=None)
    parser.add_argument("--image-model", default=None)
    parser.add_argument("--only-inputs", nargs="*", default=None)
    parser.add_argument("--strategies", nargs="*", default=["all"])
    parser.add_argument("--max-side", default=int(env("MAX_SIDE", "1024")), type=int)
    parser.add_argument("--image-size", default=env("IMAGE_SIZE", "1K"))
    parser.add_argument("--image-aspect-ratio", default=env("IMAGE_ASPECT_RATIO", "none"))
    parser.add_argument("--critique-attempts", default=2, type=int)
    parser.add_argument("--timeout-seconds", default=int(env("TIMEOUT_SECONDS", "300")), type=int)
    parser.add_argument("--no-validate", action="store_true")
    return parser.parse_args()


def parse_bbox(value: str) -> tuple[float, float, float, float]:
    parts = [float(part.strip()) for part in value.split(",")]
    if len(parts) != 4:
        raise ValueError("bbox must have x1,y1,x2,y2")
    return (parts[0], parts[1], parts[2], parts[3])


if __name__ == "__main__":
    main()
