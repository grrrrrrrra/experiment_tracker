"""Приёмники данных клиента: HTTP-сервер и «резервный» офлайн-приёмник.

Контракт API сервера, на который опирается клиент:

    POST   /runs                       тело RunInfo; идемпотентно по id (upsert)
    PATCH  /runs/{id}                  {"status": ..., "ended_at": ...}
    POST   /runs/{id}/metrics:batch    {"metrics": [{key, value, step, ts}, ...]};
                                       идемпотентно по (run_id, key, step)
    POST   /runs/{id}/artifacts        multipart: file, name
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol

import httpx

from tracker.models import Metric, RunInfo

logger = logging.getLogger(__name__)


class SinkError(Exception):
    """Базовая ошибка приёмника."""


class SinkUnavailableError(SinkError):
    """Сервер недоступен (сеть, таймаут, 5xx) — можно переключиться на офлайн."""


class SinkRejectedError(SinkError):
    """Сервер отклонил запрос (4xx) — повтор и офлайн не помогут."""


class Sink(Protocol):
    def start_run(self, info: RunInfo) -> None: ...

    def send_metrics(self, run_id: str, metrics: Sequence[Metric]) -> None: ...

    def upload_artifact(self, run_id: str, path: Path, name: str) -> None: ...

    def finish_run(self, run_id: str, status: str, ended_at: float) -> None: ...

    def close(self) -> None: ...


class HttpSink:
    """Отправка на сервер по HTTP с повторами (экспоненциальная задержка) для сбоев сети и 5xx."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 5.0,
        retries: int = 2,
        backoff: float = 0.2,
    ) -> None:
        self._client = httpx.Client(base_url=base_url, timeout=timeout)
        self._retries = retries
        self._backoff = backoff

    def _call(self, request: Callable[[], httpx.Response]) -> httpx.Response:
        last_error: Exception | None = None
        for attempt in range(self._retries + 1):
            if attempt:
                time.sleep(self._backoff * 2 ** (attempt - 1))
            try:
                response = request()
            except httpx.TransportError as exc:
                last_error = exc
                continue
            if response.status_code >= 500:
                last_error = SinkUnavailableError(f"server error {response.status_code}")
                continue
            if response.status_code >= 400:
                raise SinkRejectedError(f"{response.status_code}: {response.text[:200]}")
            return response
        raise SinkUnavailableError(str(last_error)) from last_error

    def start_run(self, info: RunInfo) -> None:
        self._call(lambda: self._client.post("/runs", json=info.to_dict()))

    def send_metrics(self, run_id: str, metrics: Sequence[Metric]) -> None:
        payload = {"metrics": [m.to_dict() for m in metrics]}
        self._call(lambda: self._client.post(f"/runs/{run_id}/metrics:batch", json=payload))

    def upload_artifact(self, run_id: str, path: Path, name: str) -> None:
        def request() -> httpx.Response:
            with path.open("rb") as fh:  # файл открывается заново на каждую попытку
                return self._client.post(
                    f"/runs/{run_id}/artifacts",
                    files={"file": (name, fh)},
                    data={"name": name},
                )

        self._call(request)

    def finish_run(self, run_id: str, status: str, ended_at: float) -> None:
        body = {"status": status, "ended_at": ended_at}
        self._call(lambda: self._client.patch(f"/runs/{run_id}", json=body))

    def close(self) -> None:
        self._client.close()


class FallbackSink:
    """Пишет в `primary`; при первой же недоступности навсегда переключается на `fallback`.

    «Навсегда» (на время жизни запуска) нужно, чтобы не ждать таймаут на каждом батче и чтобы
    офлайн-файл содержал непрерывный хвост событий. Повторная отправка при синхронизации
    идемпотентна, поэтому частичное пересечение с уже доставленным не страшно.
    """

    def __init__(self, primary: Sink, fallback: Sink) -> None:
        self._primary = primary
        self._fallback = fallback
        self._lock = threading.Lock()
        self._degraded = False

    @property
    def degraded(self) -> bool:
        with self._lock:
            return self._degraded

    def _dispatch(self, primary: Callable[[], None], fallback: Callable[[], None]) -> None:
        if not self.degraded:
            try:
                primary()
            except SinkUnavailableError as exc:
                with self._lock:
                    first = not self._degraded
                    self._degraded = True
                if first:
                    logger.warning(
                        "server unavailable, switching to offline mode",
                        extra={"reason": str(exc)},
                    )
            else:
                return
        fallback()

    def start_run(self, info: RunInfo) -> None:
        self._dispatch(
            lambda: self._primary.start_run(info),
            lambda: self._fallback.start_run(info),
        )

    def send_metrics(self, run_id: str, metrics: Sequence[Metric]) -> None:
        self._dispatch(
            lambda: self._primary.send_metrics(run_id, metrics),
            lambda: self._fallback.send_metrics(run_id, metrics),
        )

    def upload_artifact(self, run_id: str, path: Path, name: str) -> None:
        self._dispatch(
            lambda: self._primary.upload_artifact(run_id, path, name),
            lambda: self._fallback.upload_artifact(run_id, path, name),
        )

    def finish_run(self, run_id: str, status: str, ended_at: float) -> None:
        self._dispatch(
            lambda: self._primary.finish_run(run_id, status, ended_at),
            lambda: self._fallback.finish_run(run_id, status, ended_at),
        )

    def close(self) -> None:
        try:
            self._primary.close()
        finally:
            self._fallback.close()
