from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any

from src.core.schemas import to_jsonable


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class RunLogger:
    def __init__(self, run_root: Path) -> None:
        self.run_root = run_root
        self.run_log_path = run_root / "run.log"
        self.events_path = run_root / "events.jsonl"
        self._stage_starts: dict[str, float] = {}

    def event(self, stage: str, event: str, **payload: Any) -> None:
        record = {
            "time": utc_now_iso(),
            "stage": stage,
            "event": event,
            **to_jsonable(payload),
        }
        with self.events_path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._write_text_log(record)

    def start_stage(self, stage: str) -> None:
        self._stage_starts[stage] = perf_counter()
        self.event(stage, "start")

    def end_stage(self, stage: str) -> None:
        started = self._stage_starts.pop(stage, None)
        duration_ms = None
        if started is not None:
            duration_ms = round((perf_counter() - started) * 1000, 2)
        self.event(stage, "end", duration_ms=duration_ms)

    def artifact_saved(self, stage: str, path: Path, kind: str) -> None:
        self.event(stage, "artifact_saved", path=path, kind=kind)

    def warning(self, stage: str, message: str, **payload: Any) -> None:
        self.event(stage, "warning", message=message, **payload)

    def error(self, stage: str, message: str, **payload: Any) -> None:
        self.event(stage, "error", message=message, **payload)

    def _write_text_log(self, record: dict[str, Any]) -> None:
        message = f"[{record['time']}] {record['stage']}::{record['event']}"
        extras = {
            key: value
            for key, value in record.items()
            if key not in {"time", "stage", "event"}
        }
        if extras:
            message += " " + json.dumps(extras, ensure_ascii=False)
        with self.run_log_path.open("a", encoding="utf-8") as file:
            file.write(message + "\n")
