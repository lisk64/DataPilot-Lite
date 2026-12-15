# DataPilot Lite

一个使用 Python、Streamlit、Pandas、SQLite 和 Plotly 构建的本地数据分析应用。上传 CSV 后，可以在本机预览数据、导入 SQLite、执行只读 SQL、查看统计信息并生成图表。应用界面和操作提示均为中文。

## Project Introduction

DataPilot Lite 适合在 Windows 个人电脑上进行轻量级本地数据分析：

- 上传的数据和创建的 SQLite 数据库保存在本机。
- 不需要注册、登录、云服务器、AI API 或在线数据库。
- 支持从 CSV 读取数据到 SQL 查询、结果展示、统计和可视化的完整流程。
- 基于 Streamlit Session State 保留当前上传数据和最近一次查询结果。

## Features

- **CSV 上传与校验**：支持 `.csv` 文件，自动尝试 UTF-8（含 BOM）和 GB18030 编码；处理空文件、结构错误、重复列名、空列名和特殊字符。
- **数据预览**：显示前 10 行、总行数、总列数、缺失值、数值列数以及每列的数据类型。
- **SQLite 导入**：根据 CSV 动态建表；默认拒绝覆盖同名表，只有明确勾选覆盖选项后才替换旧数据。
- **事务保护**：先写入临时表，成功后再切换；导入失败会回滚，不留下半成品或破坏原表。
- **数据库浏览**：查看可用数据表、字段类型、非空约束、主键信息和部分表数据。
- **只读 SQL 查询**：支持单条 `SELECT` 和只读 `WITH` 查询，包括聚合、排序和递归表达式。
- **查询结果**：显示执行状态、错误信息、结果行列数、耗时和数据表；最多加载前 1000 行，超出时明确提示截断。
- **基础统计**：计算数值列的平均值、中位数、最小值、最大值和样本标准差。
- **数据可视化**：根据查询结果生成 Plotly 柱状图、折线图或饼图，并可选择 X 轴和 Y 轴字段。

## Technology Stack

| 技术 | 版本 | 用途 |
|---|---:|---|
| Python | 3.11+ | 应用语言，当前环境使用 3.13.14 |
| Streamlit | 1.68.0 | 本地 Web 界面 |
| Pandas | 3.1.2 | CSV 读取、数据预览和统计 |
| Plotly | 7.2.0 | 柱状图、折线图和饼图 |
| SQLite | Python 内置 | 本地数据库与只读查询 |
| pytest | 9.2.0 | 自动化测试 |
| Git / GitHub | - | 版本控制与源码托管 |

核心依赖固定在 [`requirements.txt`](requirements.txt) 中。

## Project Structure

```text
DataPilot Lite/
├── app.py
├── requirements.txt
├── README.md
├── .gitignore
├── backend/
│   ├── __init__.py
│   ├── data_loader.py
│   ├── database.py
│   └── query_executor.py
├── utils/
│   ├── __init__.py
│   ├── statistics.py
│   └── visualization.py
├── data/
│   └── .gitkeep
├── docs/
│   └── screenshots/
│       ├── overview.png
│       └── visualization.png
├── sample_data/
│   └── sample_sales.csv
└── tests/
    ├── test_data_loader.py
    ├── test_database.py
    ├── test_query_executor.py
    ├── test_statistics.py
    └── test_visualization.py
```

`data/` 中生成的数据库文件、虚拟环境、缓存和本地 CSV 已通过 `.gitignore` 排除。

## Installation Guide

环境要求：Windows、Python 3.11 或更高版本、可访问 PyPI。

在项目根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

如果虚拟环境中没有 pip，可以先运行：

```powershell
.\.venv\Scripts\python.exe -m ensurepip --upgrade
```

不需要 Docker、GPU、云数据库或额外部署步骤。

## How to Run

在项目根目录直接运行：

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

浏览器访问：

```text
http://localhost:8501
```

也可以先激活虚拟环境，再使用 Streamlit 命令：

```powershell
.\.venv\Scripts\Activate.ps1
streamlit run app.py
```

退出应用时在终端按 `Ctrl+C`。

## Usage Examples

### 1. 上传并导入示例 CSV

1. 在左侧“上传 CSV”区域上传 [`sample_data/sample_sales.csv`](sample_data/sample_sales.csv)。
2. 在“数据概览”查看 18 行、6 列、0 个缺失值和 3 个数值列。
3. 在“数据预览”“字段类型”“基础统计”标签之间切换。
4. 保持默认表名 `sample_sales`，点击“导入 SQLite”。
5. 在侧栏“可用数据表”看到 `sample_sales`，并在“数据库浏览”查看表结构和表数据。

### 2. 执行只读 SQL

在“SQL 查询编辑器”中输入并点击“执行查询”：

```sql
SELECT * FROM sample_sales LIMIT 10;
```

按地区汇总销售额和销量：

```sql
SELECT
    region,
    SUM(revenue) AS total_revenue,
    SUM(units) AS units_sold
FROM sample_sales
GROUP BY region
ORDER BY total_revenue DESC;
```

使用只读公共表表达式：

```sql
WITH high_value AS (
    SELECT product, region, revenue
    FROM sample_sales
    WHERE revenue >= 1000
)
SELECT product, SUM(revenue) AS revenue
FROM high_value
GROUP BY product
ORDER BY revenue DESC;
```

以下语句会被拒绝，且不会修改数据库：

```sql
DELETE FROM sample_sales;
DROP TABLE sample_sales;
PRAGMA query_only = OFF;
```

一次只能执行一条 SQL 语句。

### 3. 生成图表

执行第二个聚合查询后，在“数据可视化”选择：

- **图表类型**：柱状图、折线图或饼图。
- **X 轴字段**：例如 `region`。
- **Y 轴字段**：例如 `total_revenue`，只列出数值字段。

查询结果为空、没有数值字段、字段选择不合法或饼图包含负数时，页面会显示中文错误提示。

## Screenshots

### 数据概览

![DataPilot Lite 数据概览](docs/screenshots/overview.png)

### SQL 查询与数据可视化

![DataPilot Lite SQL 查询与柱状图](docs/screenshots/visualization.png)

## Testing

运行全部自动化测试：

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

当前 pytest 共 97 项测试，覆盖：

- CSV 编码、列名规范化、缺失值与异常文件。
- SQLite 导入、Schema、预览、重名保护和事务回滚。
- 只读 SQL 白名单、绕过尝试、多语句拒绝、结果截断和数据库文件不变性。
- 数据统计、图表生成、非法图表输入及同列作为 X/Y 轴。

另外使用 Streamlit `AppTest` 和真实无头 Edge 验证了上传、导入、查询、结果持久化、空结果、截断、三种图表交互以及中文界面截图流程。

## Security and Privacy

- 所有应用逻辑和数据均在本机运行。
- SQL 查询使用只读 URI、`PRAGMA query_only` 和 SQLite authorizer 三层保护。
- 安全检查不依赖敏感词字符串匹配；注释或字符串中的 `DELETE` 等文字不会被误判。
- 写操作、DDL、PRAGMA、ATTACH/DETACH、多语句和危险函数会被拒绝。
- 表名经过合法性校验，动态标识符使用 SQLite 引号规则。
- 上传文件仅作为数据处理，不执行其中内容。
- 本地数据库和私人数据不应提交到 GitHub；`.gitignore` 已排除数据库与环境文件。

## Limitations

- 面向普通个人电脑上的小型和中型 CSV 数据。
- CSV 按逗号分隔读取；编码自动尝试 UTF-8 和 GB18030。
- 表名仅允许英文字母、数字和下划线，且不能以数字开头或使用 `sqlite_` 前缀。
- 查询结果最多展示前 1000 行，完整大结果应在 SQL 中使用筛选、排序或 `LIMIT`。
- 图表直接使用查询结果，不自动执行额外聚合或智能图表推荐。
- 仅支持单表数据集导入，不提供账号、云端协作或 AI 分析。
