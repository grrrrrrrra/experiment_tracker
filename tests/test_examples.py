import json

import pytest

from tracker.accord import changes, import_report
from tracker.descent import descend


@pytest.mark.parametrize(("lr", "expected"), [(0.5, 0), (1, 36), (0.25, 36 / 4**12)])
def test_descent(tmp_path, monkeypatch, lr, expected):
    monkeypatch.setenv("XT_OFFLINE", "1")
    monkeypatch.setenv("XT_OFFLINE_DIR", str(tmp_path))
    points = []
    rid = descend(lr, 0, lambda step, x, loss: points.append(loss))
    assert len(points) == 13
    assert points[-1] == pytest.approx(expected)
    assert (tmp_path / f"{rid}.artifacts" / "trajectory.csv").exists()


def test_report(tmp_path, monkeypatch):
    monkeypatch.setenv("XT_OFFLINE", "1")
    monkeypatch.setenv("XT_OFFLINE_DIR", str(tmp_path))
    (tmp_path / "metrics.csv").write_text("model,mode,metric,value\na,direct,accuracy,0.8\n")
    (rid,) = import_report(tmp_path, "pilot", settings={"temperature": "0.2"})
    first = json.loads((tmp_path / f"{rid}.jsonl").read_text(encoding="utf8").splitlines()[0])
    assert first["run"]["params"]["temperature"] == "0.2"


def test_regression():
    a = {"item_id": "42", "axis": "a", "gold": "x", "correct_5": "1"}
    assert changes([a], [{**a, "correct_5": "0"}], "correct_5")[0]["Изменение"] == "Регрессия"
