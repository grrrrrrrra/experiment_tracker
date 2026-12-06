from pathlib import Path

import httpx
from streamlit.testing.v1 import AppTest


def test_dashboard(respx_mock, monkeypatch):
    url = "http://xt.test"
    monkeypatch.setenv("XT_SERVER_URL", url)
    respx_mock.get(url + "/projects").respond(json=["demo"])
    rows = [
        {
            "id": str(i),
            "name": "trial",
            "params": {"lr": i},
            "status": "FINISHED",
            "started_at": 10,
            "ended_at": 12,
        }
        for i in (1, 2)
    ]
    respx_mock.get(url + "/runs").respond(json=rows)
    for i in (1, 2):
        base = f"{url}/runs/{i}"
        respx_mock.get(base + "/metrics").respond(json=[{"key": "loss", "step": 0, "value": i}])
        respx_mock.get(base + "/artifacts").respond(json=["info.txt"])
        respx_mock.get(base + "/artifacts/info.txt").respond(text="sample")
    app = AppTest.from_file(str(Path("src/ui/app.py").resolve()), default_timeout=30).run()
    assert not app.exception
    assert not app.error
    assert len(app.get("plotly_chart")) == 3
    assert app.metric[0].value == "2 / 2"
    assert app.code[-1].value == "sample"
    app.sidebar.multiselect[2].select("1").run()
    assert not app.exception
    assert app.metric[0].value == "1 / 2"
    app.sidebar.text_input[0].set_value("missing").run()
    assert app.info
    assert not app.exception


def test_unavailable(respx_mock, monkeypatch):
    monkeypatch.setenv("XT_SERVER_URL", "http://xt.test")
    respx_mock.get("http://xt.test/projects").mock(side_effect=httpx.ConnectError("offline"))
    app = AppTest.from_file(str(Path("src/ui/app.py").resolve()), default_timeout=30).run()
    assert app.error
    assert not app.exception
