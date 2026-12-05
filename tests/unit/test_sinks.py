import json
from unittest.mock import MagicMock

import httpx
import pytest

from tracker.models import Metric, RunInfo
from tracker.sinks import FallbackSink, HttpSink, SinkRejectedError, SinkUnavailableError

BASE = "http://xt.test"
METRICS = [Metric("loss", 1.0, 0, 10.0), Metric("loss", 0.5, 1, 11.0)]


@pytest.fixture
def http_sink(server):
    sink = HttpSink(BASE, timeout=1.0, retries=2, backoff=0.0)
    yield sink
    sink.close()


def test_start_and_finish_use_expected_endpoints(server, http_sink):
    start = server.post("/runs").mock(return_value=httpx.Response(201, json={}))
    finish = server.patch("/runs/r1").mock(return_value=httpx.Response(200, json={}))
    info = RunInfo("r1", "proj", "name", {"lr": 0.1}, {"git_commit": None}, 5.0)

    http_sink.start_run(info)
    http_sink.finish_run("r1", "FINISHED", 9.0)

    assert json.loads(start.calls.last.request.content) == info.to_dict()
    assert json.loads(finish.calls.last.request.content) == {"status": "FINISHED", "ended_at": 9.0}


def test_metrics_are_posted_as_one_batch(server, http_sink):
    route = server.post("/runs/r1/metrics:batch").mock(
        return_value=httpx.Response(200, json={"inserted": 2})
    )

    http_sink.send_metrics("r1", METRICS)

    assert route.call_count == 1
    assert json.loads(route.calls.last.request.content) == {
        "metrics": [m.to_dict() for m in METRICS]
    }


def test_server_errors_are_retried_until_success(server, http_sink):
    route = server.post("/runs/r1/metrics:batch").mock(
        side_effect=[httpx.Response(503), httpx.Response(502), httpx.Response(200, json={})]
    )

    http_sink.send_metrics("r1", METRICS)

    assert route.call_count == 3


def test_gives_up_after_retries_when_server_is_unreachable(server, http_sink):
    route = server.post("/runs/r1/metrics:batch").mock(side_effect=httpx.ConnectError("down"))

    with pytest.raises(SinkUnavailableError):
        http_sink.send_metrics("r1", METRICS)

    assert route.call_count == 3  # первая попытка + 2 повтора


def test_client_errors_are_not_retried(server, http_sink):
    route = server.post("/runs/r1/metrics:batch").mock(
        return_value=httpx.Response(422, json={"detail": "bad"})
    )

    with pytest.raises(SinkRejectedError, match="422"):
        http_sink.send_metrics("r1", METRICS)

    assert route.call_count == 1


def test_artifact_is_uploaded_as_multipart(server, http_sink, tmp_path):
    route = server.post("/runs/r1/artifacts").mock(return_value=httpx.Response(201, json={}))
    artifact = tmp_path / "model.bin"
    artifact.write_bytes(b"payload")

    http_sink.upload_artifact("r1", artifact, "model.bin")

    request = route.calls.last.request
    assert request.headers["content-type"].startswith("multipart/form-data")
    assert b"payload" in request.content
    assert b"model.bin" in request.content


def test_fallback_switches_to_offline_once_and_sticks(fake_sink):
    primary = MagicMock()
    primary.send_metrics.side_effect = SinkUnavailableError("down")
    sink = FallbackSink(primary, fake_sink)

    sink.send_metrics("r1", METRICS)
    sink.send_metrics("r1", METRICS)
    sink.finish_run("r1", "FINISHED", 1.0)

    assert sink.degraded
    assert primary.send_metrics.call_count == 1  # дальше сервер не дёргаем
    primary.finish_run.assert_not_called()
    assert len(fake_sink.metric_calls) == 2
    assert fake_sink.finished == [("r1", "FINISHED")]


def test_fallback_is_not_used_while_server_is_healthy(fake_sink):
    primary = MagicMock()
    sink = FallbackSink(primary, fake_sink)

    sink.send_metrics("r1", METRICS)

    assert not sink.degraded
    primary.send_metrics.assert_called_once()
    assert fake_sink.metric_calls == []


def test_rejected_requests_are_not_swallowed_by_fallback(fake_sink):
    primary = MagicMock()
    primary.start_run.side_effect = SinkRejectedError("422")
    sink = FallbackSink(primary, fake_sink)

    with pytest.raises(SinkRejectedError):
        sink.start_run(RunInfo("r1", "p", None, {}, {}, 1.0))

    assert fake_sink.started == []


def test_close_closes_both_sinks(fake_sink):
    primary = MagicMock()

    FallbackSink(primary, fake_sink).close()

    primary.close.assert_called_once()
    assert fake_sink.closed
