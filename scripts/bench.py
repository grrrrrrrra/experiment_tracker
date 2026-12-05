"""HTTP throughput and isolated SQLite insertion costs."""

import json
import sqlite3
import sys
import time
import uuid
from concurrent.futures import ProcessPoolExecutor

import httpx

from tracker.config import Settings


def send(start: float) -> int:
    rid = uuid.uuid4().hex
    with httpx.Client(base_url=Settings.from_env().server_url, timeout=60) as c:
        c.post(
            "/runs", json={"id": rid, "project": "load", "started_at": time.time()}
        ).raise_for_status()
        for b in range(50):
            time.sleep(max(0, start + b / 10 - time.monotonic()))
            rows = [
                {"key": "x", "step": 100 * b + i, "value": i, "ts": time.time()} for i in range(100)
            ]
            c.post(f"/runs/{rid}/metrics:batch", json={"metrics": rows}).raise_for_status()
        c.patch(
            f"/runs/{rid}", json={"status": "FINISHED", "ended_at": time.time()}
        ).raise_for_status()
        return len(c.get(f"/runs/{rid}/metrics").raise_for_status().json())


if __name__ == "__main__":
    result = {}
    for indexed in (False, True):
        for batch in (False, True):
            db = sqlite3.connect(":memory:")
            db.execute("create table m(r,k,s,v)")
            if indexed:
                db.execute("create unique index idx on m(r,k,s)")
            data = [("r", "x", i, i) for i in range(50000)]
            sql = "insert into m values(?,?,?,?)"
            t = time.perf_counter()
            if batch:
                db.executemany(sql, data)
            else:
                for row in data:
                    db.execute(sql, row)
            db.commit()
            result[f"{indexed=} {batch=}"] = round(time.perf_counter() - t, 4)
            db.close()
    with ProcessPoolExecutor(10) as pool:
        start = time.monotonic() + 4
        count = sum(pool.map(send, [start] * 10))
        result["stored"] = count
        result["per_second"] = round(count / (time.monotonic() - start))
    sys.stdout.write(json.dumps(result))
