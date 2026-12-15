"""CSV loading, validation, and column-name normalization."""

from __future__ import annotations

import csv
import io
import re
import warnings
from dataclasses import dataclass
from pathlib import Path

import pandas as pd


SUPPORTED_ENCODINGS = ("utf-8-sig", "gb18030")


class DataLoadError(ValueError):
    """Raised when an uploaded CSV cannot be safely loaded."""


@dataclass(frozen=True)
class LoadedCSV:
    """A validated dataset ready for preview and database import."""

    dataframe: pd.DataFrame
    encoding: str
    renamed_columns: tuple[tuple[str, str], ...]


def _normalize_column_name(name: object, position: int, used_names: set[str]) -> str:
    """Return a readable SQLite-safe name that is unique within the dataset."""

    original = "" if pd.isna(name) else str(name).strip()
    normalized = "".join(
        character if (character.isalnum() or character == "_") else "_"
        for character in original
    )
    normalized = re.sub(r"_+", "_", normalized).strip("_")[:80]

    if not normalized:
        normalized = f"column_{position}"
    elif normalized[0].isdigit():
        normalized = f"col_{normalized}"

    candidate = normalized
    suffix = 2
    while candidate.casefold() in used_names:
        candidate = f"{normalized}_{suffix}"
        suffix += 1

    used_names.add(candidate.casefold())
    return candidate


def _extract_original_columns(decoded_text: str, fallback: list[object]) -> list[object]:
    """Read raw headers before Pandas de-duplicates them."""

    try:
        first_row = next(csv.reader(io.StringIO(decoded_text)), None)
    except (csv.Error, StopIteration):
        first_row = None

    if first_row and len(first_row) == len(fallback):
        return list(first_row)
    return list(fallback)


def _validate_csv_structure(decoded_text: str) -> None:
    """Reject malformed quoting and rows whose width differs from the header."""

    try:
        rows = [
            row
            for row in csv.reader(io.StringIO(decoded_text), strict=True)
            if row
        ]
    except csv.Error as exc:
        raise DataLoadError("CSV 格式不正确，请检查引号和分隔符。") from exc

    if not rows:
        raise DataLoadError("CSV 文件为空，请上传包含表头和数据的文件。")

    expected_columns = len(rows[0])
    if expected_columns == 0 or any(len(row) != expected_columns for row in rows[1:]):
        raise DataLoadError("CSV 的列数与表头不一致，请检查文件格式。")


def _read_with_encoding(data: bytes, encoding: str) -> pd.DataFrame:
    try:
        decoded_text = data.decode(encoding, errors="strict")
    except UnicodeDecodeError as exc:
        raise DataLoadError(f"文件无法使用 {encoding} 编码读取。") from exc

    if not decoded_text.strip():
        raise DataLoadError("CSV 文件为空，请上传包含表头和数据的文件。")

    _validate_csv_structure(decoded_text)

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", pd.errors.ParserWarning)
            dataframe = pd.read_csv(
                io.BytesIO(data),
                encoding=encoding,
                encoding_errors="strict",
                low_memory=False,
            )
    except pd.errors.EmptyDataError as exc:
        raise DataLoadError("CSV 文件为空，请上传包含表头和数据的文件。") from exc
    except UnicodeDecodeError as exc:
        raise DataLoadError(f"文件无法使用 {encoding} 编码读取。") from exc
    except pd.errors.ParserError as exc:
        raise DataLoadError("CSV 格式不正确，请检查分隔符和每行的列数。") from exc
    except pd.errors.ParserWarning as exc:
        raise DataLoadError("CSV 的列数与表头不一致，请检查文件格式。") from exc
    except (OSError, ValueError) as exc:
        raise DataLoadError("CSV 文件读取失败，请确认文件内容有效。") from exc

    if dataframe.empty or len(dataframe.columns) == 0:
        raise DataLoadError("CSV 文件没有可导入的数据行。")

    return dataframe


def load_csv(
    data: bytes,
    filename: str,
    encoding: str | None = None,
) -> LoadedCSV:
    """Validate and load CSV bytes without executing uploaded content.

    When ``encoding`` is omitted, UTF-8 (including BOM) is tried before
    GB18030. Column names are normalized deterministically so they can be
    queried and safely quoted in SQLite.
    """

    if Path(filename).suffix.lower() != ".csv":
        raise DataLoadError("仅支持扩展名为 .csv 的文件。")
    if not data:
        raise DataLoadError("CSV 文件为空，请上传包含表头和数据的文件。")

    if encoding is not None:
        encodings = (encoding,)
    else:
        encodings = SUPPORTED_ENCODINGS

    dataframe: pd.DataFrame | None = None
    loaded_encoding = ""
    last_encoding_error: DataLoadError | None = None
    for candidate_encoding in encodings:
        try:
            dataframe = _read_with_encoding(data, candidate_encoding)
            loaded_encoding = candidate_encoding
            break
        except DataLoadError as exc:
            if "编码" not in str(exc):
                raise
            last_encoding_error = exc

    if dataframe is None:
        raise DataLoadError(
            "CSV 编码无法识别，请使用 UTF-8 或 GB18030 编码保存文件后重试。"
        ) from last_encoding_error

    decoded_text = data.decode(loaded_encoding, errors="strict")
    original_columns = _extract_original_columns(decoded_text, list(dataframe.columns))

    used_names: set[str] = set()
    cleaned_columns: list[str] = []
    renames: list[tuple[str, str]] = []
    for position, original_name in enumerate(original_columns, start=1):
        cleaned_name = _normalize_column_name(original_name, position, used_names)
        cleaned_columns.append(cleaned_name)
        display_original = (
            ""
            if original_name is None or pd.isna(original_name)
            else str(original_name).strip()
        )
        if display_original != cleaned_name:
            renames.append((display_original, cleaned_name))

    dataframe.columns = cleaned_columns
    return LoadedCSV(
        dataframe=dataframe,
        encoding=loaded_encoding,
        renamed_columns=tuple(renames),
    )
