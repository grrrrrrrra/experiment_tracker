import hashlib
import logging
import os
import shutil
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import uuid4

import sqlalchemy as sa
from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, FiniteFloat
from sqlalchemy.dialects import postgresql, sqlite

from tracker import __version__
from tracker.jsonlog import configure_logging

configure_logging()
app = FastAPI(title="Experiment Tracker")
engine = sa.create_engine(os.getenv("XT_DATABASE_URL", "sqlite:///xt.db"))
root = Path(os.getenv("XT_ARTIFACT_DIR", "artifacts"))
meta = sa.MetaData()
runs = sa.Table(
    "runs",
    meta,
    sa.Column("id", sa.String, primary_key=True),
    sa.Column("project", sa.String, index=True),
    sa.Column("started_at", sa.Float),
    sa.Column("info", sa.JSON),
    sa.Column("status", sa.String),
    sa.Column("ended_at", sa.Float),
)
points = sa.Table(
    "metrics",
    meta,
    sa.Column("run_id", sa.String, primary_key=True),
    sa.Column("key", sa.String, primary_key=True),
    sa.Column("step", sa.BigInteger, primary_key=True),
    sa.Column("value", sa.Float),
    sa.Column("ts", sa.Float),
)
meta.create_all(engine)
Row = dict[str, Any]


class Run(BaseModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,128}$")
    project: str = Field(min_length=1)
    started_at: FiniteFloat
    name: str | None = None
    params: Row = {}
    context: Row = {}


class End(BaseModel):
    status: Literal["FINISHED", "FAILED", "KILLED"]
    ended_at: FiniteFloat


class Point(BaseModel):
    key: str = Field(min_length=1)
    step: int
    value: FiniteFloat
    ts: FiniteFloat


class Batch(BaseModel):
    metrics: list[Point]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


def insert(table: sa.Table) -> Any:
    return (sqlite.insert if engine.dialect.name == "sqlite" else postgresql.insert)(table)


@app.post("/runs")
def create(run: Run) -> Row:
    with engine.begin() as db:
        db.execute(
            insert(runs)
            .values(
                id=run.id,
                project=run.project,
                started_at=run.started_at,
                info=run.model_dump(),
                status="RUNNING",
            )
            .on_conflict_do_nothing()
        )
    return detail(run.id)


@app.get("/projects")
def projects() -> list[str]:
    with engine.connect() as db:
        return list(db.scalars(sa.select(runs.c.project).distinct()))


@app.get("/runs")
def listing(project: str | None = None, rid: str | None = None) -> list[Row]:
    q = sa.select(runs).order_by(runs.c.started_at.desc())
    if project:
        q = q.where(runs.c.project == project)
    if rid:
        q = q.where(runs.c.id == rid)
    with engine.connect() as db:
        return [dict(r.info, status=r.status, ended_at=r.ended_at) for r in db.execute(q)]


@app.get("/runs/{rid}")
def detail(rid: str) -> Row:
    rows = listing(rid=rid)
    if not rows:
        raise HTTPException(404, "Unknown run")
    return rows[0]


@app.patch("/runs/{rid}")
def finish(rid: str, end: End) -> Row:
    with engine.begin() as db:
        db.execute(runs.update().where(runs.c.id == rid).values(**end.model_dump()))
    logging.info("run %s %s", rid, end.status)
    return detail(rid)


@app.post("/runs/{rid}/metrics:batch")
def write(rid: str, batch: Batch) -> dict[str, int]:
    detail(rid)
    stmt = insert(points)
    stmt = stmt.on_conflict_do_update(
        index_elements=["run_id", "key", "step"],
        set_={k: stmt.excluded[k] for k in ("value", "ts")},
    )
    if batch.metrics:
        with engine.begin() as db:
            db.execute(stmt, [dict(run_id=rid, **m.model_dump()) for m in batch.metrics])
    return {"accepted": len(batch.metrics)}


@app.get("/runs/{rid}/metrics")
def metrics(rid: str) -> list[Row]:
    detail(rid)
    with engine.connect() as db:
        return [
            dict(r)
            for r in db.execute(
                sa.select(points).where(points.c.run_id == rid).order_by(points.c.step)
            ).mappings()
        ]


@app.get("/compare")
def compare(a: str, b: str) -> Row:
    def summary(r: str) -> Row:
        return {"params": detail(r)["params"], "last": {m["key"]: m["value"] for m in metrics(r)}}

    left, right = summary(a), summary(b)
    return {
        "a": left,
        "b": right,
        "delta_b_minus_a": {
            k: right["last"][k] - v for k, v in left["last"].items() if k in right["last"]
        },
    }


def folder(rid: str) -> Path:
    detail(rid)
    return root / hashlib.sha256(rid.encode()).hexdigest()


def target(rid: str, name: str) -> Path:
    if (
        not name
        or Path(name).name != name
        or any(c in name for c in "/\\:\r\n\x00")
        or name in {".", ".."}
        or name.startswith(".")
    ):
        raise HTTPException(422, "Invalid filename")
    return folder(rid) / name


@app.post("/runs/{rid}/artifacts")
def upload(rid: str, file: UploadFile, name: Annotated[str, Form()]) -> None:
    dest = target(rid, name)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name("." + uuid4().hex)
    try:
        with tmp.open("wb") as out:
            shutil.copyfileobj(file.file, out)
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)


@app.get("/runs/{rid}/artifacts")
def files(rid: str) -> list[str]:
    return sorted(p.name for p in folder(rid).glob("*") if not p.name.startswith("."))


@app.get("/runs/{rid}/artifacts/{name}")
def download(rid: str, name: str) -> FileResponse:
    path = target(rid, name)
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, filename=name)
