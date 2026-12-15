"""Plotly chart creation for SQL query results."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from utils.statistics import get_numeric_columns


CHART_TYPES = ("Bar Chart", "Line Chart", "Pie Chart")
CHART_TYPE_LABELS = {
    "Bar Chart": "柱状图",
    "Line Chart": "折线图",
    "Pie Chart": "饼图",
}


class VisualizationError(ValueError):
    """Raised when a chart cannot be created from the selected fields."""


def create_chart(
    dataframe: pd.DataFrame,
    chart_type: str,
    x_column: str,
    y_column: str,
) -> go.Figure:
    """Build one of the supported Plotly charts from a query result."""

    if not isinstance(dataframe, pd.DataFrame):
        raise TypeError("dataframe must be a Pandas DataFrame")
    if chart_type not in CHART_TYPES:
        raise VisualizationError(f"不支持的图表类型：{chart_type}。")
    if dataframe.empty:
        raise VisualizationError("查询结果为空，无法生成图表。")

    available_columns = [str(column) for column in dataframe.columns]
    if x_column not in available_columns or y_column not in available_columns:
        raise VisualizationError("选择的 X 轴或 Y 轴字段不在当前查询结果中。")
    if y_column not in get_numeric_columns(dataframe):
        raise VisualizationError("Y 轴必须选择数值类型的字段。")

    # Use dedicated internal axes so selecting the same source column for X and Y is safe.
    chart_data = pd.DataFrame(
        {
            "x": dataframe[x_column],
            "y": pd.to_numeric(dataframe[y_column], errors="coerce"),
        }
    )
    chart_data = chart_data.dropna(subset=["x", "y"])
    if chart_data.empty:
        raise VisualizationError("选择的字段没有可用于绘图的完整数据。")

    if chart_type == "Bar Chart":
        figure = px.bar(
            chart_data,
            x="x",
            y="y",
            title=f"{y_column} 按 {x_column} 的柱状图",
        )
    elif chart_type == "Line Chart":
        figure = px.line(
            chart_data,
            x="x",
            y="y",
            title=f"{y_column} 按 {x_column} 的折线图",
            markers=True,
        )
    else:
        if (chart_data["y"] < 0).any():
            raise VisualizationError("饼图 Y 轴不能包含负数。")
        if chart_data["y"].sum() <= 0:
            raise VisualizationError("饼图 Y 轴的数值总和必须大于 0。")
        figure = px.pie(
            chart_data,
            names="x",
            values="y",
            title=f"{y_column} 按 {x_column} 的饼图",
        )

    figure.update_layout(template="plotly_white")
    if chart_type != "Pie Chart":
        figure.update_xaxes(title_text=x_column)
        figure.update_yaxes(title_text=y_column)
    return figure
