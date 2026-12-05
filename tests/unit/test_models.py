from pathlib import Path

import pytest

from tracker.models import Metric, RunInfo, to_jsonable


class NumpyLike:
    def __init__(self, value: object) -> None:
        self._value = value

    def item(self) -> object:
        return self._value


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        (True, True),
        (3, 3),
        ("s", "s"),
        (1.5, 1.5),
        (float("nan"), "nan"),
        (float("inf"), "inf"),
        ((1, 2), [1, 2]),
        ({"a": {"b": (1,)}}, {"a": {"b": [1]}}),
        (Path("x"), "x"),
        (NumpyLike(7), 7),
        (NumpyLike(float("nan")), "nan"),
    ],
)
def test_to_jsonable(value, expected):
    assert to_jsonable(value) == expected


def test_dataclasses_round_trip_through_dict():
    metric = Metric("loss", 1.0, 3, 9.0)
    info = RunInfo("r1", "proj", "n", {"lr": 0.1}, {"a": 1}, 5.0)

    assert Metric.from_dict(metric.to_dict()) == metric
    assert RunInfo.from_dict(info.to_dict()) == info
