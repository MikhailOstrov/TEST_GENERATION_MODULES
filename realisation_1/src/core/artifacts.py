from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from src.core.logging import RunLogger
from src.core.schemas import ImageTask, to_jsonable


class ArtifactManager:
    def __init__(self, run_root: Path, logger: RunLogger | None = None) -> None:
        self.run_root = run_root
        self.logger = logger
        self.run_root.mkdir(parents=True, exist_ok=True)

    @classmethod
    def create(
        cls,
        output_root: Path,
        task: ImageTask,
        stages: list[str],
        providers: dict[str, str],
    ) -> "ArtifactManager":
        output_root.mkdir(parents=True, exist_ok=True)
        stem = task.input_path.stem
        task_id = task.run_id or f"{task.task_type}_{stem}"
        safe_task_id = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in task_id)
        run_index, run_root = _next_numbered_run(output_root)
        run_root.mkdir(parents=True, exist_ok=False)
        logger = RunLogger(run_root)
        manager = cls(run_root=run_root, logger=logger)
        manager.write_json(
            "manifest.json",
            {
                "run_index": run_index,
                "task_id": safe_task_id,
                "task_type": task.task_type,
                "domain": task.domain,
                "input_path": task.input_path,
                "config_path": task.config_path,
                "created_at": datetime.now().astimezone().isoformat(),
                "stages": stages,
                "providers": providers,
                "dry_run": task.dry_run,
            },
            stage="run",
        )
        return manager

    def stage_dir(self, stage: str) -> Path:
        path = self.run_root / stage
        path.mkdir(parents=True, exist_ok=True)
        return path

    def path(self, stage: str, filename: str) -> Path:
        return self.stage_dir(stage) / filename

    def write_json(self, relative_or_filename: str | Path, data: Any, stage: str) -> Path:
        path = self._resolve_path(relative_or_filename)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(to_jsonable(data), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        self._log_artifact(stage, path, "json")
        return path

    def write_text(self, stage: str, filename: str, text: str) -> Path:
        path = self.path(stage, filename)
        path.write_text(text, encoding="utf-8")
        self._log_artifact(stage, path, "text")
        return path

    def copy_file(self, stage: str, source: Path, filename: str) -> Path:
        path = self.path(stage, filename)
        shutil.copy2(source, path)
        self._log_artifact(stage, path, "file")
        return path

    def save_image(
        self,
        stage: str,
        filename: str,
        image: Any,
        metadata: dict[str, Any] | None,
        metadata_filename: str = "metadata.json",
    ) -> Path:
        path = self.path(stage, filename)
        image.save(path)
        self._log_artifact(stage, path, "image")
        if metadata is not None:
            self.write_json(self.stage_dir(stage) / metadata_filename, metadata, stage=stage)
        return path

    def write_stage_json(self, stage: str, filename: str, data: Any) -> Path:
        return self.write_json(self.stage_dir(stage) / filename, data, stage=stage)

    def write_summary(self, data: Any) -> Path:
        return self.write_json("summary.json", data, stage="run")

    def _resolve_path(self, relative_or_filename: str | Path) -> Path:
        path = Path(relative_or_filename)
        if path.is_absolute():
            return path
        return self.run_root / path

    def _log_artifact(self, stage: str, path: Path, kind: str) -> None:
        if self.logger is not None:
            self.logger.artifact_saved(stage, path.relative_to(self.run_root), kind)


def _next_numbered_run(output_root: Path) -> tuple[int, Path]:
    numbers = []
    for child in output_root.iterdir():
        if child.is_dir() and child.name.isdigit():
            numbers.append(int(child.name))
    next_index = max(numbers, default=0) + 1
    return next_index, output_root / str(next_index)
