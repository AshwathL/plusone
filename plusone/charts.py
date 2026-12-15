"""ECharts option builders (themed automatically by Streamlit)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

_GRID = {"left": 4, "right": 16, "top": 36, "bottom": 4, "containLabel": True}


def line_chart(
    df: pd.DataFrame,
    x: str,
    series: list[dict],
    *,
    alt: str,
    key: str | None = None,
    height: int = 260,
    y_label: str | None = None,
    mark_y: float | None = None,
    mark_label: str = "",
) -> None:
    """Time-axis line/scatter chart. ``series`` items: {"y": col, "name": str, "kind": "line"|"scatter"}."""
    cols = [x, *{s["y"] for s in series}]
    data = df[cols].copy()
    items = []
    for i, s in enumerate(series):
        kind = s.get("kind", "line")
        item: dict = {
            "type": kind,
            "name": s.get("name", s["y"]),
            "encode": {"x": x, "y": s["y"]},
            "connectNulls": True,
        }
        if kind == "line":
            item["showSymbol"] = len(data) < 40
            item["smooth"] = s.get("smooth", False)
            item["lineStyle"] = {"width": s.get("width", 3)}
        else:
            item["symbolSize"] = 7
            item["itemStyle"] = {"opacity": 0.55}
        if i == 0 and mark_y is not None:
            item["markLine"] = {
                "symbol": "none", "silent": True,
                "data": [{"yAxis": mark_y, "label": {"formatter": mark_label or "{c}", "position": "insideEndTop"}}],
            }
        items.append(item)
    option = {
        "legend": {"top": 0} if len(series) > 1 else {"show": False},
        "grid": _GRID,
        "tooltip": {"trigger": "axis"},
        "dataset": {"source": data},
        "xAxis": {"type": "time"},
        "yAxis": {"type": "value", "scale": True, "name": y_label or "", "nameLocation": "end"},
        "series": items,
    }
    st.echarts_chart(option, height=height, alt=alt, key=key)


def bar_chart(
    df: pd.DataFrame,
    x: str,
    ys: list[str],
    *,
    alt: str,
    key: str | None = None,
    height: int = 240,
    stacked: bool = False,
    mark_y: float | None = None,
    mark_label: str = "",
) -> None:
    data = df[[x, *ys]].copy()
    data[x] = data[x].astype(str)
    items = []
    for i, y in enumerate(ys):
        item: dict = {"type": "bar", "name": y, "encode": {"x": x, "y": y}}
        if stacked:
            item["stack"] = "total"
        if i == 0 and mark_y is not None:
            item["markLine"] = {
                "symbol": "none", "silent": True,
                "data": [{"yAxis": mark_y, "label": {"formatter": mark_label or "{c}", "position": "insideEndTop"}}],
            }
        items.append(item)
    option = {
        "legend": {"top": 0} if len(ys) > 1 else {"show": False},
        "grid": _GRID,
        "tooltip": {"trigger": "axis"},
        "dataset": {"source": data},
        "xAxis": {"type": "category", "axisLabel": {"hideOverlap": True}},
        "yAxis": {"type": "value"},
        "series": items,
    }
    st.echarts_chart(option, height=height, alt=alt, key=key)


def donut(parts: dict[str, float], *, alt: str, key: str | None = None, height: int = 220, center: str = "") -> None:
    data = pd.DataFrame({"name": list(parts), "value": list(parts.values())})
    option = {
        "tooltip": {"trigger": "item", "formatter": "{b}: {c} kcal ({d}%)"},
        "legend": {"bottom": 0},
        "dataset": {"source": data},
        "series": [
            {
                "type": "pie", "radius": ["52%", "78%"], "center": ["50%", "44%"],
                "label": {"show": False}, "encode": {"itemName": "name", "value": "value"},
            }
        ],
        "title": {"text": center, "left": "center", "top": "36%", "textStyle": {"fontSize": 20, "fontWeight": 700}},
    }
    st.echarts_chart(option, height=height, alt=alt, key=key)
