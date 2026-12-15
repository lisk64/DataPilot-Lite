import pandas as pd
import pytest

from backend.data_loader import DataLoadError, load_csv


def test_loads_utf8_bom_csv_and_reports_basic_info():
    content = "region,revenue\n华东,120.5\n华北,80\n".encode("utf-8-sig")

    loaded = load_csv(content, "sales.csv")

    assert loaded.encoding == "utf-8-sig"
    assert loaded.renamed_columns == ()
    assert loaded.dataframe.shape == (2, 2)
    assert loaded.dataframe.columns.tolist() == ["region", "revenue"]
    assert loaded.dataframe.loc[0, "region"] == "华东"
    assert loaded.dataframe.loc[0, "revenue"] == pytest.approx(120.5)


def test_falls_back_to_gb18030_for_chinese_csv():
    content = "地区,销售额\n华东,120\n华北,80\n".encode("gb18030")

    loaded = load_csv(content, "sales.csv")

    assert loaded.encoding == "gb18030"
    assert loaded.dataframe.columns.tolist() == ["地区", "销售额"]
    assert loaded.dataframe.loc[1, "地区"] == "华北"


def test_normalizes_invalid_and_duplicate_column_names():
    content = "销售额（元）,order id,order id,123,\n1,2,3,4,5\n".encode("utf-8")

    loaded = load_csv(content, "sales.csv")

    assert loaded.dataframe.columns.tolist() == [
        "销售额_元",
        "order_id",
        "order_id_2",
        "col_123",
        "column_5",
    ]
    assert len(loaded.renamed_columns) == 5
    assert ("order id", "order_id") in loaded.renamed_columns
    assert ("order id", "order_id_2") in loaded.renamed_columns


def test_treats_dangerous_header_text_as_plain_column_name():
    content = 'x); DROP TABLE sales;--,value\n1,2\n'.encode("utf-8")

    loaded = load_csv(content, "unsafe.csv")

    assert loaded.dataframe.columns[0] == "x_DROP_TABLE_sales"
    assert loaded.dataframe.shape == (1, 2)


def test_preserves_missing_values_as_nan():
    content = "name,amount\nA,\nB,20\n".encode("utf-8")

    loaded = load_csv(content, "missing.csv")

    assert pd.isna(loaded.dataframe.loc[0, "amount"])
    assert loaded.dataframe.loc[1, "amount"] == 20


@pytest.mark.parametrize(
    ("content", "filename", "message"),
    [
        (b"a,b\n1,2\n", "data.txt", "仅支持"),
        (b"", "data.csv", "为空"),
        (b"  \n\n", "data.csv", "为空"),
        (b"a,b\n", "data.csv", "没有可导入"),
        (b"a,b\n1,2,3\n", "data.csv", "格式"),
    ],
)
def test_rejects_invalid_files(content, filename, message):
    with pytest.raises(DataLoadError, match=message):
        load_csv(content, filename)


def test_reports_unknown_encoding_for_explicit_invalid_bytes():
    content = b"name,value\nA,1\n\xff\xfe"

    with pytest.raises(DataLoadError, match="编码"):
        load_csv(content, "data.csv", encoding="ascii")


def test_does_not_modify_input_bytes():
    content = "a,b\n1,2\n".encode("utf-8")
    original = bytes(content)

    load_csv(content, "data.csv")

    assert content == original
