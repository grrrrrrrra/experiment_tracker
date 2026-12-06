"""Read one historical run from wide CSV or a single-run xt export."""

import csv
import io
import math


def read_points(content: bytes) -> list[tuple[str, int, float]]:
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(
        io.StringIO(text), delimiter=";" if ";" in text.partition("\n")[0] else ","
    )
    fields = reader.fieldnames or []
    if (
        "step" not in fields
        or len(set(fields)) != len(fields)
        or any(not k.strip() for k in fields)
    ):
        raise ValueError("Нужен столбец step и уникальные непустые имена метрик.")
    long_form = {"key", "value"}.issubset(fields)
    points: dict[tuple[str, int], float] = {}
    runs = set()
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f"Проверьте столбцы строки {reader.line_num}.")
        runs.add(row.get("run_id"))
        if len(runs) > 1:
            raise ValueError("Загрузите один запуск за раз.")
        try:
            step = int(row["step"])
        except ValueError as exc:
            raise ValueError(f"Некорректный шаг в строке {reader.line_num}.") from exc
        if not -(2**63) <= step < 2**63:
            raise ValueError("Шаг вне диапазона int64.")
        values = (
            {row["key"]: row["value"]}
            if long_form
            else {k: v for k, v in row.items() if k not in {"step", "run_id", "ts"}}
        )
        for key, raw in values.items():
            if not raw.strip():
                continue
            if not key.strip() or (key, step) in points:
                raise ValueError(f"Пустое имя или повтор точки в строке {reader.line_num}.")
            value = float(raw.replace(",", "."))
            if not math.isfinite(value):
                raise ValueError(f"Неконечное число в строке {reader.line_num}.")
            points[key, step] = value
    if not points:
        raise ValueError("Файл не содержит метрик.")
    return [(key, step, value) for (key, step), value in points.items()]
