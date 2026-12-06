import json

from tensorboard.compat.proto.event_pb2 import Event
from tensorboard.compat.proto.summary_pb2 import Summary
from tensorboard.summary.writer.event_file_writer import EventFileWriter
from typer.testing import CliRunner

from xt_cli.main import app


def test_tensorboard_real_events(tmp_path, monkeypatch):
    logs = tmp_path / "events"
    writer = EventFileWriter(str(logs))
    try:
        for step, value in [(0, 1.0), (7, 0.25)]:
            writer.add_event(
                Event(
                    wall_time=10 + step,
                    step=step,
                    summary=Summary(value=[Summary.Value(tag="eval/loss", simple_value=value)]),
                )
            )
    finally:
        writer.close()
    monkeypatch.setenv("XT_OFFLINE", "1")
    monkeypatch.setenv("XT_OFFLINE_DIR", str(tmp_path))
    result = CliRunner().invoke(app, ["import-tb", str(logs), "--project", "tb-test"])
    assert result.exit_code == 0, result.exception
    events = [
        json.loads(line)
        for line in next(tmp_path.glob("*.jsonl")).read_text(encoding="utf8").splitlines()
    ]
    assert events[0]["run"]["project"] == "tb-test"
    assert events[-1]["status"] == "FINISHED"
    assert [(p["key"], p["step"], p["value"]) for e in events for p in e.get("metrics", [])] == [
        ("eval/loss", 0, 1.0),
        ("eval/loss", 7, 0.25),
    ]
