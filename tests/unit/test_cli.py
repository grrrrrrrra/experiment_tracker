import json

import pytest
import respx
from typer.testing import CliRunner

from tracker import __version__
from xt_cli.main import app

runner = CliRunner()


def test_version_command() -> None:
    result = runner.invoke(app, ["version"])

    assert result.exit_code == 0
    assert __version__ in result.output


def test_runs_list_table_and_json(
    server: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XT_SERVER_URL", "http://xt.test")
    records = [
        {"id": "abc123", "project": "Регрессия", "name": "Linear", "status": "FINISHED"},
        {"id": "def456", "project": "Регрессия", "name": None, "status": "FAILED"},
    ]
    server.get("/runs").respond(200, json=records)

    result = runner.invoke(app, ["runs", "list"])
    assert result.exit_code == 0, result.exception
    header, _, first, second = result.output.splitlines()
    assert [cell.strip() for cell in header.split("|")] == ["ID", "Project", "Name", "Status"]
    assert [cell.strip() for cell in first.split("|")] == [
        "abc123",
        "Регрессия",
        "Linear",
        "FINISHED",
    ]
    assert [cell.strip() for cell in second.split("|")] == ["def456", "Регрессия", "-", "FAILED"]

    result = runner.invoke(app, ["runs", "list", "--format", "json"])
    assert result.exit_code == 0, result.exception
    assert json.loads(result.output) == records


def test_runs_list_empty(server: respx.MockRouter, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XT_SERVER_URL", "http://xt.test")
    server.get("/runs").respond(200, json=[])

    result = runner.invoke(app, ["runs", "list"])
    assert result.exit_code == 0, result.exception
    assert result.output.strip() == "No runs found."


def test_runs_diff_table_and_json(
    server: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XT_SERVER_URL", "http://xt.test")
    comparison = {
        "a": {"params": {"lr": 0.1}, "last": {"loss": 0.5}},
        "b": {"params": {"lr": 0.2}, "last": {"loss": 0.25, "score": 1}},
        "delta_b_minus_a": {"loss": -0.25},
    }
    server.get("/compare", params={"a": "left", "b": "right"}).respond(200, json=comparison)

    result = runner.invoke(app, ["runs", "diff", "left", "right"])
    assert result.exit_code == 0, result.exception
    assert "A: left\nB: right" in result.output
    rows = [[cell.strip() for cell in line.split("|")] for line in result.output.splitlines()]
    assert ["lr", "0.1", "0.2"] in rows
    assert ["loss", "0.5", "0.25", "-0.25"] in rows
    assert ["score", "-", "1", "-"] in rows

    result = runner.invoke(app, ["runs", "diff", "left", "right", "--format", "json"])
    assert result.exit_code == 0, result.exception
    assert json.loads(result.output) == comparison
