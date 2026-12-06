"""A standalone example of instrumenting a small numerical experiment."""

import argparse
import csv
import time
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from tracker import start_run

PROJECT = "Калибровка датчика"


def calibrate(
    lr: float = 0.08,
    steps: int = 50,
    delay: float = 0.35,
    progress: Callable[[int, float, float], None] | None = None,
) -> str:
    """Fit reference temperature = a * normalized reading + b by gradient descent."""
    readings = [(i, 2.4 * i + 1.3 + ((i * 17) % 7 - 3) * 0.08) for i in range(-30, 31)]
    train = [(x / 30, y) for x, y in readings if x % 4]
    test = [(x / 30, y) for x, y in readings if not x % 4]
    a = b = 0.0
    with start_run(PROJECT, {"lr": lr, "steps": steps}, name=f"Датчик · lr={lr:g}") as run:
        for step in range(1, steps + 1):
            errors = [(x, a * x + b - y) for x, y in train]
            a -= 2 * lr * sum(x * e for x, e in errors) / len(train)
            b -= 2 * lr * sum(e for _, e in errors) / len(train)
            loss = sum((a * x + b - y) ** 2 for x, y in train) / len(train)
            mae = sum(abs(a * x + b - y) for x, y in test) / len(test)
            run.log_metrics({"loss": loss, "mae_celsius": mae}, step)
            if progress:
                progress(step, loss, mae)
            time.sleep(delay)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "predictions.csv"
            with path.open("w", newline="", encoding="utf-8") as out:
                writer = csv.writer(out)
                writer.writerow(["reading", "reference_C", "predicted_C", "absolute_error_C"])
                for x, y in test:
                    pred = a * x + b
                    writer.writerow(
                        [round(x * 30), round(y, 3), round(pred, 3), round(abs(pred - y), 3)]
                    )
            run.log_artifact(path)
        return run.id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lr", type=float, default=0.08)
    parser.add_argument("--delay", type=float, default=0.35)
    args = parser.parse_args()
    calibrate(lr=args.lr, delay=args.delay)
