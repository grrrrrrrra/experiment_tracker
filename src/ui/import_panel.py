"""Import historical measurements through the configured tracker API."""

import csv
import json
from pathlib import Path

import httpx
import streamlit as st

from tracker import start_run
from tracker.config import Settings
from tracker.csv_input import read_points
from tracker.sinks import HttpSink


@st.dialog("Импорт запуска из CSV")
def upload(project: str) -> None:
    st.caption("UTF-8, разделитель , или ;. В журнале указывается время импорта.")
    st.code("step,loss,accuracy\n0,0.62,0.71\n1,0.41,0.83", language=None)
    file = st.file_uploader("Файл с метриками", type=["csv"])
    if file is None:
        return
    try:
        points = read_points(file.getvalue())
    except (ValueError, csv.Error) as exc:
        st.error(str(exc))
        return
    st.caption(f"Точек: {len(points)} · Метрик: {len({p[0] for p in points})}")
    with st.form("historical"):
        target = st.text_input("Проект", value=project)
        name = st.text_input("Название запуска", value=Path(file.name).stem)
        model = st.text_input("Модель")
        host = st.text_input("Исходный сервер")
        other = st.text_input(
            "Дополнительные параметры (JSON)", placeholder='{"lr": 0.01, "batch": 32}'
        )
        submit = st.form_submit_button("Сохранить запуск")
    if not submit:
        return
    try:
        params = json.loads(other or "{}")
    except ValueError:
        st.error("Проверьте JSON параметров.")
        return
    if not target.strip() or not isinstance(params, dict):
        st.error("Укажите проект и передайте параметры как объект JSON.")
        return
    if model:
        params["model"] = model
    from tracker.sinks import SinkError

    sink = HttpSink(Settings.from_env().server_url)
    try:
        with start_run(
            target.strip(),
            params,
            name=name,
            context={"hostname": host or None, "source": "csv", "file": file.name},
            sink=sink,
        ) as run:
            for key, step, value in points:
                run.log_metric(key, value, step)
            if not run.flush(timeout=60) or run.dropped_metrics:
                raise ValueError("Не все точки доставлены. Проверьте журнал запусков.")
    except (SinkError, ValueError, httpx.HTTPError) as exc:
        st.error(str(exc))
        return
    finally:
        sink.close()
    st.session_state["pending_project"] = target.strip()
    st.session_state["notice"] = f"Импортировано точек: {len(points)}"
    st.rerun()
