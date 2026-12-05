"""Потокобезопасный буфер метрик с отправкой батчами в фоновом потоке.

Гарантии:
* `add()` можно вызывать из любого числа потоков; порядок внутри потока сохраняется.
* Доставка идёт из одного фонового потока, поэтому приёмник (sink) вызывается последовательно.
* Батч отправляется, когда набралось `max_size` записей или прошло `interval` секунд.
* `flush()` блокируется, пока не доставлено всё, что было добавлено до вызова.
* `close()` доставляет остаток и останавливает поток; повторный вызов безопасен.
* Если приёмник бросил исключение, батч считается потерянным (см. `dropped`), поток живёт дальше.
* Если очередь достигла `max_pending`, `add()` блокируется (backpressure), а не копит память.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable

from tracker.models import Metric

logger = logging.getLogger(__name__)


class BufferClosedError(RuntimeError):
    """Запись в закрытый буфер."""


class MetricBuffer:
    def __init__(
        self,
        deliver: Callable[[list[Metric]], None],
        *,
        max_size: int = 100,
        interval: float = 1.0,
        max_pending: int = 100_000,
    ) -> None:
        if max_size < 1:
            raise ValueError("max_size must be >= 1")
        if interval <= 0:
            raise ValueError("interval must be > 0")
        if max_pending < max_size:
            raise ValueError("max_pending must be >= max_size")
        self._deliver = deliver
        self._max_size = max_size
        self._interval = interval
        self._max_pending = max_pending

        self._cond = threading.Condition()
        self._items: deque[Metric] = deque()
        self._added = 0  # сколько записей принято
        self._taken = 0  # сколько забрано отправителем
        self._completed = 0  # сколько обработано (доставлено или потеряно)
        self._dropped = 0
        self._flush_target = 0
        self._closed = False

        self._thread = threading.Thread(target=self._run, name="xt-metric-sender", daemon=True)
        self._thread.start()

    @property
    def dropped(self) -> int:
        with self._cond:
            return self._dropped

    def add(self, metric: Metric) -> None:
        with self._cond:
            self._cond.wait_for(lambda: self._closed or len(self._items) < self._max_pending)
            if self._closed:
                raise BufferClosedError("metric buffer is closed")
            self._items.append(metric)
            self._added += 1
            if len(self._items) >= self._max_size:
                self._cond.notify_all()

    def flush(self, timeout: float | None = None) -> bool:
        """Ждёт доставки всего, что добавлено до вызова. False — если вышел таймаут."""
        with self._cond:
            target = self._added
            self._flush_target = max(self._flush_target, target)
            self._cond.notify_all()
            return self._cond.wait_for(lambda: self._completed >= target, timeout)

    def close(self, timeout: float | None = 30.0) -> bool:
        """Доставляет остаток и останавливает поток. True — если поток остановился вовремя."""
        with self._cond:
            self._closed = True
            self._flush_target = self._added
            self._cond.notify_all()
        self._thread.join(timeout)
        return not self._thread.is_alive()

    def _has_work(self) -> bool:
        return (
            self._closed or self._taken < self._flush_target or len(self._items) >= self._max_size
        )

    def _run(self) -> None:
        while True:
            with self._cond:
                deadline = time.monotonic() + self._interval
                while not self._has_work():
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    self._cond.wait(remaining)
                if self._closed and not self._items:
                    return
                batch = [
                    self._items.popleft() for _ in range(min(len(self._items), self._max_size))
                ]
                self._taken += len(batch)
                if batch:
                    self._cond.notify_all()  # освободилось место для заблокированных add()
            if not batch:
                continue

            delivered = True
            try:
                self._deliver(batch)
            except Exception:
                delivered = False
                logger.exception("failed to deliver metrics batch", extra={"size": len(batch)})
            with self._cond:
                self._completed += len(batch)
                if not delivered:
                    self._dropped += len(batch)
                self._cond.notify_all()
