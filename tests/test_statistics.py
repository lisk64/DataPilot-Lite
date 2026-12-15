import pandas as pd
import pytest

from utils.statistics import calculate_statistics, get_numeric_columns


def test_calculates_counts_missing_values_and_numeric_statistics():
    frame = pd.DataFrame(
        {
            "product": ["A", "B", None, "D"],
            "quantity": [2, 4, 6, None],
            "revenue": [10.0, 20.0, 30.0, 40.0],
        }
    )

    result = calculate_statistics(frame)

    assert result.total_rows == 4
    assert result.total_columns == 3
    assert result.missing_values == 2
    assert result.numeric_columns == ("quantity", "revenue")
    rows = result.basic_statistics.set_index("数值列")
    assert rows.loc["quantity", "平均值"] == pytest.approx(4.0)
    assert rows.loc["quantity", "中位数"] == pytest.approx(4.0)
    assert rows.loc["quantity", "最小值"] == pytest.approx(2.0)
    assert rows.loc["quantity", "最大值"] == pytest.approx(6.0)
    assert rows.loc["quantity", "标准差"] == pytest.approx(2.0)
    assert rows.loc["revenue", "平均值"] == pytest.approx(25.0)
    assert rows.loc["revenue", "标准差"] == pytest.approx(
        12.909944487,
        rel=1e-8,
    )


def test_returns_empty_statistics_when_no_numeric_columns_exist():
    frame = pd.DataFrame({"name": ["A", "B"], "active": [True, False]})

    result = calculate_statistics(frame)

    assert result.numeric_columns == ()
    assert result.basic_statistics.empty
    assert result.basic_statistics.columns.tolist() == [
        "数值列",
        "平均值",
        "中位数",
        "最小值",
        "最大值",
        "标准差",
    ]
    assert get_numeric_columns(frame) == []


def test_single_numeric_value_has_undefined_sample_std():
    frame = pd.DataFrame({"amount": [42.0]})

    result = calculate_statistics(frame)

    assert result.basic_statistics.loc[0, "平均值"] == pytest.approx(42.0)
    assert pd.isna(result.basic_statistics.loc[0, "标准差"])


def test_does_not_modify_input_dataframe():
    frame = pd.DataFrame({"value": [1.0, None, 3.0]})
    original = frame.copy(deep=True)

    calculate_statistics(frame)

    assert frame.equals(original)
    assert frame["value"].isna().sum() == 1


def test_rejects_non_dataframe_input():
    with pytest.raises(TypeError):
        calculate_statistics({"value": [1, 2]})
