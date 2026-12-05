import json
import threading
from pathlib import Path

import httpx

from tracker import Settings, start_run
from tracker.models import Metric, RunInfo
from tracker.offline import OfflineSink, sync_directory, sync_file
from tracker.sinks import SinkUnavailableError

INFO = RunInfo("r1", "proj", None, {"lr": 0.1}, {}, 1.0)
M1, M2 = Metric("loss", 1.0, 0, 2.0), Metric("loss", 0.5, 1, 3.0)


def write_full_run(directory: Path, tmp_path: Path) -> Path:
    artifact = tmp_path / "src.txt"
    artifact.write_bytes(b"weights")
    sink = OfflineSink(directory)
    sink.start_run(INFO)
    sink.send_metrics("r1", [M1, M2])
    sink.upload_artifact("r1", artifact, "model.txt")
    sink.finish_run("r1", "FINISHED", 5.0)
    return directory / "r1.jsonl"


def test_sync_replays_all_events_and_marks_file_as_synced(tmp_path, fake_sink):
    path = write_full_run(tmp_path / "off", tmp_path)

    assert sync_file(path, fake_sink) == 4

    assert fake_sink.started == [INFO]
    assert fake_sink.metrics == [M1, M2]
    assert fake_sink.artifacts == [("r1", "model.txt", b"weights")]
    assert fake_sink.finished == [("r1", "FINISHED")]
    assert not path.exists()
    assert path.with_name("r1.jsonl.synced").exists()


def test_corrupted_last_line_is_skipped(tmp_path, fake_sink):
    path = tmp_path / "r1.jsonl"
    good = json.dumps({"type": "run_start", "run": INFO.to_dict()})
    path.write_text(good + '\n{"type": "metr', encoding="utf-8")

    assert sync_file(path, fake_sink) == 1

    assert fake_sink.started == [INFO]


def test_sync_directory_reports_failures_and_keeps_failed_files(tmp_path):
    directory = tmp_path / "off"
    sink = OfflineSink(directory)
    sink.start_run(RunInfo("good", "ok", None, {}, {}, 1.0))
    sink.start_run(RunInfo("bad", "broken", None, {}, {}, 1.0))

    class FlakySink:
        def start_run(self, info: RunInfo) -> None:
            if info.project == "broken":
                raise SinkUnavailableError("down")

        def send_metrics(self, *args: object) -> None: ...
        def upload_artifact(self, *args: object) -> None: ...
        def finish_run(self, *args: object) -> None: ...
        def close(self) -> None: ...

    report = sync_directory(directory, FlakySink())

    assert report.synced == ["good"]
    assert list(report.failed) == ["bad"]
    assert (directory / "bad.jsonl").exists()
    assert not (directory / "good.jsonl").exists()


def test_concurrent_writes_do_not_interleave_lines(tmp_path):
    sink = OfflineSink(tmp_path)

    def write() -> None:
        for _ in range(100):
            sink.send_metrics("r1", [M1, M2])

    threads = [threading.Thread(target=write) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    lines = (tmp_path / "r1.jsonl").read_text().splitlines()
    assert len(lines) == 800
    assert all(json.loads(line)["type"] == "metrics" for line in lines)


def test_artifact_name_cannot_escape_the_artifacts_directory(tmp_path):
    source = tmp_path / "src.txt"
    source.write_bytes(b"x")

    OfflineSink(tmp_path / "off").upload_artifact("r1", source, "../evil.txt")

    assert (tmp_path / "off" / "r1.artifacts" / "evil.txt").exists()
    assert not (tmp_path / "evil.txt").exists()


def test_offline_mode_writes_complete_run_without_any_server(tmp_path):
    settings = Settings(offline=True, offline_dir=tmp_path, flush_interval=0.05)

    with start_run("proj", {"lr": 1}, settings=settings, context={}) as run:
        for step in range(3):
            run.log_metric("loss", float(step), step)

    events = [json.loads(line) for line in (tmp_path / f"{run.id}.jsonl").read_text().splitlines()]
    assert events[0]["type"] == "run_start"
    assert events[-1] == {
        "type": "run_end",
        "status": "FINISHED",
        "ended_at": events[-1]["ended_at"],
    }
    logged = [m["step"] for e in events if e["type"] == "metrics" for m in e["metrics"]]
    assert logged == [0, 1, 2]


def test_server_outage_falls_back_to_jsonl_and_can_be_synced_later(server, tmp_path, fake_sink):
    server.route().mock(side_effect=httpx.ConnectError("down"))
    settings = Settings(
        server_url="http://xt.test",
        offline_dir=tmp_path,
        retries=0,
        backoff=0.0,
        flush_interval=0.05,
    )

    with start_run("proj", {"lr": 1}, settings=settings, context={}) as run:
        run.log_metric("loss", 0.5)

    path = tmp_path / f"{run.id}.jsonl"
    assert path.exists()
    sync_file(path, fake_sink)
    assert [m.key for m in fake_sink.metrics] == ["loss"]
    assert fake_sink.finished == [(run.id, "FINISHED")]
