import csv
import json
import sys
from pathlib import Path
from typing import Any

import httpx
import typer

from tracker import __version__, start_run
from tracker.config import Settings
from tracker.offline import sync_directory
from tracker.sinks import HttpSink

app = typer.Typer()
runs = typer.Typer()
app.add_typer(runs, name="runs")


def get(path: str, **params: str) -> Any:
    return (
        httpx.get(Settings.from_env().server_url + path, params=params, timeout=60)
        .raise_for_status()
        .json()
    )


@app.command()
def version() -> None:
    typer.echo(__version__)


@runs.command("list")
def listing() -> None:
    typer.echo(json.dumps(get("/runs"), ensure_ascii=False, indent=2))


@runs.command()
def diff(a: str, b: str) -> None:
    typer.echo(json.dumps(get("/compare", a=a, b=b), ensure_ascii=False, indent=2))


@app.command()
def export(format: str = "csv") -> None:
    if format != "csv":
        raise typer.BadParameter("Expected csv")
    writer = csv.DictWriter(
        sys.stdout, ["run_id", "key", "step", "value", "ts"], lineterminator="\n"
    )
    writer.writeheader()
    for r in get("/runs"):
        writer.writerows(get("/runs/" + r["id"] + "/metrics"))


@app.command()
def sync() -> None:
    cfg = Settings.from_env()
    sink = HttpSink(cfg.server_url)
    try:
        report = sync_directory(cfg.offline_dir, sink)
    finally:
        sink.close()
    typer.echo(report)
    if report.failed:
        raise typer.Exit(1)


@app.command("import-tb")
def import_tb(path: Path, project: str = "tensorboard") -> None:
    from tensorboard.backend.event_processing.event_accumulator import EventAccumulator

    events = EventAccumulator(str(path), size_guidance={"scalars": 0}).Reload()
    tags = events.Tags()["scalars"]
    if not tags:
        raise typer.BadParameter("No scalar summaries")
    with start_run(project, name=path.name) as run:
        for key in tags:
            for event in events.Scalars(key):
                run.log_metric(key, event.value, event.step)


@app.command("import-accord")
def accord(
    folder: Path, label: str, project: str = "ACCORD", param: list[str] | None = None
) -> None:
    """Import metrics.csv and per_item.csv, one run per model and mode."""
    from tracker.accord import import_report

    settings = {}
    for pair in param or []:
        key, sep, value = pair.partition("=")
        if not sep or not key or key in {"model", "mode", "revision"}:
            raise typer.BadParameter("Use key=value, excluding model, mode and revision")
        settings[key] = value
    for rid in import_report(folder, label, project, settings):
        typer.echo(rid)


@app.command("import-csv")
def import_csv(path: Path, project: str, model: str = "", host: str = "", name: str = "") -> None:
    """Import one historical run from a UTF-8 CSV file."""
    from tracker.csv_input import read_points

    try:
        points = read_points(path.read_bytes())
    except (ValueError, OSError, csv.Error) as exc:
        raise typer.BadParameter(str(exc)) from exc
    with start_run(
        project,
        {"model": model} if model else {},
        name=name or path.stem,
        context={"source": "csv", "hostname": host or None, "file": path.name},
    ) as run:
        for key, step, value in points:
            run.log_metric(key, value, step)
    typer.echo(run.id)
