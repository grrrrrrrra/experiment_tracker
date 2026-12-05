from urllib.parse import quote

import httpx
import pandas as pd
import plotly.express as px
import streamlit as st

from tracker.config import Settings

st.set_page_config(page_title="XT · Эксперименты", layout="wide")
st.title("Эксперименты")
st.button("Обновить")
with httpx.Client(base_url=Settings.from_env().server_url, timeout=60) as api:
    projects = api.get("/projects").raise_for_status().json()
    if not projects:
        st.info("Пока нет запусков. Обновите после импорта.")
        st.stop()
    project = st.sidebar.selectbox("Проект", projects)
    rows = api.get("/runs", params={"project": project}).raise_for_status().json()
    for key in sorted({k for r in rows for k in r["params"]}):
        selected = st.sidebar.multiselect(
            key, sorted({str(r["params"].get(key)) for r in rows}), key="param_" + key
        )
        if selected:
            rows = [r for r in rows if str(r["params"].get(key)) in selected]
    st.dataframe(
        pd.json_normalize([{k: v for k, v in r.items() if k != "context"} for r in rows]),
        hide_index=True,
    )
    ids = [r["id"] for r in rows]
    chosen = st.multiselect("Сравнить запуски", ids, default=ids[:4])
    data = []
    summary = []
    for r in rows:
        rid = r["id"]
        if rid not in chosen:
            continue
        base = "/runs/" + rid
        points = api.get(base + "/metrics").raise_for_status().json()
        data.extend(points)
        summary.append(
            {
                **{"p." + k: v for k, v in r["params"].items()},
                **{"m." + m["key"]: m["value"] for m in points},
            }
        )
        with st.expander((r["name"] or "Запуск") + " · " + rid):
            st.json(r)
            for name in api.get(base + "/artifacts").raise_for_status().json():
                blob = (
                    api.get(base + "/artifacts/" + quote(name, safe="")).raise_for_status().content
                )
                if name.lower().endswith((".png", ".jpg", ".jpeg")):
                    st.image(blob)
                if name.endswith((".txt", ".json")):
                    st.code(blob[:8192].decode(errors="replace"))
                st.download_button(name, blob, name, key=rid + "/" + name)
    if data:
        df = pd.DataFrame(data)
        metric = st.selectbox("Метрика", sorted(df.key.unique()))
        st.plotly_chart(px.line(df[df.key == metric], x="step", y="value", color="run_id"))
        numeric = pd.DataFrame(summary).select_dtypes("number").dropna(axis=1)
        if len(numeric.columns) > 1:
            st.subheader("Параметры и последние значения")
            color = st.selectbox("Цвет линии", list(numeric.columns))
            st.plotly_chart(px.parallel_coordinates(numeric, color=color))
