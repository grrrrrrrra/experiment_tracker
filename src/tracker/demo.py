"""Compare linear and quadratic regression on the same deterministic dataset."""

import itertools
import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from tracker import start_run


def train(pair: tuple[float, int]) -> None:
    lr, degree = pair
    model = "Linear" if degree == 1 else "Quadratic"
    params = {"model": model, "lr": lr, "degree": degree, "dataset": "curve-v1"}
    data = [(x / 50, 1 + x / 50 + 2 * (x / 50) ** 2 + 0.08 * math.sin(x)) for x in range(-50, 51)]
    train_set = [p for i, p in enumerate(data) if i % 4]
    validation = [p for i, p in enumerate(data) if not i % 4]
    weights = [0.0] * (degree + 1)

    def predict(x: float) -> float:
        return sum(w * x**j for j, w in enumerate(weights))

    with (
        start_run("Регрессия", params, name=f"{model} · lr={lr}") as run,
        TemporaryDirectory() as tmp,
    ):
        for step in range(80):
            errors = [(x, predict(x) - y) for x, y in train_set]
            val = [predict(x) - y for x, y in validation]
            run.log_metrics(
                {
                    "loss": sum(e * e for _, e in errors) / len(errors),
                    "val_mae": sum(abs(e) for e in val) / len(val),
                    "val_rmse": math.sqrt(sum(e * e for e in val) / len(val)),
                },
                step,
            )
            for j in range(len(weights)):
                weights[j] -= 2 * lr * sum(e * x**j for x, e in errors) / len(errors)
        path = Path(tmp) / "model.json"
        path.write_text(
            json.dumps({"params": params, "weights": weights}, indent=2), encoding="utf8"
        )
        run.log_artifact(path)


if __name__ == "__main__":
    with ProcessPoolExecutor(2) as pool:
        list(pool.map(train, itertools.product([0.03, 0.08, 0.2], [1, 2])))
