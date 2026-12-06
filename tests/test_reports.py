from io import BytesIO
from zipfile import ZipFile

import pytest

from server.reports import aggregate, compare, excel, html_report, latex


@pytest.mark.parametrize(
    ("method", "expected"), [("Последнее", 2), ("Среднее", 3), ("Минимум", 2), ("Максимум", 4)]
)
def test_aggregation(method, expected):
    points = [{"key": "x", "value": 2, "step": 4}, {"key": "x", "value": 4, "step": 1}]
    assert aggregate(points, ["x", "missing"], method) == {"x": expected}


def test_exports():
    rows = [
        {"Запуск": "=1+2", "m.f_1": 0.75},
        {"Запуск": "B", "m.f_1": 1.0},
        {"Запуск": "C", "m.f_1": None},
    ]
    bases = ["=1+2", "B"]
    metrics = ["m.f_1"]
    table = compare(rows, metrics, bases)
    assert table[1]["Δ1 · m.f_1"] == 0.25
    assert table[0]["Δ2 · m.f_1"] == -0.25
    assert table[2]["Δ1 · m.f_1"] is None
    tex = latex("A&B", "10%", table, 3)
    assert r"A\&B" in tex
    assert r"m.f\_1" in tex
    assert r"10\%" in tex
    assert "<script>" not in html_report("<script>", "", table, 3)
    book = excel("Test", "Note", table, [{"x": 1}], [{"host": "local"}], 3, metrics, bases)
    with ZipFile(BytesIO(book)) as archive:
        xml = archive.read("xl/worksheets/sheet1.xml")
        assert b"<f>IF(COUNT(" in xml
        assert b"<f>1+2" not in xml
        assert b"0.25</v>" in xml
        assert "xl/worksheets/sheet3.xml" in archive.namelist()
