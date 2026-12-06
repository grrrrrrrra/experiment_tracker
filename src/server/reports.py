"""Portable exports built from the same ordered table as the preview."""

from html import escape
from io import BytesIO
from typing import Any

import xlsxwriter
from xlsxwriter.utility import xl_rowcol_to_cell

Row = dict[str, Any]


def aggregate(points: list[Row], names: list[str], method: str) -> dict[str, float]:
    groups: dict[str, list[float]] = {}
    for p in sorted(points, key=lambda p: p["step"]):
        if p["key"] in names:
            groups.setdefault(p["key"], []).append(p["value"])

    def reduce_values(v: list[float]) -> float:
        if method == "Минимум":
            return min(v)
        if method == "Максимум":
            return max(v)
        if method == "Среднее":
            return sum(v) / len(v)
        return v[-1]

    return {k: reduce_values(v) for k, v in groups.items()}


def compare(records: list[Row], metrics: list[str], bases: list[str]) -> list[Row]:
    by_name = {r["Запуск"]: r for r in records}
    result = []
    for r in records:
        out = dict(r)
        for m in metrics:
            for n, base in enumerate(bases, 1):
                a, b = r.get(m), by_name[base].get(m)
                out[f"Δ{n} · {m}"] = None if a is None or b is None else a - b
        result.append(out)
    return result


def fmt(v: Any, digits: int) -> str:
    if v is None:
        return "—"
    return f"{v:.{digits}f}" if isinstance(v, float) else str(v)


def tex(v: str) -> str:
    special = {c: "\\" + c for c in "#$%&_{}"}
    special.update(
        {
            "\\": r"\textbackslash{}",
            "~": r"\textasciitilde{}",
            "^": r"\textasciicircum{}",
            "Δ": r"$\Delta$",
            "—": "--",
        }
    )
    return "".join(special.get(c, c) for c in " ".join(v.splitlines()))


def latex(title: str, note: str, rows: list[Row], digits: int) -> str:
    def line(values: list[Any]) -> str:
        return " & ".join(tex(fmt(v, digits)) for v in values) + r" \\"

    return "\n".join(
        [
            r"% Unicode: XeLaTeX or LuaLaTeX with Cyrillic font. Requires graphicx.",
            r"\begin{table}[htbp]",
            r"\centering",
            r"\caption{" + tex(title) + "}",
            r"\resizebox{\linewidth}{!}{%",
            r"\begin{tabular}{l" + "r" * (len(rows[0]) - 1) + "}",
            r"\hline",
            line(list(rows[0])),
            r"\hline",
            *[line(list(r.values())) for r in rows],
            r"\hline",
            r"\end{tabular}}",
            r"\par\small " + tex(note),
            r"\end{table}",
            "",
        ]
    )


def html_report(title: str, note: str, rows: list[Row], digits: int, charts: str = "") -> str:
    header = "".join("<th>" + escape(k) + "</th>" for k in rows[0])
    body = "".join(
        "<tr>" + "".join("<td>" + escape(fmt(v, digits)) + "</td>" for v in r.values()) + "</tr>"
        for r in rows
    )
    return f"""<!doctype html><html lang="ru"><meta charset="utf-8"><title>{escape(title)}</title>
    <style>body{{font:16px system-ui;color:#182838;margin:4%}}b{{color:#087763}}
    table{{border-collapse:collapse;width:100%}}
    th,td{{padding:10px;text-align:right;border-bottom:1px solid #ccd8dd}}
    th{{background:#193546;color:white}}td:first-child{{text-align:left}}tr:nth-child(even){{background:#eff6f5}}
    @media print{{@page{{size:landscape}}body{{font-size:10pt}}}}</style>
    <b>MetriCat / Отчёт</b><h1>{escape(title)}</h1><p>{escape(note)}</p>
    <table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table>{charts}</html>"""


def excel(
    title: str,
    note: str,
    rows: list[Row],
    raw: list[Row],
    sources: list[Row],
    digits: int,
    metrics: list[str],
    bases: list[str],
) -> bytes:
    stream = BytesIO()
    with xlsxwriter.Workbook(
        stream, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}
    ) as book:
        head = book.add_format({"bold": True, "font_color": "white", "bg_color": "#174558"})
        number = book.add_format({"num_format": "0" + ("." + "0" * digits if digits else "")})
        heading = book.add_format({"bold": True, "font_size": 16, "font_color": "#087762"})
        wrap = book.add_format({"text_wrap": True, "valign": "vcenter"})
        for name, records in [("Сравнение", rows), ("Точки", raw), ("Источники", sources)]:
            sheet = book.add_worksheet(name)
            sheet.hide_gridlines(2)
            if not records:
                continue
            cols = list(records[0])
            sheet.merge_range(0, 0, 0, max(1, len(cols) - 1), title, heading)
            sheet.set_row(0, 30)
            sheet.merge_range(1, 0, 1, max(1, len(cols) - 1), note, wrap)
            sheet.set_row(1, 48)
            sheet.write_row(2, 0, cols, head)
            sheet.freeze_panes(3, 1)
            sheet.autofilter(2, 0, len(records) + 2, len(cols) - 1)
            for j, k in enumerate(cols):
                sheet.set_column(
                    j,
                    j,
                    min(
                        52, max(18, len(k) + 5, max(len(str(r.get(k))) for r in records[:100]) + 3)
                    ),
                )
            for i, r in enumerate(records, 3):
                for j, k in enumerate(cols):
                    value = r.get(k)
                    sheet.write(
                        i,
                        j,
                        value,
                        number if isinstance(value, float) and name == "Сравнение" else None,
                    )
            if name == "Сравнение":
                for n, base in enumerate(bases, 1):
                    idx = next(i for i, r in enumerate(records, 3) if r["Запуск"] == base)
                    for m in metrics:
                        j = cols.index(m)
                        anchor = xl_rowcol_to_cell(idx, j, True, True)
                        key = f"Δ{n} · {m}"
                        for i, r in enumerate(records, 3):
                            cell = xl_rowcol_to_cell(i, j)
                            formula = f'=IF(COUNT({cell},{anchor})=2,{cell}-{anchor},"")'
                            sheet.write_formula(
                                i,
                                cols.index(key),
                                formula,
                                number,
                                r[key] if r[key] is not None else "",
                            )
    return stream.getvalue()
