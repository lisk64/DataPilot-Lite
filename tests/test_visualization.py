import pandas as pd
import pytest

from utils.visualization import (
    CHART_TYPE_LABELS,
    CHART_TYPES,
    VisualizationError,
    create_chart,
)


@pytest.fixture
def query_result():
    return pd.DataFrame(
        {
            "month": ["Jan", "Feb", "Mar"],
            "revenue": [120.0, 180.5, 150.0],
            "orders": [5, 8, 6],
            "note": ["a", "b", "c"],
        }
    )


@pytest.mark.parametrize(
    ("chart_type", "trace_type"),
    [
        ("Bar Chart", "bar"),
        ("Line Chart", "scatter"),
        ("Pie Chart", "pie"),
    ],
)
def test_creates_each_supported_chart(query_result, chart_type, trace_type):
    figure = create_chart(query_result, chart_type, "month", "revenue")

    assert figure.data[0].type == trace_type
    assert CHART_TYPE_LABELS[chart_type] in figure.layout.title.text
    assert "revenue" in figure.layout.title.text


def test_bar_chart_uses_selected_values(query_result):
    figure = create_chart(query_result, "Bar Chart", "month", "orders")

    assert list(figure.data[0].x) == ["Jan", "Feb", "Mar"]
    assert list(figure.data[0].y) == [5, 8, 6]
    assert figure.layout.xaxis.title.text == "month"
    assert figure.layout.yaxis.title.text == "orders"


def test_pie_chart_uses_labels_and_values(query_result):
    figure = create_chart(query_result, "Pie Chart", "month", "revenue")

    assert list(figure.data[0].labels) == ["Jan", "Feb", "Mar"]
    assert list(figure.data[0].values) == [120.0, 180.5, 150.0]


def test_allows_same_source_column_for_x_and_y():
    frame = pd.DataFrame({"id": [1, 2, 3]})

    figure = create_chart(frame, "Bar Chart", "id", "id")

    assert list(figure.data[0].x) == [1, 2, 3]
    assert list(figure.data[0].y) == [1, 2, 3]


def test_drops_rows_with_missing_chart_values():
    frame = pd.DataFrame(
        {"label": ["A", None, "C", "D"], "value": [1.0, 2.0, None, 4.0]}
    )

    figure = create_chart(frame, "Line Chart", "label", "value")

    assert list(figure.data[0].x) == ["A", "D"]
    assert list(figure.data[0].y) == [1.0, 4.0]


@pytest.mark.parametrize(
    ("chart_type", "x_column", "y_column", "message"),
    [
        ("Unknown Chart", "month", "revenue", "不支持"),
        ("Bar Chart", "missing", "revenue", "不在"),
        ("Bar Chart", "month", "missing", "不在"),
        ("Bar Chart", "month", "note", "数值"),
    ],
)
def test_rejects_invalid_chart_fields(
    query_result,
    chart_type,
    x_column,
    y_column,
    message,
):
    with pytest.raises(VisualizationError, match=message):
        create_chart(query_result, chart_type, x_column, y_column)


def test_rejects_empty_result():
    frame = pd.DataFrame(columns=["month", "revenue"])

    with pytest.raises(VisualizationError, match="为空"):
        create_chart(frame, "Bar Chart", "month", "revenue")


def test_rejects_chart_when_all_selected_values_are_missing():
    frame = pd.DataFrame(
        {"label": ["A", "B"], "value": [float("nan"), float("nan")]}
    )

    with pytest.raises(VisualizationError, match="没有可用"):
        create_chart(frame, "Bar Chart", "label", "value")


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ([-1.0, 2.0], "负数"),
        ([0.0, 0.0], "大于 0"),
    ],
)
def test_rejects_invalid_pie_values(values, message):
    frame = pd.DataFrame({"label": ["A", "B"], "value": values})

    with pytest.raises(VisualizationError, match=message):
        create_chart(frame, "Pie Chart", "label", "value")


def test_does_not_modify_source_result(query_result):
    original = query_result.copy(deep=True)

    create_chart(query_result, "Bar Chart", "month", "revenue")

    assert query_result.equals(original)
    assert CHART_TYPES == ("Bar Chart", "Line Chart", "Pie Chart")
    assert CHART_TYPE_LABELS == {
        "Bar Chart": "柱状图",
        "Line Chart": "折线图",
        "Pie Chart": "饼图",
    }
