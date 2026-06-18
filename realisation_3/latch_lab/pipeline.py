from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import ImageOps

from .config import DEFAULT_INPUTS, STRATEGY_LADDER, InputSpec, RunConfig, StrategySpec
from .image_utils import (
    crop_by_bbox,
    diff_image,
    diff_metrics,
    flatten_transparency,
    fit_max_side,
    fit_to_size,
    jsonable,
    load_image,
    make_debug_sheet,
    save_image,
)
from .openrouter_client import OpenRouterClient, parse_json_object
from .prompts import (
    build_analysis_prompt,
    build_generation_prompt,
    build_repair_feedback,
    build_validation_prompt,
)


def run_lab(
    *,
    client: OpenRouterClient,
    config: RunConfig,
    selected_inputs: set[str],
    selected_strategies: set[str],
) -> Path:
    run_root = make_run_root(config.output_dir)
    run_root.mkdir(parents=True, exist_ok=False)
    references = prepare_references(config, run_root / "00_references")

    summary: dict[str, Any] = {
        "created_at": datetime.now().astimezone().isoformat(),
        "purpose": "realisation_3 latch strategy ladder",
        "config": config,
        "references": references,
        "records": [],
    }
    for input_spec in DEFAULT_INPUTS:
        if selected_inputs and input_spec.name not in selected_inputs:
            continue
        input_path = config.input_dir / input_spec.name
        if not input_path.exists():
            continue
        record = run_one_input(
            client=client,
            config=config,
            input_spec=input_spec,
            input_path=input_path,
            run_root=run_root,
            references=references,
            selected_strategies=selected_strategies,
        )
        summary["records"].append(record)
        write_json(run_root / "summary.partial.json", summary)

    write_json(run_root / "summary.json", summary)
    make_top_sheet(run_root, summary)
    return run_root


def run_one_input(
    *,
    client: OpenRouterClient,
    config: RunConfig,
    input_spec: InputSpec,
    input_path: Path,
    run_root: Path,
    references: dict[str, Path],
    selected_strategies: set[str],
) -> dict[str, Any]:
    input_root = run_root / input_spec.name.removesuffix(".png")
    input_root.mkdir(parents=True, exist_ok=True)

    original = load_image(input_path)
    preprocessed = flatten_transparency(fit_max_side(original, config.max_side))
    mirrored = ImageOps.mirror(preprocessed)
    crop = crop_by_bbox(mirrored, input_spec.latch_bbox, expand=0.055)
    assets = {
        "original": save_image(original, input_root / "00_original.png"),
        "preprocessed": save_image(preprocessed, input_root / "00_preprocessed_white_bg.png"),
        "mirrored": save_image(mirrored, input_root / "01_mirrored.png"),
        "mirrored_latch_crop": save_image(crop, input_root / "02_mirrored_latch_crop.png"),
    }

    strategy_records = []
    for strategy in STRATEGY_LADDER:
        if selected_strategies and strategy.name not in selected_strategies and "all" not in selected_strategies:
            continue
        strategy_record = run_strategy(
            client=client,
            config=config,
            input_spec=input_spec,
            strategy=strategy,
            input_root=input_root,
            assets=assets,
            references=references,
            mirrored=mirrored,
        )
        strategy_records.append(strategy_record)

    input_record = {
        "input": input_path,
        "input_spec": input_spec,
        "assets": assets,
        "strategies": strategy_records,
    }
    write_json(input_root / "metadata.json", input_record)
    make_input_sheet(input_root, input_record)
    return input_record


def run_strategy(
    *,
    client: OpenRouterClient,
    config: RunConfig,
    input_spec: InputSpec,
    strategy: StrategySpec,
    input_root: Path,
    assets: dict[str, Path],
    references: dict[str, Path],
    mirrored,
) -> dict[str, Any]:
    strategy_root = input_root / strategy.name
    strategy_root.mkdir(parents=True, exist_ok=True)

    target_spec: str | None = None
    if strategy.needs_analysis:
        analysis_root = strategy_root / "00_analysis"
        analysis_root.mkdir(parents=True, exist_ok=True)
        analysis_prompt = build_analysis_prompt(input_spec)
        (analysis_root / "analysis_prompt.txt").write_text(analysis_prompt, encoding="utf-8")
        result = client.complete_text_with_images(
            model=config.analysis_model,
            prompt=analysis_prompt,
            image_paths=[
                assets["mirrored"],
                assets["mirrored_latch_crop"],
                references["input0_full"],
                references["output0_full"],
                references["output0_latch_crop"],
            ],
        )
        write_json(analysis_root / "raw_response.json", result["raw"])
        (analysis_root / "target_latch_spec.txt").write_text(result["text"], encoding="utf-8")
        target_spec = result["text"]

    attempts = []
    repair_feedback: str | None = None
    max_attempts = max(
        1,
        strategy.attempts if not strategy.use_previous_candidate_base else config.critique_attempts,
    )
    previous_candidate_path: Path | None = None
    for attempt_index in range(max_attempts):
        attempt_root = strategy_root / f"attempt_{attempt_index:02d}"
        attempt_root.mkdir(parents=True, exist_ok=True)
        generation_prompt = build_generation_prompt(
            strategy=strategy,
            input_spec=input_spec,
            target_spec=target_spec,
            repair_feedback=repair_feedback,
        )
        (attempt_root / "generation_prompt.txt").write_text(generation_prompt, encoding="utf-8")
        base_image = (
            previous_candidate_path
            if strategy.use_previous_candidate_base and previous_candidate_path is not None
            else assets["mirrored"]
        )
        reference_paths, captions = reference_paths_for_strategy(strategy, assets, references)
        if previous_candidate_path is not None and strategy.use_previous_candidate_base:
            reference_paths = [assets["mirrored"], *reference_paths]
            captions = [
                "Original mirrored baseline. Use it to preserve what the previous candidate should not have changed.",
                *captions,
            ]
        try:
            result = client.generate_image(
                model=config.image_model,
                prompt=generation_prompt,
                base_image_path=base_image,
                reference_image_paths=reference_paths,
                reference_captions=captions,
                image_size=config.image_size,
                image_aspect_ratio=config.image_aspect_ratio,
                seed=1000 + attempt_index,
            )
        except Exception as exc:
            record = {"attempt": attempt_index, "error": f"{type(exc).__name__}: {exc}"}
            write_json(attempt_root / "metadata.json", record)
            attempts.append(record)
            break

        write_json(attempt_root / "raw_response.json", result["raw"])
        if not result["images"]:
            record = {"attempt": attempt_index, "error": "No image output returned.", "text": result["text"]}
            write_json(attempt_root / "metadata.json", record)
            attempts.append(record)
            break

        candidate = fit_to_size(result["images"][0], mirrored.size)
        candidate_path = save_image(candidate, attempt_root / "candidate_00.png")
        candidate_crop = crop_by_bbox(candidate, input_spec.latch_bbox, expand=0.055)
        candidate_crop_path = save_image(candidate_crop, attempt_root / "candidate_latch_crop.png")
        diff = diff_image(mirrored, candidate)
        diff_path = save_image(diff, attempt_root / "diff_from_mirror.png")
        metrics = diff_metrics(mirrored, candidate)
        debug_path = save_image(
            make_debug_sheet(
                [
                    ("mirrored baseline", load_image(assets["mirrored"])),
                    ("base image sent", load_image(base_image)),
                    ("candidate", candidate),
                    ("baseline crop", load_image(assets["mirrored_latch_crop"])),
                    ("candidate crop", candidate_crop),
                    ("diff", diff),
                ],
                columns=3,
            ),
            attempt_root / "debug_sheet.png",
        )

        validation = None
        if config.validate:
            validation = validate_candidate(
                client=client,
                config=config,
                input_spec=input_spec,
                strategy=strategy,
                target_spec=target_spec,
                assets=assets,
                references=references,
                candidate_path=candidate_path,
                candidate_crop_path=candidate_crop_path,
                metrics=metrics,
                attempt_root=attempt_root,
                attempt_index=attempt_index,
            )
            repair_feedback = build_repair_feedback(validation["parsed"], metrics)

        record = {
            "attempt": attempt_index,
            "candidate": candidate_path,
            "candidate_latch_crop": candidate_crop_path,
            "diff": diff_path,
            "debug_sheet": debug_path,
            "metrics": metrics,
            "text": result["text"],
            "image_source_count": len(result["image_sources"]),
            "validation": validation["parsed"] if validation else None,
        }
        write_json(attempt_root / "metadata.json", record)
        attempts.append(record)
        previous_candidate_path = candidate_path
        if validation and validation["parsed"].get("passed") is True:
            break

    selected_attempt = best_attempt_index(attempts)
    selected = attempts[selected_attempt] if selected_attempt is not None else {}
    record = {
        "strategy": strategy,
        "target_spec": strategy_root / "00_analysis" / "target_latch_spec.txt" if target_spec else None,
        "selected_attempt": selected_attempt,
        "selected_candidate": selected.get("candidate"),
        "selected_crop": selected.get("candidate_latch_crop"),
        "attempts": attempts,
    }
    write_json(strategy_root / "metadata.json", record)
    make_strategy_sheet(strategy_root, attempts)
    return record


def validate_candidate(
    *,
    client: OpenRouterClient,
    config: RunConfig,
    input_spec: InputSpec,
    strategy: StrategySpec,
    target_spec: str | None,
    assets: dict[str, Path],
    references: dict[str, Path],
    candidate_path: Path,
    candidate_crop_path: Path,
    metrics: dict[str, float],
    attempt_root: Path,
    attempt_index: int,
) -> dict[str, Any]:
    prompt = build_validation_prompt(
        input_spec=input_spec,
        strategy=strategy,
        target_spec=target_spec,
        metrics=metrics,
        attempt=attempt_index,
    )
    (attempt_root / "validation_prompt.txt").write_text(prompt, encoding="utf-8")
    try:
        result = client.complete_text_with_images(
            model=config.analysis_model,
            prompt=prompt,
            image_paths=[
                assets["mirrored"],
                candidate_path,
                assets["mirrored_latch_crop"],
                candidate_crop_path,
                references["output0_full"],
                references["output0_latch_crop"],
            ],
            json_response=True,
        )
        write_json(attempt_root / "validation.raw_response.json", result["raw"])
        parsed = parse_json_object(result["text"])
    except Exception as exc:
        parsed = {
            "passed": False,
            "blocking_issues": [f"Validation failed: {type(exc).__name__}: {exc}"],
            "repair_prompt": "Validation failed. Preserve the full product and improve only the latch geometry.",
        }
        result = {"raw": None, "text": ""}
    if not parsed:
        parsed = {
            "passed": False,
            "blocking_issues": ["Validator did not return parseable JSON."],
            "repair_prompt": result["text"][:1200],
            "raw_text": result["text"],
        }
    write_json(attempt_root / "validation.json", parsed)
    return {"parsed": parsed, "raw": result["raw"]}


def reference_paths_for_strategy(
    strategy: StrategySpec,
    assets: dict[str, Path],
    references: dict[str, Path],
) -> tuple[list[Path], list[str]]:
    if strategy.reference_set == "none":
        return [], []
    if strategy.reference_set == "output_full":
        return (
            [references["output0_full"]],
            [
                "Image 2: full output_0 after-reference. Use only for latch-side logic and material realism, not composition copying.",
            ],
        )
    if strategy.reference_set == "output_full_crop":
        return (
            [references["output0_full"], references["output0_latch_crop"]],
            [
                "Image 2: full output_0 after-reference. Use only for latch-side logic and realism.",
                "Image 3: tight output_0 latch crop. Use only for latch family, root cutouts, contour, material, and shading.",
            ],
        )
    if strategy.reference_set == "before_after_full":
        return (
            [references["input0_full"], references["output0_full"]],
            [
                "Image 2: full input_0 before-reference. Use as the before side of the example transformation.",
                "Image 3: full output_0 after-reference. Use as the after side of the example transformation.",
            ],
        )
    if strategy.reference_set == "before_after_crop":
        return (
            [references["input0_full"], references["output0_full"], references["output0_latch_crop"]],
            [
                "Image 2: full input_0 before-reference. Use as the before side of the example transformation.",
                "Image 3: full output_0 after-reference. Use as the after side of the example transformation.",
                "Image 4: tight output_0 latch crop. Use for latch family, root cutouts, contour, material, and shading.",
            ],
        )
    return [], []


def prepare_references(config: RunConfig, output_dir: Path) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    reference_input = fit_max_side(load_image(config.reference_input), config.max_side)
    reference_output = fit_max_side(load_image(config.reference_output), config.max_side)
    latch_crop = crop_by_bbox(reference_output, config.reference_latch_bbox, expand=0.035)
    references = {
        "input0_full": save_image(reference_input, output_dir / "input0_full.png"),
        "output0_full": save_image(reference_output, output_dir / "output0_full.png"),
        "output0_latch_crop": save_image(latch_crop, output_dir / "output0_latch_crop.png"),
    }
    write_json(output_dir / "metadata.json", references)
    return references


def best_attempt_index(attempts: list[dict[str, Any]]) -> int | None:
    if not attempts:
        return None
    best_index = None
    best_score = -1.0
    for index, attempt in enumerate(attempts):
        if "candidate" not in attempt:
            continue
        score = 0.0
        validation = attempt.get("validation")
        if isinstance(validation, dict):
            scores = validation.get("scores")
            if isinstance(scores, dict):
                for key in ["global_composition", "latch_geometry", "latch_orientation", "material_lighting"]:
                    try:
                        score += float(scores.get(key, 0))
                    except (TypeError, ValueError):
                        pass
        else:
            score = 1.0
        if score >= best_score:
            best_index = index
            best_score = score
    return best_index


def make_strategy_sheet(strategy_root: Path, attempts: list[dict[str, Any]]) -> None:
    items = []
    for attempt in attempts:
        crop_path = attempt.get("candidate_latch_crop")
        candidate_path = attempt.get("candidate")
        if crop_path:
            items.append((f"attempt {attempt['attempt']} crop", load_image(Path(str(crop_path)))))
        if candidate_path:
            items.append((f"attempt {attempt['attempt']} full", load_image(Path(str(candidate_path)))))
    if items:
        save_image(make_debug_sheet(items, columns=2), strategy_root / "attempts_sheet.png")


def make_input_sheet(input_root: Path, input_record: dict[str, Any]) -> None:
    items = [
        ("mirrored crop", load_image(Path(str(input_record["assets"]["mirrored_latch_crop"])))),
    ]
    for strategy in input_record["strategies"]:
        crop = strategy.get("selected_crop")
        if crop:
            strategy_spec = strategy.get("strategy")
            strategy_name = getattr(strategy_spec, "name", str(strategy_spec))
            items.append((strategy_name, load_image(Path(str(crop)))))
    save_image(make_debug_sheet(items, columns=3), input_root / "strategy_crop_sheet.png")


def make_top_sheet(run_root: Path, summary: dict[str, Any]) -> None:
    items = []
    for record in summary["records"]:
        input_name = Path(str(record["input"])).stem
        items.append((f"{input_name} mirrored", load_image(Path(str(record["assets"]["mirrored_latch_crop"])))))
        for strategy in record["strategies"]:
            crop = strategy.get("selected_crop")
            if crop:
                strategy_spec = strategy.get("strategy")
                strategy_name = getattr(strategy_spec, "name", str(strategy_spec))
                items.append((f"{input_name} {strategy_name}", load_image(Path(str(crop)))))
    if items:
        save_image(make_debug_sheet(items, columns=3), run_root / "all_latch_crops.png")


def make_run_root(output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    numeric = [int(path.name) for path in output_dir.iterdir() if path.is_dir() and path.name.isdigit()]
    return output_dir / str(max(numeric, default=0) + 1)


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(jsonable(payload), indent=2, ensure_ascii=False), encoding="utf-8")
