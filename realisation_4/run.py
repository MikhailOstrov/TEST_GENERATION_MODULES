from __future__ import annotations

import argparse
import base64
import json
import os
import time
import urllib.error
import urllib.request
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageOps


OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent
PHOTO_DIR = PROJECT_ROOT / "test_work" / "photos"


def main() -> None:
    load_env(PROJECT_ROOT / ".env")
    args = parse_args()

    run_dir = next_run_dir(args.output_dir)

    original = load_image(args.input)
    white = flatten_transparency(original)
    resized = fit_max_side(white, args.max_side)
    mirrored = ImageOps.mirror(resized)

    original_path = save_image(original, run_dir / "00_input_original.png")
    white_path = save_image(resized, run_dir / "01_input_white_bg.png")
    mirrored_path = save_image(mirrored, run_dir / "02_input_mirrored.png")

    reference_paths = []
    if args.local_latch_ref:
        local_crop = crop_by_bbox(mirrored, args.local_latch_bbox, expand=args.local_latch_expand)
        reference_paths.append(save_image(local_crop, run_dir / "03_local_mirrored_latch_ref.png"))
    if args.output0_latch_ref:
        output0 = fit_max_side(flatten_transparency(load_image(args.output0_path)), args.max_side)
        output0_crop = crop_by_bbox(output0, args.output0_latch_bbox, expand=args.output0_latch_expand)
        reference_paths.append(save_image(output0_crop, run_dir / "03_output0_latch_ref.png"))
    reference_paths.extend(prepare_references(args.refs, run_dir, args.max_side, mirror_refs=args.mirror_refs))
    prompt = args.prompt.read_text(encoding="utf-8").strip()
    (run_dir / "prompt_used.md").write_text(prompt + "\n", encoding="utf-8")

    if args.prepare_only:
        debug_items = [
            ("original", original.convert("RGBA")),
            ("white resized", resized),
            ("mirrored base", mirrored),
        ]
        for index, ref_path in enumerate(reference_paths):
            debug_items.append((f"reference {index}", load_image(ref_path)))
        save_image(make_debug_sheet(debug_items), run_dir / "debug_sheet.png")
        write_metadata(
            run_dir=run_dir,
            args=args,
            mirrored_path=mirrored_path,
            reference_paths=reference_paths,
            outputs=[],
        )
        print(f"Prepared run saved: {run_dir}")
        print(f"Mirrored base: {mirrored_path}")
        return

    api_key = require_env("OPENROUTER_API_KEY")
    response = generate_image(
        api_key=api_key,
        model=args.model,
        prompt=prompt,
        base_image_path=mirrored_path,
        reference_paths=reference_paths,
        reference_role=args.reference_role,
        image_size=args.image_size,
        image_aspect_ratio=args.image_aspect_ratio,
        seed=args.seed,
        timeout_seconds=args.timeout_seconds,
    )

    write_json(run_dir / "raw_response.json", response["raw"])
    (run_dir / "response_text.txt").write_text(response["text"], encoding="utf-8")
    for index, image in enumerate(response["images"]):
        save_image(image, run_dir / f"result_{index:02d}.png")

    debug_items = [
        ("original", original.convert("RGBA")),
        ("white resized", resized),
        ("mirrored base", mirrored),
    ]
    for index, ref_path in enumerate(reference_paths):
        debug_items.append((f"reference {index}", load_image(ref_path)))
    for index, image in enumerate(response["images"]):
        debug_items.append((f"result {index}", image))
    save_image(make_debug_sheet(debug_items), run_dir / "debug_sheet.png")

    write_metadata(
        run_dir=run_dir,
        args=args,
        mirrored_path=mirrored_path,
        reference_paths=reference_paths,
        outputs=[run_dir / f"result_{index:02d}.png" for index in range(len(response["images"]))],
    )

    print(f"Run saved: {run_dir}")
    if response["images"]:
        print(f"Result: {run_dir / 'result_00.png'}")
    else:
        print("No image was returned. See raw_response.json and response_text.txt.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Mirror input_0 and send it to an OpenRouter image model with prompt.md.")
    parser.add_argument("--input", type=Path, default=PHOTO_DIR / "input_0.png")
    parser.add_argument("--prompt", type=Path, default=ROOT / "prompt.md")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "runs")
    parser.add_argument(
        "--ref",
        dest="refs",
        action="append",
        type=Path,
        default=None,
        help="Optional reference image. Can be passed multiple times. By default no references are sent.",
    )
    parser.add_argument("--model", default=env("OPENROUTER_IMAGE_MODEL", "google/gemini-3-pro-image-preview"))
    parser.add_argument("--image-size", default=env("IMAGE_SIZE", "1K"))
    parser.add_argument("--image-aspect-ratio", default=env("IMAGE_ASPECT_RATIO", "none"))
    parser.add_argument(
        "--reference-role",
        choices=["target", "before-after"],
        default=env("REFERENCE_ROLE", "target"),
        help="How to label optional references for the image model.",
    )
    parser.add_argument("--max-side", type=int, default=int(env("MAX_SIDE", "1024")))
    parser.add_argument("--timeout-seconds", type=int, default=int(env("TIMEOUT_SECONDS", "300")))
    parser.add_argument("--seed", type=int, default=int(env("SEED", "42")))
    parser.add_argument("--prepare-only", action="store_true", help="Prepare mirrored input/references without calling OpenRouter.")
    parser.add_argument(
        "--local-latch-ref",
        action="store_true",
        help="Send a local crop of the latch from the already mirrored base image as an extra reference image.",
    )
    parser.add_argument(
        "--local-latch-bbox",
        type=parse_bbox,
        default=parse_bbox(env("LOCAL_LATCH_BBOX", "0.816,0.502,0.908,0.642")),
        help="Normalized bbox x1,y1,x2,y2 on the mirrored image.",
    )
    parser.add_argument(
        "--local-latch-expand",
        type=float,
        default=float(env("LOCAL_LATCH_EXPAND", "0.055")),
        help="Normalized padding added around --local-latch-bbox.",
    )
    parser.add_argument(
        "--output0-latch-ref",
        action="store_true",
        help="Send a crop of output_0 latch as an extra target reference image.",
    )
    parser.add_argument(
        "--output0-path",
        type=Path,
        default=PHOTO_DIR / "output_0.png",
        help="Path to output_0 reference image.",
    )
    parser.add_argument(
        "--output0-latch-bbox",
        type=parse_bbox,
        default=parse_bbox(env("OUTPUT0_LATCH_BBOX", "0.74,0.47,0.86,0.66")),
        help="Normalized bbox x1,y1,x2,y2 for the latch in output_0.",
    )
    parser.add_argument(
        "--output0-latch-expand",
        type=float,
        default=float(env("OUTPUT0_LATCH_EXPAND", "0.035")),
        help="Normalized padding added around --output0-latch-bbox.",
    )
    parser.add_argument(
        "--keep-ref-orientation",
        dest="mirror_refs",
        action="store_false",
        help="Do not mirror reference images before sending them to the model.",
    )
    parser.set_defaults(mirror_refs=True)
    args = parser.parse_args()
    if args.refs is None:
        args.refs = []
    return args


def generate_image(
    *,
    api_key: str,
    model: str,
    prompt: str,
    base_image_path: Path,
    reference_paths: list[Path],
    reference_role: str,
    image_size: str,
    image_aspect_ratio: str,
    seed: int,
    timeout_seconds: int,
) -> dict[str, Any]:
    content: list[dict[str, Any]] = [
        {"type": "text", "text": "BASE IMAGE TO EDIT AND PRESERVE:"},
        image_content(base_image_path),
    ]
    if reference_paths and reference_role == "before-after":
        content.append(
            {
                "type": "text",
                "text": (
                    "BEFORE/AFTER EXAMPLE REFERENCES. Image 2 is the example before image. "
                    "Image 3 is the example after image. Learn only the local correction of the "
                    "small protruding latch/detail between them, then apply the same correction "
                    "to Image 1. Do not copy their global composition."
                ),
            },
        )
    elif reference_paths:
        content.append(
            {
                "type": "text",
                "text": (
                    "OPTIONAL TARGET REFERENCE IMAGE(S). Use only the small protruding detail "
                    "and its corrected visible side. Do not copy their global composition."
                ),
            },
        )
    for index, ref_path in enumerate(reference_paths):
        if reference_role == "before-after" and index == 0:
            label = "Reference 0: example BEFORE image. Use it only to understand the starting orientation of the small detail."
        elif reference_role == "before-after" and index == 1:
            label = "Reference 1: example AFTER image. Use it only to understand the corrected orientation/visible side of the small detail."
        else:
            label = (
                f"Reference {index}: use only for the small detail's desired side/orientation, "
                "shape language, material, and local surface behavior. Ignore full-image layout."
            )
        content.append(
            {
                "type": "text",
                "text": label,
            },
        )
        content.append(image_content(ref_path))
    content.append({"type": "text", "text": prompt})

    image_config: dict[str, Any] = {"image_size": image_size}
    if image_aspect_ratio.lower() not in {"", "none", "auto", "preserve"}:
        image_config["aspect_ratio"] = image_aspect_ratio

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "modalities": ["image", "text"],
        "image_config": image_config,
        "seed": seed,
    }

    raw = post_json(payload, api_key, timeout_seconds)
    sources = extract_image_sources(raw)
    return {
        "raw": raw,
        "text": extract_text(raw),
        "image_sources": sources,
        "images": [source_to_image(source, timeout_seconds) for source in sources],
    }


def prepare_references(refs: list[Path], run_dir: Path, max_side: int, *, mirror_refs: bool) -> list[Path]:
    prepared: list[Path] = []
    for index, ref in enumerate(refs):
        image = fit_max_side(flatten_transparency(load_image(ref)), max_side)
        if mirror_refs:
            image = ImageOps.mirror(image)
        suffix = "_mirrored" if mirror_refs else "_original_orientation"
        out = run_dir / f"03_reference_{index:02d}{suffix}{ref.suffix.lower() or '.png'}"
        save_image(image, out)
        prepared.append(out)
    return prepared


def write_metadata(
    *,
    run_dir: Path,
    args: argparse.Namespace,
    mirrored_path: Path,
    reference_paths: list[Path],
    outputs: list[Path],
) -> None:
    write_json(
        run_dir / "request_metadata.json",
        {
            "input": str(args.input),
            "prompt": str(args.prompt),
            "model": args.model,
            "image_size": args.image_size,
            "image_aspect_ratio": args.image_aspect_ratio,
            "reference_role": args.reference_role,
            "seed": args.seed,
            "max_side": args.max_side,
            "timeout_seconds": args.timeout_seconds,
            "prepare_only": bool(args.prepare_only),
            "mirror_refs": bool(args.mirror_refs),
            "local_latch_ref": bool(args.local_latch_ref),
            "local_latch_bbox": list(args.local_latch_bbox),
            "local_latch_expand": args.local_latch_expand,
            "output0_latch_ref": bool(args.output0_latch_ref),
            "output0_path": str(args.output0_path),
            "output0_latch_bbox": list(args.output0_latch_bbox),
            "output0_latch_expand": args.output0_latch_expand,
            "base_image": str(mirrored_path),
            "references": [str(path) for path in reference_paths],
            "outputs": [str(path) for path in outputs],
        },
    )


def next_run_dir(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    numbers = [int(path.name) for path in root.iterdir() if path.is_dir() and path.name.isdigit()]
    run_dir = root / str(max(numbers, default=0) + 1)
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_dir


def parse_bbox(value: str) -> tuple[float, float, float, float]:
    parts = [float(part.strip()) for part in value.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("bbox must have four values: x1,y1,x2,y2")
    x1, y1, x2, y2 = parts
    if not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1):
        raise argparse.ArgumentTypeError("bbox values must satisfy 0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1")
    return (x1, y1, x2, y2)


def crop_by_bbox(image: Image.Image, bbox: tuple[float, float, float, float], *, expand: float) -> Image.Image:
    x1, y1, x2, y2 = bbox
    expanded = (
        max(0.0, x1 - expand),
        max(0.0, y1 - expand),
        min(1.0, x2 + expand),
        min(1.0, y2 + expand),
    )
    width, height = image.size
    left = round(expanded[0] * width)
    top = round(expanded[1] * height)
    right = round(expanded[2] * width)
    bottom = round(expanded[3] * height)
    return image.crop((left, top, right, bottom))


def post_json(payload: dict[str, Any], api_key: str, timeout_seconds: int) -> dict[str, Any]:
    request = urllib.request.Request(
        OPENROUTER_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": env("OPENROUTER_SITE_URL", "http://localhost"),
            "X-Title": env("OPENROUTER_APP_NAME", "door-latch-realisation-4"),
        },
        method="POST",
    )
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            details = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"OpenRouter HTTP {exc.code}: {details}") from exc
        except Exception as exc:
            last_error = exc
            if attempt == 1:
                raise
            time.sleep(1.0)
    raise RuntimeError(f"OpenRouter request failed: {last_error}")


def image_content(path: Path) -> dict[str, Any]:
    return {
        "type": "image_url",
        "image_url": {"url": image_to_data_url(path)},
    }


def image_to_data_url(path: Path) -> str:
    suffix = path.suffix.lower().lstrip(".") or "png"
    mime = "jpeg" if suffix in {"jpg", "jpeg"} else suffix
    return f"data:image/{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def source_to_image(source: str, timeout_seconds: int) -> Image.Image:
    if source.startswith("data:image/"):
        payload = source.split(",", 1)[1]
        return Image.open(BytesIO(base64.b64decode(payload))).convert("RGBA")
    with urllib.request.urlopen(source, timeout=timeout_seconds) as response:
        return Image.open(BytesIO(response.read())).convert("RGBA")


def extract_image_sources(raw: dict[str, Any]) -> list[str]:
    found: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, str):
            if value.startswith("data:image/") or looks_like_image_url(value):
                found.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(raw)
    deduped: list[str] = []
    seen: set[str] = set()
    for item in found:
        if item not in seen:
            deduped.append(item)
            seen.add(item)
    return deduped


def looks_like_image_url(value: str) -> bool:
    lower = value.lower()
    return (lower.startswith("http://") or lower.startswith("https://")) and any(
        suffix in lower for suffix in [".png", ".jpg", ".jpeg", ".webp"]
    )


def extract_text(raw: dict[str, Any]) -> str:
    choices = raw.get("choices") or []
    if not choices:
        return ""
    message = choices[0].get("message") or {}
    content = message.get("content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            str(item.get("text") or "")
            for item in content
            if isinstance(item, dict) and item.get("type") == "text"
        )
    return ""


def load_image(path: Path) -> Image.Image:
    return ImageOps.exif_transpose(Image.open(path)).convert("RGBA")


def save_image(image: Image.Image, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


def flatten_transparency(image: Image.Image) -> Image.Image:
    working = image.convert("RGBA")
    if working.getextrema()[3] == (255, 255):
        return working
    canvas = Image.new("RGBA", working.size, (255, 255, 255, 255))
    canvas.alpha_composite(working)
    return canvas


def fit_max_side(image: Image.Image, max_side: int) -> Image.Image:
    working = image.convert("RGBA")
    side = max(working.size)
    if side <= max_side:
        return working
    scale = max_side / float(side)
    return working.resize(
        (round(working.width * scale), round(working.height * scale)),
        Image.Resampling.LANCZOS,
    )


def make_debug_sheet(items: list[tuple[str, Image.Image]]) -> Image.Image:
    thumb_size = (360, 320)
    columns = 3
    label_height = 30
    rows = (len(items) + columns - 1) // columns
    sheet = Image.new(
        "RGBA",
        (columns * thumb_size[0], rows * (thumb_size[1] + label_height)),
        (245, 245, 245, 255),
    )
    draw = ImageDraw.Draw(sheet)
    for index, (label, image) in enumerate(items):
        col = index % columns
        row = index // columns
        left = col * thumb_size[0]
        top = row * (thumb_size[1] + label_height)
        draw.rectangle((left, top, left + thumb_size[0], top + label_height), fill=(225, 225, 225, 255))
        draw.text((left + 8, top + 9), label[:55], fill=(20, 20, 20, 255))
        thumb = image.copy().convert("RGBA")
        thumb.thumbnail(thumb_size, Image.Resampling.LANCZOS)
        sheet.alpha_composite(
            thumb,
            (
                left + (thumb_size[0] - thumb.width) // 2,
                top + label_height + (thumb_size[1] - thumb.height) // 2,
            ),
        )
    return sheet


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


def require_env(key: str) -> str:
    value = env(key)
    if not value:
        raise RuntimeError(f"Missing {key}. Put it into {PROJECT_ROOT / '.env'}.")
    return value


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
