import shutil
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from threading import Event, Thread

from tracker.run import Run


@contextmanager
def monitor(run: Run, interval: float = 2) -> Iterator[None]:
    import psutil

    if interval <= 0:
        raise ValueError("interval must be positive")
    stop = Event()
    gpu = shutil.which("nvidia-smi")

    def sample() -> None:
        psutil.cpu_percent()
        while not stop.wait(interval):
            values = {
                "system.cpu_pct": psutil.cpu_percent(),
                "system.ram_pct": psutil.virtual_memory().percent,
            }
            if gpu:
                with suppress(OSError, subprocess.SubprocessError, ValueError):
                    output = subprocess.check_output(  # noqa: S603
                        [gpu, "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                        timeout=2,
                        text=True,
                    )
                    for i, line in enumerate(output.splitlines()):
                        values[f"system.gpu{i}_pct"] = float(line)
            run.log_metrics(values)

    thread = Thread(target=sample, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
