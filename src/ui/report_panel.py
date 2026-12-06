import json
from collections.abc import Callable
from datetime import UTC, datetime
from html import escape

import pandas as pd
import streamlit as st

from server.reports import Row, aggregate, compare, excel, html_report, latex


def charts(raw: list[Row], metrics: list[str]) -> str:
    parts = []
    palette = ["#14776f", "#7455b8", "#c55423", "#1674aa", "#b53670"]
    for metric in metrics:
        points = [p for p in raw if p["Метрика"] == metric]
        if not points:
            continue
        xs = [p["Шаг"] for p in points]
        ys = [p["Значение"] for p in points]
        lo, hi = min(ys), max(ys)
        start, end = min(xs), max(xs)
        parts.append(
            f'<section style="break-inside:avoid"><h2>{escape(metric)}</h2>'
            '<svg viewBox="0 0 760 235" style="width:100%;max-width:900px">'
            '<path d="M95 20V205H730" fill="none" stroke="#8797a1"/>'
            f'<text x="2" y="25">{hi:.5g}</text>'
            f'<text x="2" y="205">{lo:.5g}</text>'
            f'<text x="95" y="230">Шаг {start}</text>'
            f'<text x="680" y="230">{end}</text>'
        )
        legend = []
        for i, name in enumerate(dict.fromkeys(p["Запуск"] for p in points)):
            color = palette[i % len(palette)]
            coords = [
                (
                    105 + 610 * (p["Шаг"] - start) / max(1, end - start),
                    200 - 175 * (p["Значение"] - lo) / (hi - lo or 1),
                )
                for p in points
                if p["Запуск"] == name
            ]
            line = " ".join(f"{x:.2f},{y:.2f}" for x, y in coords)
            x, y = coords[-1]
            parts.append(
                f'<polyline points="{line}" fill="none" stroke="{color}" stroke-width="2"/>'
                f'<circle cx="{x}" cy="{y}" r="4" fill="{color}"/>'
            )
            last = next(p["Значение"] for p in reversed(points) if p["Запуск"] == name)
            legend.append(f'<span style="color:{color}">● {escape(name)} ({last:.5g})</span>')
        parts.append("</svg><p>Последние значения · " + " · ".join(legend) + "</p></section>")
    return "".join(parts)


def report(
    project: str, rows: list[Row], labels: dict[str, str], fetch: Callable[[str], list[Row]]
) -> None:
    st.subheader("Конструктор отчёта")
    st.caption("Выборка учитывает фильтры слева. Каждая строка соответствует одному запуску.")
    models = sorted({str(r["params"].get("model", "Без модели")) for r in rows})
    selected = st.multiselect("Модели", models, placeholder="Все модели")
    pool = [
        r for r in rows if not selected or str(r["params"].get("model", "Без модели")) in selected
    ]
    ids = [r["id"] for r in pool]
    chosen = st.multiselect(
        "Запуски в отчёте", ids, default=ids[:12], format_func=lambda i: labels[i]
    )
    if not chosen:
        st.info("Выберите хотя бы один запуск.")
        return
    by_id = {r["id"]: r for r in pool}
    points = {i: fetch(i) for i in chosen}
    keys = sorted({p["key"] for series in points.values() for p in series})
    fields = sorted({k for i in chosen for k in by_id[i]["params"]})
    a, b = st.columns(2)
    metrics = a.multiselect("Метрики", keys, default=keys[:4])
    params = b.multiselect("Столбцы параметров", fields, default=fields)
    bases = st.multiselect(
        "Бейзлайны для расчёта разности",
        chosen,
        format_func=lambda i: labels[i],
        placeholder="Без сравнения с базой",
    )
    a, b = st.columns(2)
    method = a.selectbox("Значение по шагам", ["Последнее", "Минимум", "Максимум", "Среднее"])
    digits = b.slider("Знаков после запятой", 0, 8, 4)
    title = st.text_input("Заголовок", value=project + " · результаты")
    if not metrics:
        st.info("Выберите метрики для таблицы.")
        return
    records = []
    raw = []
    sources = []
    columns = ["m." + m for m in metrics]
    for i in chosen:
        r = by_id[i]
        scores = aggregate(points[i], metrics, method)
        records.append(
            {
                "Запуск": labels[i],
                **{"p." + k: str(r["params"][k]) if k in r["params"] else None for k in params},
                **{"m." + m: scores.get(m) for m in metrics},
            }
        )
        for p in points[i]:
            if p["key"] in metrics:
                raw.append(
                    {
                        "Запуск": labels[i],
                        "Метрика": p["key"],
                        "Шаг": p["step"],
                        "Значение": p["value"],
                    }
                )
        ctx = r.get("context", {})
        sources.append(
            {
                "Запуск": labels[i],
                "ID": i,
                "Сервер": ctx.get("hostname"),
                "Git": ctx.get("git_commit"),
                "Начало UTC": datetime.fromtimestamp(r["started_at"], UTC).isoformat(),
                "Статус": r["status"],
                "Параметры": json.dumps(
                    {k: r["params"].get(k) for k in params}, ensure_ascii=False
                ),
            }
        )
    refs = [labels[i] for i in bases]
    result = compare(records, columns, refs)
    note = (
        f"{project} · {method} значение по шагам. Пропуски означают отсутствие данных. "
        + " ".join(f"Δ{n} = запуск минус {name}." for n, name in enumerate(refs, 1))
    )
    st.caption(note)
    st.dataframe(pd.DataFrame(result).style.format(precision=digits, na_rep="—"), hide_index=True)
    st.caption("Перед отправкой Excel проверьте имена серверов и коммиты на листе «Источники».")
    tex = latex(title, note, result, digits)
    a, b, c = st.columns(3)
    a.download_button(
        "Excel · .xlsx",
        excel(title, note, result, raw, sources, digits, columns, refs),
        "metricat.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    b.download_button("LaTeX · .tex", tex, "metricat.tex", "text/plain")
    c.download_button(
        "Отчёт · HTML",
        html_report(title, note, result, digits, charts(raw, metrics)),
        "metricat.html",
        "text/html",
    )
    with st.expander("Код таблицы LaTeX"):
        st.caption("Нужны graphicx и шрифт с кириллицей для XeLaTeX или LuaLaTeX.")
        st.code(tex, language="latex")
