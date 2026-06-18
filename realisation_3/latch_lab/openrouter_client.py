from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .image_utils import image_to_data_url, source_to_image


OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


class OpenRouterClient:
    def __init__(self, api_key: str, *, site_url: str, app_name: str, timeout_seconds: int) -> None:
        self.api_key = api_key
        self.site_url = site_url
        self.app_name = app_name
        self.timeout_seconds = timeout_seconds

    def complete_text_with_images(
        self,
        *,
        model: str,
        prompt: str,
        image_paths: list[Path],
        json_response: bool = False,
    ) -> dict[str, Any]:
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        content.extend(image_content(path) for path in image_paths)
        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": content}],
        }
        if json_response:
            payload["response_format"] = {"type": "json_object"}
        raw = self._post(payload)
        return {
            "raw": raw,
            "text": extract_text(raw),
        }

    def generate_image(
        self,
        *,
        model: str,
        prompt: str,
        base_image_path: Path,
        reference_image_paths: list[Path],
        reference_captions: list[str],
        image_size: str,
        image_aspect_ratio: str,
        seed: int,
    ) -> dict[str, Any]:
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}, image_content(base_image_path)]
        for index, path in enumerate(reference_image_paths):
            if index < len(reference_captions):
                content.append({"type": "text", "text": reference_captions[index]})
            content.append(image_content(path))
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
        raw = self._post(payload)
        sources = extract_image_sources(raw)
        images = [source_to_image(source, self.timeout_seconds) for source in sources]
        return {
            "raw": raw,
            "text": extract_text(raw),
            "image_sources": sources,
            "images": images,
        }

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            OPENROUTER_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": self.site_url,
                "X-Title": self.app_name,
            },
            method="POST",
        )
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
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


def image_content(path: Path) -> dict[str, Any]:
    return {
        "type": "image_url",
        "image_url": {"url": image_to_data_url(path)},
    }


def extract_text(raw: dict[str, Any]) -> str:
    choices = raw.get("choices") or []
    if not choices:
        return ""
    message = choices[0].get("message") or {}
    content = message.get("content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text") or ""))
        return "\n".join(parts)
    return ""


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
        lower.endswith(suffix) or suffix in lower
        for suffix in [".png", ".jpg", ".jpeg", ".webp"]
    )


def parse_json_object(text: str) -> dict[str, Any]:
    stripped = text.strip()
    if not stripped:
        return {}
    candidates = [stripped]
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start >= 0 and end > start:
        candidates.append(stripped[start : end + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return {}
