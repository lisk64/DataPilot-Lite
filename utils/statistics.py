"""Basic descriptive statistics for uploaded datasets."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
from pandas.api import types as pandas_types


_STATISTIC_COLUMNS = [
    "数值列",
    "平均值",
    "中位数",
    "最小值",
    "最大值",
    "标准差",
]


@dataclass(frozen=True)
class DatasetStatistics:
    """Summary values displayed in the data overview."""

    total_rows: int
    total_columns: int
    missing_values: int
    numeric_columns: tuple[str, ...]
    basic_statistics: pd.DataFrame


def get_numeric_columns(dataframe: pd.DataFrame) -> list[str]:
    """Return real numeric columns while excluding booleans and complex values."""

    if not isinstance(dataframe, pd.DataFrame):
        raise TypeError("dataframe must be a Pandas DataFrame")
    return [
        str(column)
        for column in dataframe.columns
        if pandas_types.is_numeric_dtype(dataframe[column].dtype)
        and not pandas_types.is_bool_dtype(dataframe[column].dtype)
        and not pandas_types.is_complex_dtype(dataframe[column].dtype)
    ]


def calculate_statistics(dataframe: pd.DataFrame) -> DatasetStatistics:
    """Calculate dataset counts and summary statistics without mutating data."""

    if not isinstance(dataframe, pd.DataFrame):
        raise TypeError("dataframe must be a Pandas DataFrame")

    numeric_columns = get_numeric_columns(dataframe)
    rows: list[dict[str, object]] = []
    for column in numeric_columns:
        series = dataframe[column]
        rows.append(
            {
                "数值列": column,
                "平均值": series.mean(),
                "中位数": series.median(),
                "最小值": series.min(),
                "最大值": series.max(),
                "标准差": series.std(),
            }
        )

    basic_statistics = pd.DataFrame(rows, columns=_STATISTIC_COLUMNS)
    return DatasetStatistics(
        total_rows=len(dataframe),
        total_columns=len(dataframe.columns),
        missing_values=int(dataframe.isna().sum().sum()),
        numeric_columns=tuple(numeric_columns),
        basic_statistics=basic_statistics,
    )
