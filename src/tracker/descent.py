"""Gradient descent on a parabola with a known minimum."""

import argparse
import csv
import time
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from tracker import start_run

PROJECT = "Градиентный спуск"


def descend(
    lr: float, delay: float = 0.45, progress: Callable[[int, float, float], None] | None = None
) -> str:
    x = 8.0
    with start_run(PROJECT, {"lr": lr, "x0": x, "steps": 12}, name=f"Шаг {lr:g}") as run:
        with TemporaryDirectory() as folder:
            path = Path(folder) / "trajectory.csv"
            with path.open("w", newline="", encoding="utf-8") as out:
                writer = csv.writer(out)
                writer.writerow(["step", "x", "loss"])
                for step in range(13):
                    loss = (x - 2) ** 2
                    run.log_metrics({"x": x, "loss": loss}, step)
                    writer.writerow([step, x, loss])
                    if progress:
                        progress(step, x, loss)
                    x -= lr * 2 * (x - 2)
                    time.sleep(delay)
            run.log_artifact(path)
        return run.id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lr", type=float, choices=[0.05, 0.25, 0.5, 0.9, 1.0], default=0.25)
    args = parser.parse_args()
    descend(args.lr)
