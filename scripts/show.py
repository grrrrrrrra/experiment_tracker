"""Local demo. Run with uv run --locked --all-extras python scripts/show.py."""

import os
import subprocess
import sys
import time

import httpx

os.environ.update(XT_SERVER_URL="http://127.0.0.1:8000", XT_OFFLINE="0")


def command(module: str, *args: str) -> list[str]:
    return [sys.executable, "-m", module, *args]


api = subprocess.Popen(command("uvicorn", "server.main:app"))  # noqa: S603
try:
    for _ in range(100):
        if api.poll() is not None:
            raise RuntimeError("API stopped. Check port 8000")
        try:
            httpx.get("http://127.0.0.1:8000/health").raise_for_status()
            break
        except httpx.ConnectError:
            time.sleep(0.2)
    else:
        raise TimeoutError("API startup")
    subprocess.run(command("tracker.demo"), check=True)  # noqa: S603
    subprocess.run(  # noqa: S603
        command("streamlit", "run", "src/ui/app.py", "--server.address=127.0.0.1"), check=True
    )
finally:
    api.terminate()
    api.wait()
