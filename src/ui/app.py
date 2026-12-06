from collections import Counter
from datetime import UTC, datetime
from urllib.parse import quote

import httpx
import pandas as pd
import plotly.express as px
import streamlit as st

from tracker.calibration import PROJECT, calibrate
from tracker.config import Settings
from ui.theme import theme

st.set_page_config(page_title="Experiment Tracker", page_icon="📈", layout="wide")
colors = theme()
states = {"FINISHED": "Завершён", "FAILED": "Ошибка", "KILLED": "Прерван", "RUNNING": "В работе"}


def launch(api: httpx.Client) -> None:
    with st.sidebar.expander("Новый эксперимент", expanded=True):
        st.caption("Калибровка датчика · 50 шагов")
        lr = st.select_slider(
            "Скорость обучения", options=[0.01, 0.03, 0.08, 0.15, 0.3], value=0.08
        )
        start = st.button("Запустить эксперимент", type="primary", icon=":material/play_arrow:")
    if start:
        st.subheader("Калибровка датчика")
        st.caption(
            "Синтетические измерения. Ошибка на контрольной выборке в °C. "
            "Дождитесь завершения перед сменой настроек."
        )
        bar = st.progress(0)
        plot = st.empty()
        history: list[dict[str, float]] = []

        def update(step: int, loss: float, mae: float) -> None:
            history.append({"Шаг": step, "MAE, °C": mae})
            bar.progress(step / 50, text=f"Шаг {step} / 50 · MAE {mae:.3f} °C · MSE {loss:.3f}")
            if step == 1 or step % 2 == 0:
                fig = px.line(
                    pd.DataFrame(history),
                    x="Шаг",
                    y="MAE, °C",
                    markers=True,
                    color_discrete_sequence=colors,
                )
                fig.update_xaxes(range=[1, 50])
                plot.plotly_chart(fig, key=f"live_{step}")

        rid = calibrate(lr=lr, progress=update)
        result = api.get(f"/runs/{rid}").raise_for_status().json()
        if result["status"] == "FINISHED":
            st.session_state["project"] = PROJECT
            st.session_state["notice"] = (
                f"Запуск завершён · MAE {history[-1]['MAE, °C']:.3f} °C. "
                "Прогнозы доступны во вкладке «Файлы и контекст»."
            )
            st.rerun()


def dashboard(api: httpx.Client) -> None:
    launch(api)
    if "notice" in st.session_state:
        st.success(st.session_state.pop("notice"))
    projects = api.get("/projects").raise_for_status().json()
    st.sidebar.button("Обновить данные", icon=":material/refresh:", use_container_width=True)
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
    total = len(rows)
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
    curves, params, table, files = st.tabs(
        ["Динамика", "Параметры", "Все запуски", "Файлы и контекст"]
    )
    chosen = st.sidebar.multiselect(
        "Запуски для графиков",
        ids,
        default=ids[:6],
        format_func=lambda i: labels[i],
        placeholder="Выберите запуски",
    )
    data: list[dict[str, object]] = []
    summary = []
    for r in rows:
        rid = r["id"]
        if rid not in chosen:
            continue
        points = api.get(f"/runs/{rid}/metrics").raise_for_status().json()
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
            if name == "predictions.csv":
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
