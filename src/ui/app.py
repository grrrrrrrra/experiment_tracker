from collections import Counter
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from tracker.config import Settings
from tracker.descent import PROJECT, descend
from ui.import_panel import upload
from ui.report_panel import report
from ui.theme import theme

st.set_page_config(page_title="MetriCat", page_icon="📈", layout="wide")
colors = theme()
states = {"FINISHED": "Завершён", "FAILED": "Ошибка", "KILLED": "Прерван", "RUNNING": "В работе"}


def launch(api: httpx.Client) -> None:
    with st.sidebar.expander("Градиентный спуск", expanded=True):
        st.caption("Найти минимум (x − 2)² за 12 шагов. Стартуем из x = 8.")
        lr = st.select_slider("Скорость обучения", options=[0.05, 0.25, 0.5, 0.9, 1.0], value=0.25)
        start = st.button("Запустить спуск", type="primary", icon=":material/play_arrow:")
    if start:
        st.subheader("Как точка движется к минимуму")
        st.latex(r"f(x)=(x-2)^2 \qquad x_{next}=x-2\eta(x-2)")
        bar = st.progress(0)
        plot = st.empty()
        xs: list[float] = []
        ys: list[float] = []

        def update(step: int, x: float, loss: float) -> None:
            xs.append(x)
            ys.append(loss)
            bar.progress(step / 12, text=f"Шаг {step}/12 · x = {x:.4f} · Ошибка = {loss:.5g}")
            grid = [i / 20 for i in range(-100, 181)]
            fig = go.Figure()
            fig.add_scatter(
                x=grid, y=[(v - 2) ** 2 for v in grid], name="Функция", line_color="#8597c1"
            )
            fig.add_scatter(
                x=xs,
                y=ys,
                name="Путь",
                mode="lines+markers",
                line={"dash": "dot", "color": colors[0]},
            )
            fig.add_scatter(
                x=[2],
                y=[0],
                name="Минимум",
                mode="markers",
                marker={"symbol": "star", "size": 24, "color": "#76e5b3"},
            )
            fig.add_scatter(
                x=[x],
                y=[loss],
                name="Сейчас",
                mode="markers",
                marker={"size": 16, "color": "#ff718e"},
            )
            fig.update_layout(
                xaxis_title="x", yaxis_title="Ошибка", yaxis_range=[-4, 52], height=390
            )
            plot.plotly_chart(fig, key=f"live_{step}")

        rid = descend(lr, progress=update)
        if api.get(f"/runs/{rid}").raise_for_status().json()["status"] == "FINISHED":
            st.session_state["project"] = PROJECT
            st.session_state["notice"] = (
                f"Шаг {lr:g} · x = {xs[-1]:.4f} · Ошибка {ys[-1]:.5g}. Файл trajectory.csv."
            )
            st.rerun()


def compare_models(
    rows: list[dict[str, Any]], labels: dict[str, str], data: list[dict[str, object]]
) -> None:
    if not data:
        st.info("Выберите запуски с метриками.")
        return
    latest: dict[str, dict[str, float]] = {}
    for point in data:
        latest.setdefault(str(point["run"]), {})[str(point["key"])] = float(str(point["value"]))
    keys = sorted({k for scores in latest.values() for k in scores})
    fields = sorted({k for r in rows for k in r["params"]})
    st.subheader("Что изменилось относительно эталона?")
    st.caption("Точка — последнее значение запуска. Зафиксируйте остальные настройки фильтрами.")
    a, b = st.columns(2)
    metric = a.selectbox(
        "Сравнить метрику",
        keys,
        index=next((keys.index(k) for k in ("accuracy", "loss") if k in keys), 0),
    )
    axis = b.selectbox(
        "Группировать по",
        ["Название", *fields],
        index=fields.index("model") + 1 if "model" in fields else 0,
    )
    available = [n for n, v in latest.items() if metric in v]
    ref = st.selectbox("Базовый запуск", available)
    base = latest[ref][metric]
    records = []
    for r in rows:
        name = labels[r["id"]]
        if name not in available:
            continue
        value = latest[name][metric]
        group = name if axis == "Название" else str(r["params"].get(axis, "—"))
        records.append(
            {
                "Группа": group,
                "Запуск": name,
                "Значение": value,
                "Δ к базе": value - base,
                **{"p." + k: str(v) for k, v in r["params"].items()},
                **{"m." + k: v for k, v in latest[name].items()},
            }
        )
    frame = pd.DataFrame(records)
    fig = px.scatter(
        frame,
        x="Значение",
        y="Запуск",
        color="Группа",
        color_discrete_sequence=colors,
        hover_data=["Δ к базе"],
        labels={"Значение": metric},
    )
    fig.update_traces(marker_size=13)
    fig.update_yaxes(
        categoryorder="array",
        categoryarray=frame.sort_values(["Группа", "Значение"])["Запуск"].tolist(),
    )
    fig.add_vline(x=base, line_dash="dot", line_color="#95a6ba")
    fig.update_layout(
        height=max(280, 110 + 42 * len(frame)),
        margin={"t": 15, "b": 10},
        showlegend=axis != "Название",
    )
    st.plotly_chart(fig)
    st.caption("Пунктир — база. Δ = значение запуска минус база.")
    st.dataframe(frame, hide_index=True)
    st.download_button(
        "Скачать сравнение CSV",
        frame.to_csv(index=False).encode("utf-8-sig"),
        "comparison.csv",
        "text/csv",
    )


def dashboard(api: httpx.Client) -> None:
    if "pending_project" in st.session_state:
        st.session_state["project"] = st.session_state.pop("pending_project")
    launch(api)
    if "notice" in st.session_state:
        st.success(st.session_state.pop("notice"))
    projects = api.get("/projects").raise_for_status().json()
    st.sidebar.button("Обновить данные", icon=":material/refresh:", use_container_width=True)
    if st.sidebar.button("Импорт CSV", icon=":material/upload_file:"):
        upload(st.session_state.get("project", projects[0] if projects else ""))
    if not projects:
        st.title("Первый эксперимент")
        st.info("Запишите метрику из Python и обновите данные.")
        st.code(
            "import tracker\n"
            'with tracker.start_run("demo") as run:\n    run.log_metric("loss", 0.42, step=0)'
        )
        return
    project = st.sidebar.selectbox("Проект", sorted(projects), key="project")
    rows = api.get("/runs", params={"project": project}).raise_for_status().json()
    hosts = sorted({r.get("context", {}).get("hostname") or "Не указан" for r in rows})
    servers = st.sidebar.multiselect("Серверы", hosts, placeholder="Все серверы")
    total = len(rows)
    if servers:
        rows = [r for r in rows if (r.get("context", {}).get("hostname") or "Не указан") in servers]
    st.sidebar.divider()
    st.sidebar.subheader("Фильтры")
    query = st.sidebar.text_input("Поиск", placeholder="Название или ID")
    status = st.sidebar.multiselect(
        "Статус", sorted(states), format_func=lambda s: states[s], placeholder="Все статусы"
    )
    filters = {}
    for key in sorted({k for r in rows for k in r["params"]}):
        filters[key] = st.sidebar.multiselect(
            key,
            sorted({str(r["params"][key]) for r in rows if key in r["params"]}),
            key=f"filter:{project}:{key}",
            placeholder="Все значения",
        )
    rows = [
        r
        for r in rows
        if query.casefold() in ((r["name"] or "") + " " + r["id"]).casefold()
        and (not status or r["status"] in status)
        and all(
            not values or (k in r["params"] and str(r["params"][k]) in values)
            for k, values in filters.items()
        )
    ]
    st.caption("ОБЗОР ПРОЕКТА")
    st.title(project, anchor=False)
    if not rows:
        st.info("Нет подходящих запусков. Измените фильтры слева.")
        return
    counts = Counter(r["status"] for r in rows)
    for col, (label, value) in zip(
        st.columns(4),
        [
            ("Запуски", f"{len(rows)} / {total}"),
            ("Завершены", counts["FINISHED"]),
            ("В работе", counts["RUNNING"]),
            ("Ошибки и прерывания", counts["FAILED"] + counts["KILLED"]),
        ],
        strict=True,
    ):
        col.metric(label, str(value))
    names = Counter(r["name"] for r in rows)
    labels = {
        r["id"]: (
            r["name"]
            if r["name"] and names[r["name"]] == 1
            else (r["name"] or "Запуск") + " · " + r["id"][:8]
        )
        for r in rows
    }
    ids = list(labels)
    curves, comparison, reports, params, table, files = st.tabs(
        ["Динамика", "Сравнение", "Отчёты", "Параметры", "Все запуски", "Файлы и контекст"]
    )
    chosen = st.sidebar.multiselect(
        "Запуски для графиков",
        ids,
        default=ids[:6],
        format_func=lambda i: labels[i],
        placeholder="Выберите запуски",
    )
    cache: dict[str, list[dict[str, Any]]] = {}

    def fetch(rid: str) -> list[dict[str, Any]]:
        if rid not in cache:
            cache[rid] = api.get(f"/runs/{rid}/metrics").raise_for_status().json()
        return cache[rid]

    with reports:
        report(project, rows, labels, fetch)
    data: list[dict[str, object]] = []
    summary = []
    for r in rows:
        rid = r["id"]
        if rid not in chosen:
            continue
        points = fetch(rid)
        data.extend(dict(m, run=labels[rid]) for m in points)
        summary.append(
            {
                **{"p." + k: v for k, v in r["params"].items()},
                **{"m." + m["key"]: m["value"] for m in points},
            }
        )
    with curves:
        if data:
            df = pd.DataFrame(data)
            keys = sorted(df.key.unique())
            left, right = st.columns([3, 1])
            left.subheader("Динамика метрики")
            metric = right.selectbox(
                "Метрика",
                keys,
                index=keys.index("loss") if "loss" in keys else 0,
                label_visibility="collapsed",
            )
            series = df[df.key == metric]
            mode = st.radio(
                "Ось времени",
                ["Шаги", "История запусков"],
                horizontal=True,
                index=int(series.groupby("run").size().max() == 1),
            )
            if mode == "История запусков":
                dates = {
                    labels[r["id"]]: datetime.fromtimestamp(r["started_at"], UTC) for r in rows
                }
                history = series.groupby("run", sort=False).tail(1).copy()
                history["Начало UTC"] = history["run"].map(dates)
                history = history.sort_values("Начало UTC")
                trend = px.line(
                    history,
                    x="Начало UTC",
                    y="value",
                    markers=True,
                    hover_name="run",
                    labels={"value": metric},
                    color_discrete_sequence=colors,
                )
                trend.update_traces(marker_size=11)
                st.caption("Последнее значение каждого запуска по времени его начала.")
                st.plotly_chart(trend)
            fig = px.line(
                series,
                x="step",
                y="value",
                color="run",
                color_discrete_sequence=colors,
                labels={"step": "Шаг", "value": metric, "run": "Запуск"},
            )
            fig.update_traces(
                line_width=2.4,
                mode="lines+markers",
                marker_size=3,
                hovertemplate="%{y:.5g}<extra>%{fullData.name}</extra>",
            )
            fig.update_layout(
                height=410,
                hovermode="x unified",
                legend={"orientation": "h", "title_text": "", "y": -0.2},
                margin={"t": 15, "l": 10, "r": 15, "b": 15},
            )
            if mode == "Шаги":
                st.plotly_chart(fig)
            st.subheader("Результаты")
            result = (
                series.groupby("run", sort=False)
                .agg(
                    Шаг=("step", "last"),
                    Последнее=("value", "last"),
                    Минимум=("value", "min"),
                    Максимум=("value", "max"),
                )
                .rename_axis("Запуск")
                .reset_index()
            )
            st.dataframe(result, hide_index=True)
            st.download_button(
                "Скачать точки CSV",
                series.to_csv(index=False).encode("utf-8-sig"),
                "metrics.csv",
                "text/csv",
            )
        else:
            st.info("Выберите запуски с метриками в боковой панели.")
    with comparison:
        compare_models(rows, labels, data)
    with params:
        st.subheader("Параметры и итоговые метрики")
        st.caption(
            "Каждая линия соответствует запуску. Выделите диапазон на оси, чтобы отобрать линии. "
            "p — параметр, m — значение на последнем шаге."
        )
        numeric = pd.DataFrame(summary).select_dtypes("number").dropna(axis=1)
        if len(numeric.columns) > 1:
            axes = list(numeric.columns)
            color = st.selectbox("Цвет линии", axes, index=len(axes) - 1)
            chart = px.parallel_coordinates(
                numeric, color=color, color_continuous_scale=["#4338A2", "#078780", "#EDB640"]
            )
            chart.update_layout(height=440, margin={"l": 70, "r": 65, "t": 70, "b": 40})
            st.plotly_chart(chart)
        else:
            st.info("Нужны хотя бы два общих числовых поля.")
    with table:
        st.subheader("Журнал запусков")
        st.dataframe(
            [
                {
                    "Название": labels[r["id"]],
                    "Сервер": r.get("context", {}).get("hostname"),
                    "Статус": states.get(r["status"], r["status"]),
                    "Начало (UTC)": datetime.fromtimestamp(r["started_at"], UTC).strftime(
                        "%d.%m.%Y %H:%M:%S"
                    ),
                    "Время, с": round(r["ended_at"] - r["started_at"], 2)
                    if r["ended_at"]
                    else None,
                    **{"p." + k: str(v) for k, v in r["params"].items()},
                    "ID": r["id"],
                }
                for r in rows
            ],
            hide_index=True,
        )
    with files:
        selected = st.selectbox("Запуск", ids, format_func=lambda i: labels[i])
        record = next(r for r in rows if r["id"] == selected)
        st.code(selected, language=None)
        base = f"/runs/{selected}/artifacts"
        names_list = api.get(base).raise_for_status().json()
        if names_list:
            name = st.selectbox("Артефакт", names_list)
            blob = api.get(base + "/" + quote(name, safe="")).raise_for_status().content
            if name.lower().endswith((".png", ".jpg", ".jpeg")):
                st.image(blob)
            if name in {"predictions.csv", "trajectory.csv"}:
                from io import BytesIO

                st.dataframe(pd.read_csv(BytesIO(blob)), hide_index=True)
            elif name.lower().endswith((".txt", ".json", ".csv")):
                st.code(
                    blob[:8192].decode(errors="replace"),
                    language="json" if name.endswith(".json") else None,
                )
            st.download_button("Скачать файл", blob, name)
        else:
            st.caption("У запуска нет файлов.")
        with st.expander("Параметры и окружение"):
            st.json(record)


try:
    with httpx.Client(base_url=Settings.from_env().server_url, timeout=60) as client:
        dashboard(client)
except httpx.HTTPError as exc:
    st.error("Не удалось получить данные. Проверьте сервер и обновите страницу.")
    st.caption(str(exc))
