from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image

from src.core.config import OpenRouterConfig
from src.image_ops.io import image_from_data_url, image_to_data_url


OPENROUTER_CHAT_COMPLETIONS_URL = "https://openrouter.ai/api/v1/chat/completions"


@dataclass(frozen=True)
class OpenRouterResult:
    raw: dict[str, Any]
    text: str
    images: list[Image.Image]
    image_sources: list[str]


class OpenRouterClient:
    def __init__(self, config: OpenRouterConfig) -> None:
        self._config = config

    @property
    def has_api_key(self) -> bool:
        return bool(self._config.api_key)

    def complete_text_with_images(
        self,
        *,
        model: str,
        prompt: str,
        image_paths: list[Path],
        json_response: bool = False,
    ) -> OpenRouterResult:
        content = [{"type": "text", "text": prompt}]
        content.extend(
            {
                "type": "image_url",
                "image_url": {"url": image_to_data_url(path)},
            }
            for path in image_paths
        )
        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": content}],
        }
        if json_response:
            payload["response_format"] = {"type": "json_object"}
        return self._post_chat_completions(payload)

    def generate_image(
        self,
        *,
        model: str,
        prompt: str,
        image_path: Path,
        mask_path: Path | None,
        reference_image_paths: list[Path] | None = None,
        reference_image_captions: list[str] | None = None,
        aspect_ratio: str = "1:1",
        image_size: str = "2K",
        seed: int | None = None,
    ) -> OpenRouterResult:
        content = [
            {"type": "text", "text": prompt},
            {
                "type": "image_url",
                "image_url": {"url": image_to_data_url(image_path)},
            },
        ]
        if mask_path is not None:
            content.append(
                {
                    "type": "text",
                    "text": "The next image is the edit mask. White means editable, black means preserve.",
                }
            )
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": image_to_data_url(mask_path)},
                }
            )
        captions = reference_image_captions or []
        for index, reference_path in enumerate(reference_image_paths or []):
            caption = (
                captions[index]
                if index < len(captions)
                else (
                    f"Reference image {index + 1}. Use it only to preserve identity, "
                    "material, lighting, scale, and visible object details."
                )
            )
            content.append(
                {
                    "type": "text",
                    "text": caption,
                }
            )
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": image_to_data_url(reference_path)},
                }
            )

        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": content}],
            "modalities": ["image", "text"],
            "image_config": {
                "aspect_ratio": aspect_ratio,
                "image_size": image_size,
            },
        }
        if seed is not None:
            payload["seed"] = seed
        return self._post_chat_completions(payload)

    def _post_chat_completions(self, payload: dict[str, Any]) -> OpenRouterResult:
        if not self._config.api_key:
            raise RuntimeError("OPENROUTER_API_KEY is missing. Use --dry-run or fill the project root .env.")

        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            OPENROUTER_CHAT_COMPLETIONS_URL,
            data=body,
            headers={
                "Authorization": f"Bearer {self._config.api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": self._config.site_url,
                "X-Title": self._config.app_name,
            },
            method="POST",
        )
        attempts = self._config.max_retries + 1
        last_error: urllib.error.URLError | None = None
        for attempt in range(attempts):
            try:
                with urllib.request.urlopen(
                    request,
                    timeout=self._config.timeout_seconds,
                ) as response:
                    raw = json.loads(response.read().decode("utf-8"))
                choice_error = _first_choice_error(raw)
                if choice_error is not None:
                    if attempt < attempts - 1 and _is_retryable_choice_error(choice_error):
                        time.sleep(1.0 + attempt)
                        continue
                    raise RuntimeError(f"OpenRouter choice error: {choice_error}")
                break
            except urllib.error.HTTPError as exc:
                details = exc.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"OpenRouter HTTP {exc.code}: {details}") from exc
            except urllib.error.URLError as exc:
                last_error = exc
                if attempt >= attempts - 1:
                    raise RuntimeError(f"OpenRouter request failed: {exc}") from exc
                time.sleep(1.0 + attempt)
        else:  # pragma: no cover - loop always breaks or raises
            raise RuntimeError(f"OpenRouter request failed: {last_error}")

        return self._parse_result(raw)

    def _parse_result(self, raw: dict[str, Any]) -> OpenRouterResult:
        message = self._first_message(raw)
        text = self._extract_text(message)
        sources = self._extract_image_sources(message)
        if not sources:
            sources = self._extract_image_sources(raw)
        images: list[Image.Image] = []
        for source in sources:
            if source.startswith("data:image/"):
                images.append(image_from_data_url(source))
            elif source.startswith("http://") or source.startswith("https://"):
                images.append(self._download_image(source))
        return OpenRouterResult(raw=raw, text=text, images=images, image_sources=sources)

    def _first_message(self, raw: dict[str, Any]) -> dict[str, Any]:
        choices = raw.get("choices") or []
        if not choices:
            return {}
        message = choices[0].get("message") or {}
        return message if isinstance(message, dict) else {}

    def _extract_text(self, message: dict[str, Any]) -> str:
        content = message.get("content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict):
                    if item.get("type") == "text" and isinstance(item.get("text"), str):
                        parts.append(item["text"])
                    elif isinstance(item.get("content"), str):
                        parts.append(item["content"])
            return "\n".join(parts)
        return ""

    def _extract_image_sources(self, message: dict[str, Any]) -> list[str]:
        found: list[str] = []

        def walk(value: Any) -> None:
            if isinstance(value, str):
                if value.startswith("data:image/") or _looks_like_image_url(value):
                    found.append(value)
            elif isinstance(value, dict):
                for key, item in value.items():
                    if (
                        key in {"url", "image_url"}
                        and isinstance(item, str)
                        and (item.startswith("http://") or item.startswith("https://"))
                    ):
                        found.append(item)
                        continue
                    walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)

        walk(message)
        deduped: list[str] = []
        seen: set[str] = set()
        for source in found:
            if source not in seen:
                deduped.append(source)
                seen.add(source)
        return deduped

    def _download_image(self, url: str) -> Image.Image:
        with urllib.request.urlopen(url, timeout=self._config.timeout_seconds) as response:
            return Image.open(BytesIO(response.read())).convert("RGBA")


def _looks_like_image_url(value: str) -> bool:
    lower = value.lower()
    return (
        lower.startswith("http://")
        or lower.startswith("https://")
    ) and any(marker in lower for marker in [".png", ".jpg", ".jpeg", ".webp"])


def _first_choice_error(raw: dict[str, Any]) -> dict[str, Any] | None:
    choices = raw.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        return None
    error = choices[0].get("error")
    return error if isinstance(error, dict) else None


def _is_retryable_choice_error(error: dict[str, Any]) -> bool:
    code = str(error.get("code", ""))
    metadata = error.get("metadata") if isinstance(error.get("metadata"), dict) else {}
    error_type = str(metadata.get("error_type", ""))
    return code == "429" or error_type == "rate_limit_exceeded"
