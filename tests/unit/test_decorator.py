import json
from pathlib import Path

import pytest

import tracker
from tracker import log_metric, track


@pytest.fixture
def offline_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    directory = tmp_path / "offline"
    monkeypatch.setenv("XT_OFFLINE", "1")
    monkeypatch.setenv("XT_OFFLINE_DIR", str(directory))
    monkeypatch.setenv("XT_FLUSH_INTERVAL", "0.05")
    return directory


def read_events(directory: Path) -> list[dict]:
    files = list(directory.glob("*.jsonl"))
    assert len(files) == 1
    return [json.loads(line) for line in files[0].read_text().splitlines()]


def metrics_of(events: list[dict]) -> list[tuple[str, float]]:
    return [(m["key"], m["value"]) for e in events if e["type"] == "metrics" for m in e["metrics"]]


def test_track_records_params_result_and_status(offline_dir):
    @track(project="demo")
    def train(lr: float, epochs: int = 3) -> dict:
        return {"accuracy": 0.9, "label": "ignored"}

    result = train(0.1)

    assert result == {"accuracy": 0.9, "label": "ignored"}
    events = read_events(offline_dir)
    run = events[0]["run"]
    assert (events[0]["type"], run["project"], run["name"]) == ("run_start", "demo", "train")
    assert run["params"] == {"lr": 0.1, "epochs": 3}
    assert metrics_of(events) == [("accuracy", 0.9)]
    assert (events[-1]["type"], events[-1]["status"]) == ("run_end", "FINISHED")


def test_bare_decorator_uses_default_project_and_logs_scalar_result(offline_dir):
    @track
    def score() -> float:
        return 0.5

    score()

    events = read_events(offline_dir)
    assert events[0]["run"]["project"] == "default"
    assert metrics_of(events) == [("result", 0.5)]


def test_track_marks_failure_and_reraises(offline_dir):
    @track(project="demo")
    def broken() -> None:
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        broken()

    assert read_events(offline_dir)[-1]["status"] == "FAILED"


def test_function_can_log_through_the_active_run(offline_dir):
    @track(project="demo", log_result=False)
    def train() -> None:
        assert tracker.current_run() is not None
        for step in range(3):
            log_metric("loss", 1.0 / (step + 1), step)

    train()

    assert [k for k, _ in metrics_of(read_events(offline_dir))] == ["loss"] * 3


def test_wrapper_preserves_function_metadata():
    @track(project="demo")
    def documented() -> None:
        """Docstring."""

    assert documented.__name__ == "documented"
    assert documented.__doc__ == "Docstring."
