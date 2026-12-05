"""Клиентская библиотека мини-трекера экспериментов (зависит только от httpx).

import tracker

with tracker.start_run("demo", {"lr": 0.01}) as run:
    for step in range(100):
        run.log_metric("loss", 1 / (step + 1), step)
"""

from importlib.metadata import PackageNotFoundError, version

from tracker.api import start_run
from tracker.config import Settings
from tracker.decorator import track
from tracker.models import RunStatus
from tracker.run import Run, current_run, log_metric

try:
    __version__ = version("xt-tracker")
except PackageNotFoundError:  # пакет не установлен (запуск из исходников)
    __version__ = "0.0.0+unknown"

__all__ = [
    "Run",
    "RunStatus",
    "Settings",
    "__version__",
    "current_run",
    "log_metric",
    "start_run",
    "track",
]
