"""Офлайн-режим: запись событий запуска в JSONL и последующая синхронизация с сервером.

Формат: один файл `<run_id>.jsonl` на запуск, одно событие на строку:

    {"type": "run_start", "run": {...}}
    {"type": "metrics", "metrics": [{key, value, step, ts}, ...]}
    {"type": "artifact", "name": "model.pt", "file": "<run_id>.artifacts/model.pt"}
    {"type": "run_end", "status": "FINISHED", "ended_at": 1700000000.0}

Артефакты копируются в каталог `<run_id>.artifacts/` рядом с файлом, поэтому весь каталог
можно перенести на другую машину. После успешной синхронизации файл переименовывается в
`<run_id>.jsonl.synced`. Повторная отправка безопасна: сервер идемпотентен.
"""

from __future__ import annotations

import json
import logging
import shutil
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tracker.models import Metric, RunInfo
from tracker.sinks import Sink, SinkError

logger = logging.getLogger(__name__)

SYNCED_SUFFIX = ".synced"


class OfflineSink:
    def __init__(self, directory: Path) -> None:
        self._dir = directory
        self._lock = threading.Lock()

    def path_for(self, run_id: str) -> Path:
        return self._dir / f"{run_id}.jsonl"

    def _append(self, run_id: str, event: dict[str, Any]) -> None:
        line = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            self._dir.mkdir(parents=True, exist_ok=True)
            with self.path_for(run_id).open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")

    def start_run(self, info: RunInfo) -> None:
        self._append(info.id, {"type": "run_start", "run": info.to_dict()})

    def send_metrics(self, run_id: str, metrics: Sequence[Metric]) -> None:
        self._append(run_id, {"type": "metrics", "metrics": [m.to_dict() for m in metrics]})

    def upload_artifact(self, run_id: str, path: Path, name: str) -> None:
        safe_name = Path(name).name
        target_dir = self._dir / f"{run_id}.artifacts"
        with self._lock:
            target_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target_dir / safe_name)
        self._append(
            run_id,
            {"type": "artifact", "name": safe_name, "file": f"{run_id}.artifacts/{safe_name}"},
        )

    def finish_run(self, run_id: str, status: str, ended_at: float) -> None:
        self._append(run_id, {"type": "run_end", "status": status, "ended_at": ended_at})

    def close(self) -> None:
        return None


@dataclass
class SyncReport:
    synced: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)


def _replay(event: dict[str, Any], run_id: str, base: Path, sink: Sink) -> None:
    kind = event.get("type")
    if kind == "run_start":
        sink.start_run(RunInfo.from_dict(event["run"]))
    elif kind == "metrics":
        sink.send_metrics(run_id, [Metric.from_dict(m) for m in event["metrics"]])
    elif kind == "artifact":
        sink.upload_artifact(run_id, base / event["file"], event["name"])
    elif kind == "run_end":
        sink.finish_run(run_id, event["status"], float(event["ended_at"]))
    else:
        logger.warning("unknown offline event", extra={"run_id": run_id, "event_type": kind})


def sync_file(path: Path, sink: Sink) -> int:
    """Отправляет события одного JSONL-файла в `sink`. Возвращает число событий."""
    run_id = path.stem
    count = 0
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            # типичный случай — процесс убит посреди записи последней строки
            logger.warning(
                "skipping corrupted line",
                extra={"path": str(path), "line_number": number},
            )
            continue
        _replay(event, run_id, path.parent, sink)
        count += 1
    path.rename(path.with_name(path.name + SYNCED_SUFFIX))
    return count


def sync_directory(directory: Path, sink: Sink) -> SyncReport:
    """Синхронизирует все несинхронизированные запуски из каталога."""
    report = SyncReport()
    for path in sorted(directory.glob("*.jsonl")):
        try:
            sync_file(path, sink)
        except (SinkError, OSError) as exc:
            logger.error("failed to sync run", extra={"run_id": path.stem, "reason": str(exc)})
            report.failed[path.stem] = str(exc)
        else:
            report.synced.append(path.stem)
    return report
