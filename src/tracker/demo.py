import itertools
import json
import math
import random
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from tracker import start_run


def train(pair: tuple[float, int]) -> None:
    lr, batch = pair
    rng = random.Random(batch)  # noqa: S311
    params = {"lr": lr, "batch": batch}
    with (
        start_run("demo", params, name=f"lr={lr}, batch={batch}") as run,
        TemporaryDirectory() as tmp,
    ):
        for step in range(80):
            loss = math.exp(-step * lr * 32 / batch) + rng.uniform(0, 0.04)
            run.log_metrics({"loss": loss, "accuracy": max(0, 1 - loss * 0.7)}, step)
        path = Path(tmp) / "params.json"
        path.write_text(json.dumps(params), encoding="utf8")
        run.log_artifact(path)


if __name__ == "__main__":
    with ProcessPoolExecutor(2) as pool:
        list(pool.map(train, itertools.product([0.03, 0.08, 0.12], [16, 32])))
