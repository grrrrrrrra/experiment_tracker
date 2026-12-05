"""Общие фикстуры: фейковый приёмник и мок HTTP-сервера (respx)."""

from __future__ import annotations

import threading
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest
import respx

from tracker.models import Metric, RunInfo
from tracker.sinks import SinkUnavailableError

SERVER_URL = "http://xt.test"


class FakeSink:
    """Записывает все вызовы; потокобезопасен (метрики приходят из фонового потока)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.started: list[RunInfo] = []
        self.metric_calls: list[list[Metric]] = []
        self.artifacts: list[tuple[str, str, bytes]] = []
        self.finished: list[tuple[str, str]] = []
        self.closed = False
        self.fail_finish = False

    @property
    def metrics(self) -> list[Metric]:
        with self._lock:
            return [m for call in self.metric_calls for m in call]

    def start_run(self, info: RunInfo) -> None:
        with self._lock:
            self.started.append(info)

    def send_metrics(self, run_id: str, metrics: Sequence[Metric]) -> None:
        with self._lock:
            self.metric_calls.append(list(metrics))

    def upload_artifact(self, run_id: str, path: Path, name: str) -> None:
        content = path.read_bytes()
        with self._lock:
            self.artifacts.append((run_id, name, content))

    def finish_run(self, run_id: str, status: str, ended_at: float) -> None:
        if self.fail_finish:
            raise SinkUnavailableError("server is down")
        with self._lock:
            self.finished.append((run_id, status))

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def fake_sink() -> FakeSink:
    return FakeSink()


@pytest.fixture
def server() -> Iterator[respx.MockRouter]:
    """Мок HTTP-сервера трекера: http://xt.test."""
    with respx.mock(base_url=SERVER_URL, assert_all_called=False) as router:
        yield router
