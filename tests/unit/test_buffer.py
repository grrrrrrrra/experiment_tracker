import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from tracker.buffer import BufferClosedError, MetricBuffer
from tracker.models import Metric


def make_metric(step: int, key: str = "loss") -> Metric:
    return Metric(key=key, value=float(step), step=step, ts=0.0)


@pytest.fixture
def make_buffer() -> Iterator[Callable[..., MetricBuffer]]:
    created: list[MetricBuffer] = []

    def factory(deliver: Callable[[list[Metric]], None], **kwargs: Any) -> MetricBuffer:
        buffer = MetricBuffer(deliver, **kwargs)
        created.append(buffer)
        return buffer

    yield factory
    for buffer in created:
        buffer.close(timeout=5)


def test_flush_delivers_everything_added_before_the_call(make_buffer):
    batches: list[list[Metric]] = []
    buffer = make_buffer(batches.append, max_size=100, interval=60)

    for i in range(5):
        buffer.add(make_metric(i))

    assert buffer.flush(timeout=5)
    assert [m.step for batch in batches for m in batch] == [0, 1, 2, 3, 4]


def test_batches_are_split_by_max_size(make_buffer):
    batches: list[list[Metric]] = []
    buffer = make_buffer(batches.append, max_size=10, interval=60)

    for i in range(25):
        buffer.add(make_metric(i))
    assert buffer.flush(timeout=5)

    assert [len(batch) for batch in batches] == [10, 10, 5]


def test_batch_is_sent_by_timer_without_flush(make_buffer):
    delivered = threading.Event()
    buffer = make_buffer(lambda batch: delivered.set(), max_size=100, interval=0.05)

    buffer.add(make_metric(0))

    assert delivered.wait(timeout=2)


def test_concurrent_producers_lose_nothing_and_keep_per_thread_order(make_buffer):
    threads_count, per_thread = 8, 500
    batches: list[list[Metric]] = []
    buffer = make_buffer(batches.append, max_size=50, interval=0.01)

    def produce(thread_id: int) -> None:
        for step in range(per_thread):
            buffer.add(make_metric(step, key=f"t{thread_id}"))

    threads = [threading.Thread(target=produce, args=(i,)) for i in range(threads_count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert buffer.close(timeout=10)

    assert all(len(batch) <= 50 for batch in batches)
    received = [m for batch in batches for m in batch]
    assert len(received) == threads_count * per_thread
    for thread_id in range(threads_count):
        steps = [m.step for m in received if m.key == f"t{thread_id}"]
        assert steps == list(range(per_thread))


def test_delivery_error_drops_batch_but_thread_survives(make_buffer):
    delivered: list[list[Metric]] = []
    calls = {"n": 0}

    def deliver(batch: list[Metric]) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("boom")
        delivered.append(batch)

    buffer = make_buffer(deliver, max_size=100, interval=60)

    for i in range(3):
        buffer.add(make_metric(i))
    assert buffer.flush(timeout=5)
    for i in range(3, 5):
        buffer.add(make_metric(i))
    assert buffer.flush(timeout=5)

    assert buffer.dropped == 3
    assert [m.step for batch in delivered for m in batch] == [3, 4]


def test_flush_times_out_while_delivery_is_stuck(make_buffer):
    gate = threading.Event()
    buffer = make_buffer(lambda batch: gate.wait(5), max_size=100, interval=60)

    buffer.add(make_metric(0))

    assert buffer.flush(timeout=0.05) is False
    gate.set()
    assert buffer.flush(timeout=5) is True


def test_add_blocks_when_queue_is_full_then_resumes(make_buffer):
    gate = threading.Event()
    delivered: list[Metric] = []

    def deliver(batch: list[Metric]) -> None:
        gate.wait(5)
        delivered.extend(batch)

    buffer = make_buffer(deliver, max_size=2, interval=0.01, max_pending=5)

    def produce() -> None:
        for i in range(20):
            buffer.add(make_metric(i))

    producer = threading.Thread(target=produce)
    producer.start()
    time.sleep(0.3)
    assert producer.is_alive()  # упёрся в max_pending и ждёт

    gate.set()
    producer.join(timeout=5)
    assert not producer.is_alive()
    assert buffer.close(timeout=5)
    assert len(delivered) == 20


def test_close_delivers_remainder_is_idempotent_and_rejects_new_data(make_buffer):
    batches: list[list[Metric]] = []
    buffer = make_buffer(batches.append, max_size=100, interval=60)
    buffer.add(make_metric(0))

    assert buffer.close(timeout=5)
    assert buffer.close(timeout=5)

    assert [len(batch) for batch in batches] == [1]
    with pytest.raises(BufferClosedError):
        buffer.add(make_metric(1))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_size": 0},
        {"interval": 0},
        {"max_size": 10, "max_pending": 5},
    ],
)
def test_invalid_arguments_are_rejected(kwargs):
    with pytest.raises(ValueError, match="must be"):
        MetricBuffer(lambda batch: None, **kwargs)
