"""Import ACCORD summaries without copying prompts or generated text."""

import csv
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from tracker import start_run

FIELDS = ("item_id", "axis", "gold", "correct_5", "correct_behavior")


def load(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def import_report(
    folder: Path, label: str, project: str = "ACCORD", settings: dict[str, str] | None = None
) -> list[str]:
    metrics = load(folder / "metrics.csv")
    items = load(folder / "per_item.csv") if (folder / "per_item.csv").exists() else []
    ids = []
    for model, mode in sorted({(r["model"], r["mode"]) for r in metrics}):
        scores = {
            r["metric"]: float(r["value"])
            for r in metrics
            if (r["model"], r["mode"]) == (model, mode)
            and r["value"]
            and math.isfinite(float(r["value"]))
        }
        subset = [
            {k: r[k] for k in FIELDS} for r in items if (r["model"], r["mode"]) == (model, mode)
        ]
        if not scores or len({r["item_id"] for r in subset}) != len(subset):
            raise ValueError("Expected metrics and unique item IDs per model and mode")
        with (
            start_run(
                project,
                {**(settings or {}), "model": model, "mode": mode, "revision": label},
                name=f"{label} · {model} · {mode}",
            ) as run,
            TemporaryDirectory() as tmp,
        ):
            run.log_metrics(scores, 0)
            path = Path(tmp) / "accord-items.json"
            path.write_text(json.dumps(subset, ensure_ascii=False), encoding="utf8")
            if subset:
                run.log_artifact(path)
            ids.append(run.id)
    return ids


def changes(
    before: list[dict[str, str]], after: list[dict[str, str]], criterion: str
) -> list[dict[str, str]]:
    left = {r["item_id"]: r for r in before}
    right = {r["item_id"]: r for r in after}
    flags = {"true": True, "false": False, "1": True, "0": False, "1.0": True, "0.0": False}
    rows = []
    for item in sorted(left.keys() | right.keys()):
        a, b = left.get(item), right.get(item)
        state = "Нет пары"
        if a and b:
            x, y = flags.get(str(a[criterion]).lower()), flags.get(str(b[criterion]).lower())
            if (a["gold"], a["axis"]) != (b["gold"], b["axis"]):
                state = "Разная разметка"
            elif x is None or y is None:
                state = "Нет оценки"
            elif x == y:
                state = "Оба верны" if x else "Обе ошибки"
            else:
                state = "Регрессия" if x else "Исправлено"
        rows.append({"Задание": item, "Группа": (a or b or {})["axis"], "Изменение": state})
    return rows
