"""Запуск эксперимента: контекстный менеджер, логирование метрик и артефактов."""

from __future__ import annotations

import atexit
import logging
import math
import threading
import time
import uuid
from collections.abc import Mapping
from contextlib import suppress
from contextvars import ContextVar, Token
from pathlib import Path
from types import TracebackType
from typing import Any

from tracker.buffer import MetricBuffer
from tracker.context import collect_context
from tracker.models import Metric, RunInfo, RunStatus, to_jsonable
from tracker.sinks import Sink, SinkError

logger = logging.getLogger(__name__)

_current_run: ContextVar[Run | None] = ContextVar("xt_current_run", default=None)


class Run:
    def __init__(
        self,
        project: str,
        params: Mapping[str, Any] | None = None,
        *,
        sink: Sink,
        name: str | None = None,
        context: Mapping[str, Any] | None = None,
        batch_size: int = 100,
        flush_interval: float = 1.0,
        finish_timeout: float = 30.0,
    ) -> None:
        self.id = uuid.uuid4().hex
        self.project = project
        self.name = name
        self.params: dict[str, Any] = to_jsonable(dict(params or {}))
        self._sink = sink
        self._finish_timeout = finish_timeout
        self._lock = threading.Lock()
        self._steps: dict[str, int] = {}
        self._finished = False
        self._skipped = 0
        self._token: Token[Run | None] | None = None

        info = RunInfo(
            id=self.id,
            project=project,
            name=name,
            params=self.params,
            context=to_jsonable(dict(collect_context() if context is None else context)),
            started_at=time.time(),
        )
        try:
            sink.start_run(info)
        except BaseException:
            sink.close()
            raise
        self._buffer = MetricBuffer(
            lambda batch: sink.send_metrics(self.id, batch),
            max_size=batch_size,
            interval=flush_interval,
        )
        atexit.register(self._on_exit)

    @property
    def skipped_metrics(self) -> int:
        """Сколько значений пропущено из-за NaN/inf."""
        with self._lock:
            return self._skipped

    @property
    def dropped_metrics(self) -> int:
        """Сколько метрик потеряно из-за ошибок отправки."""
        return self._buffer.dropped

    def log_metric(self, key: str, value: float, step: int | None = None) -> None:
        """Логирует значение метрики. Без `step` шаг растёт автоматически (по каждому ключу)."""
        number = float(value)
        if not math.isfinite(number):
            logger.warning(
                "skipping non-finite metric value",
                extra={"run_id": self.id, "metric": key, "value": str(number)},
            )
            with self._lock:
                self._skipped += 1
            return
        with self._lock:
            self._ensure_active()
            current = self._steps.get(key, 0)
            if step is None:
                step = current
            self._steps[key] = max(current, step + 1)
        self._buffer.add(Metric(key=key, value=number, step=step, ts=time.time()))

    def log_metrics(self, metrics: Mapping[str, float], step: int | None = None) -> None:
        for key, value in metrics.items():
            self.log_metric(key, value, step)

    def log_artifact(self, path: str | Path, name: str | None = None) -> None:
        """Загружает файл как артефакт запуска. Ошибки сервера логируются, но не роняют обучение."""
        source = Path(path)
        if not source.is_file():
            raise FileNotFoundError(f"artifact not found: {source}")
        with self._lock:
            self._ensure_active()
        try:
            self._sink.upload_artifact(self.id, source, name or source.name)
        except SinkError:
            logger.exception("failed to upload artifact", extra={"run_id": self.id})

    def flush(self, timeout: float | None = None) -> bool:
        return self._buffer.flush(timeout)

    def finish(self, status: RunStatus = RunStatus.FINISHED) -> None:
        """Сбрасывает буфер и закрывает запуск. Повторный вызов ничего не делает."""
        with self._lock:
            if self._finished:
                return
            self._finished = True
        atexit.unregister(self._on_exit)
        try:
            if not self._buffer.close(self._finish_timeout):
                logger.error("metric buffer did not drain in time", extra={"run_id": self.id})
            self._sink.finish_run(self.id, status.value, time.time())
        except Exception:
            logger.exception("failed to finish run", extra={"run_id": self.id})
        finally:
            try:
                self._sink.close()
            except Exception:
                logger.exception("failed to close sink", extra={"run_id": self.id})

    def __enter__(self) -> Run:
        self._token = _current_run.set(self)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if exc_type is None:
            status = RunStatus.FINISHED
        elif issubclass(exc_type, KeyboardInterrupt):
            status = RunStatus.KILLED
        else:
            status = RunStatus.FAILED
        try:
            self.finish(status)
        finally:
            if self._token is not None:
                with suppress(ValueError, RuntimeError):
                    _current_run.reset(self._token)
                self._token = None
        # исключение пользователя не подавляется: возвращаем None

    def _ensure_active(self) -> None:
        if self._finished:
            raise RuntimeError("run is already finished")

    def _on_exit(self) -> None:
        self.finish(RunStatus.FINISHED)


def current_run() -> Run | None:
    """Активный запуск (внутри `with start_run(...)` или функции с `@track`)."""
    return _current_run.get()


def log_metric(key: str, value: float, step: int | None = None) -> None:
    """Логирует метрику в активный запуск."""
    run = current_run()
    if run is None:
        raise RuntimeError("no active run: use `with start_run(...)` or `@track`")
    run.log_metric(key, value, step)
