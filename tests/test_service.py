import os

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from server import main


@pytest.mark.parametrize("backend", ["sqlite", "postgresql"])
def test_roundtrip(tmp_path, monkeypatch, backend):
    if backend == "postgresql" and not os.getenv("XT_TEST_POSTGRES"):
        pytest.skip("Set XT_TEST_POSTGRES to an empty disposable test database")
    url = (
        "sqlite:///" + (tmp_path / "test.db").as_posix()
        if backend == "sqlite"
        else os.environ["XT_TEST_POSTGRES"]
    )
    engine = sa.create_engine(url)
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(main, "root", tmp_path)
    main.meta.create_all(engine)
    with TestClient(main.app) as c:
        for i in (1, 2):
            run = {"id": str(i), "project": "p", "started_at": 1}
            c.post("/runs", json=run).raise_for_status()
            url = f"/runs/{i}"
            for v in (0, i):
                c.post(
                    url + "/metrics:batch",
                    json={"metrics": [{"key": "loss", "value": v, "step": 1, "ts": 0}]},
                ).raise_for_status()
            assert len(c.get(url + "/metrics").json()) == 1
            c.patch(url, json={"status": "FINISHED", "ended_at": 2}).raise_for_status()
            assert c.post("/runs", json=run).json()["status"] == "FINISHED"
        assert c.get("/projects").json() == ["p"]
        assert c.get("/compare?a=1&b=2").json()["delta_b_minus_a"]["loss"] == 1
        path = "/runs/1/artifacts"
        for name, status in [("a.txt", 200), ("../bad", 422)]:
            assert (
                c.post(path, data={"name": name}, files={"file": ("a", b"abc")}).status_code
                == status
            )
        assert c.get(path).json() == ["a.txt"]
        assert c.get(path + "/a.txt").content == b"abc"
        assert c.get("/runs/missing").status_code == 404
    engine.dispose()
