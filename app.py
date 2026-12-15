"""DataPilot Lite Streamlit application."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from backend.data_loader import DataLoadError, load_csv
from backend.database import (
    Database,
    DatabaseError,
    suggest_table_name,
)
from backend.query_executor import (
    DEFAULT_MAX_ROWS,
    QueryError,
    QueryExecutor,
)
from utils.statistics import calculate_statistics, get_numeric_columns
from utils.runtime import get_database_path
from utils.visualization import (
    CHART_TYPE_LABELS,
    CHART_TYPES,
    VisualizationError,
    create_chart,
)


PROJECT_ROOT = Path(__file__).resolve().parent
DATABASE_PATH = get_database_path(PROJECT_ROOT)
PREVIEW_ROWS = 100


def render_sidebar(tables: list[str]) -> tuple[Any | None, str | None]:
    with st.sidebar:
        st.title("DataPilot Lite")
        st.caption("本地 CSV 数据分析工具")
        st.divider()
        st.header("上传 CSV")
        uploaded_file = st.file_uploader(
            "选择 CSV 文件",
            type=["csv"],
            help="数据仅在本机处理和保存。",
        )
        st.divider()
        st.header("可用数据表")
        if tables:
            for table_name in tables:
                st.write(f"- {table_name}")
        else:
            st.caption("尚无已导入的数据表。")

        selected_table = None
        if tables:
            selected_table = st.selectbox("查看数据库表", tables)

        st.divider()
        st.header("数据库信息")
        st.caption(f"数据库：`data/{DATABASE_PATH.name}`")
        st.caption(f"本地数据表：{len(tables)} 个")

    return uploaded_file, selected_table


def render_uploaded_dataset(
    database: Database,
    uploaded_file: Any,
    tables: list[str],
) -> None:
    content = uploaded_file.getvalue()
    try:
        loaded = load_csv(content, uploaded_file.name)
    except DataLoadError as exc:
        st.error(str(exc))
        return

    frame = loaded.dataframe
    upload_id = hashlib.sha256(content).hexdigest()[:12]
    statistics = calculate_statistics(frame)
    st.subheader("数据概览")
    st.caption(f"文件：{uploaded_file.name} · 编码：{loaded.encoding}")
    row1, row2, row3, row4 = st.columns(4)
    row1.metric("总行数", f"{statistics.total_rows:,}")
    row2.metric("总列数", f"{statistics.total_columns:,}")
    row3.metric("缺失值", f"{statistics.missing_values:,}")
    row4.metric("数值列", f"{len(statistics.numeric_columns):,}")

    if loaded.renamed_columns:
        with st.expander(f"已自动规范 {len(loaded.renamed_columns)} 个列名"):
            for original, cleaned in loaded.renamed_columns:
                st.code(f"{original or '（空列名）'}  →  {cleaned}", language=None)

    preview_tab, type_tab, statistics_tab = st.tabs(
        ["数据预览", "字段类型", "基础统计"]
    )
    with preview_tab:
        st.dataframe(frame.head(10), hide_index=True)
        st.caption(
            f"显示前 {min(10, statistics.total_rows)} 行，"
            f"共 {statistics.total_rows:,} 行。"
        )
    with type_tab:
        type_table = pd.DataFrame(
            {
                "字段": frame.columns,
                "数据类型": [str(dtype) for dtype in frame.dtypes],
            }
        )
        st.dataframe(type_table, hide_index=True)
    with statistics_tab:
        if statistics.basic_statistics.empty:
            st.info("当前数据集不包含数值字段。")
        else:
            st.dataframe(statistics.basic_statistics, hide_index=True)
            st.caption("统计时忽略缺失值；标准差使用样本标准差。")

    st.subheader("导入 SQLite")
    suggested_name = suggest_table_name(uploaded_file.name)
    table_name_key = f"table_name_{upload_id}"
    st.session_state.setdefault(table_name_key, suggested_name)
    table_name = st.text_input(
        "新表名",
        key=table_name_key,
        help="使用英文字母、数字和下划线，且不能以数字开头。",
    ).strip()

    overwrite_key = f"overwrite_{upload_id}"
    overwrite = st.checkbox(
        "允许覆盖同名表",
        key=overwrite_key,
        help="默认不覆盖。只有勾选此项后才会替换同名表中的旧数据。",
    )
    if table_name in tables and overwrite:
        st.warning(f"导入后将替换表 {table_name} 中的现有数据。")

    if st.button(
        "覆盖并导入" if overwrite else "导入 SQLite",
        key=f"import_{upload_id}",
        type="primary",
    ):
        try:
            imported_rows = database.import_dataframe(
                frame,
                table_name,
                overwrite=overwrite,
            )
        except DatabaseError as exc:
            st.error(str(exc))
        else:
            st.session_state["import_notice"] = (
                f"已成功将 {imported_rows:,} 行导入表 {table_name}。"
            )
            st.rerun()


def render_table_explorer(database: Database, table_name: str | None) -> None:
    st.divider()
    st.subheader("数据库浏览")
    if table_name is None:
        st.info("导入 CSV 后，可在这里查看数据库表结构和数据。")
        return

    st.markdown(f"**当前表：`{table_name}`**")
    schema_tab, data_tab = st.tabs(["表结构", "表数据"])
    try:
        columns = database.get_schema(table_name)
        preview = database.preview_table(table_name, limit=PREVIEW_ROWS)
    except DatabaseError as exc:
        st.error(str(exc))
        return

    with schema_tab:
        schema_frame = pd.DataFrame(
            [
                {
                    "字段": column.name,
                    "类型": column.data_type,
                    "非空": column.not_null,
                    "主键": column.primary_key,
                }
                for column in columns
            ]
        )
        st.dataframe(schema_frame, hide_index=True)
    with data_tab:
        st.dataframe(preview, hide_index=True)
        st.caption(f"最多显示前 {PREVIEW_ROWS} 行。")


def render_sql_workspace(tables: list[str], selected_table: str | None) -> None:
    st.divider()
    st.subheader("SQL 查询编辑器")
    if not tables:
        st.info("请先上传 CSV 并导入 SQLite，然后才能执行 SQL 查询。")
        return

    if "sql_query" not in st.session_state:
        first_table = selected_table or tables[0]
        st.session_state["sql_query"] = f"SELECT * FROM {first_table} LIMIT 10;"

    sql = st.text_area(
        "SQL 查询",
        key="sql_query",
        height=170,
        help="仅支持单条只读 SELECT 或 WITH 查询。",
        placeholder="SELECT * FROM table_name LIMIT 10;",
    )

    if st.button("执行查询", key="execute_query", type="primary"):
        executor = QueryExecutor(DATABASE_PATH)
        try:
            result = executor.execute(sql)
        except QueryError as exc:
            st.session_state["query_result"] = None
            st.session_state["query_error"] = str(exc)
        else:
            st.session_state["query_result"] = result
            st.session_state["query_error"] = None

    query_error = st.session_state.get("query_error")
    result = st.session_state.get("query_result")
    if query_error:
        st.error(query_error)
        return
    if result is None:
        st.caption("输入 SQL 后点击“执行查询”查看结果。")
        return

    row1, row2, row3 = st.columns(3)
    row1.metric("结果行数", f"{result.row_count:,}")
    row2.metric("结果列数", f"{result.column_count:,}")
    row3.metric("执行耗时", f"{result.elapsed_ms:.1f} ms")

    if result.truncated:
        st.warning(
            f"查询结果超过 {DEFAULT_MAX_ROWS:,} 行，仅加载并显示前 "
            f"{result.row_count:,} 行。请在 SQL 中使用 WHERE、ORDER BY 或 LIMIT 缩小结果。"
        )
    if result.row_count == 0:
        st.info("查询执行成功，但没有返回任何数据行。")
    else:
        st.success(
            f"查询成功，返回 {result.row_count:,} 行、{result.column_count:,} 列。"
        )
    st.dataframe(result.dataframe, hide_index=True)


def render_visualization() -> None:
    st.divider()
    st.subheader("数据可视化")
    result = st.session_state.get("query_result")
    if result is None:
        st.info("请先执行一次成功的只读 SQL 查询，然后选择图表类型和坐标字段。")
        return

    frame = result.dataframe
    if frame.empty:
        st.info("当前查询结果为空，没有可用于绘图的数据。")
        return

    columns = [str(column) for column in frame.columns]
    numeric_columns = get_numeric_columns(frame)
    if not numeric_columns:
        st.info("当前查询结果不包含数值字段，无法生成图表。")
        return

    if st.session_state.get("chart_type") not in CHART_TYPES:
        st.session_state["chart_type"] = CHART_TYPES[0]
    if st.session_state.get("chart_x") not in columns:
        st.session_state["chart_x"] = columns[0]
    if st.session_state.get("chart_y") not in numeric_columns:
        st.session_state["chart_y"] = numeric_columns[0]

    type_col, x_col, y_col = st.columns(3)
    with type_col:
        chart_type = st.selectbox(
            "图表类型",
            CHART_TYPES,
            key="chart_type",
            format_func=lambda value: CHART_TYPE_LABELS[value],
        )
    with x_col:
        x_column = st.selectbox("X 轴字段", columns, key="chart_x")
    with y_col:
        y_column = st.selectbox("Y 轴字段", numeric_columns, key="chart_y")

    try:
        figure = create_chart(frame, chart_type, x_column, y_column)
    except VisualizationError as exc:
        st.error(str(exc))
        return
    st.plotly_chart(figure, width="stretch", key="query_chart")


def main() -> None:
    st.set_page_config(
        page_title="DataPilot Lite",
        page_icon="📊",
        layout="wide",
    )
    database = Database(DATABASE_PATH)
    tables = database.list_tables()
    notice = st.session_state.pop("import_notice", None)

    uploaded_file, selected_table = render_sidebar(tables)

    st.title("DataPilot Lite")
    st.caption("上传 CSV，在本地使用 SQLite 和可视化探索数据。")
    if notice:
        st.success(notice)

    if uploaded_file is None:
        st.info("请从左侧上传一个 `.csv` 文件开始分析。")
    else:
        render_uploaded_dataset(database, uploaded_file, tables)

    render_sql_workspace(tables, selected_table)
    render_visualization()
    render_table_explorer(database, selected_table)


if __name__ == "__main__":
    main()
