<div align="center">

[English](README.md) | **简体中文**

</div>

# FinTech Research Skills

一套基于可复用 AI Skills 与 Python 构建的模块化、离线优先（Offline-First）金融研究工具包。

**快速导航：** [Skill 契约文档](skills/) · [架构总览](docs/architecture_overview.md) · [贡献指南](CONTRIBUTING.md) · [数据许可说明](DATA_LICENSE.md)

---

## 1. 项目概述

**FinTech Research Skills** 提供四个面向确定性、可审计金融研究的可复用 AI Skills：

1. **Financial Calculator（金融计算器）** —— 提供结果可审计的确定性金融计算。
2. **Financial Statement Analyzer（财务报表分析器）** —— 实现财务报表与年度报告的提取、标准化、校验与分析。
3. **Stock Comparison（股票对比分析）** —— 支持美股及港股上市公司的基本面、估值、历史表现与风险对比。
4. **Financial Research Assistant（金融研究助手）** —— 面向底层 Skills 的离线工作流编排、证据追踪、结果核验与报告生成。

### 语义理解与数值计算的分离

本项目严格解耦了自然语言理解与数值计算执行：

- **宿主大语言模型（Host LLM / Assistant）：** 负责理解自然语言请求、选择合适的 Skill 或构建研究计划、收集明确的用户输入，并对经过校验的结果进行解读。
- **Python 计算引擎：** 负责执行数值计算、文档解析、数据标准化、输入校验、财务分析、工作流编排以及证据追踪。

所有 Python 包均**不包含任何 LLM 逻辑**，也**无需任何 LLM API 密钥**。它们不会发起网络请求，不抓取实时市场数据，也不下载财务报告。全部运行时代码均在严格离线环境下基于用户提供的本地数据执行。

---

## 2. 核心特性

- **56 项已注册金融计算：** 涵盖货币时间价值、公司金融、投资估值、债券估值（付息日模型与结算日模型）、财务比率以及投资组合与风险分析。
- **多格式、多准则财报分析：** 支持解析英文、繁体中文及简体中文的文本型 PDF、Excel（`.xlsx` / `.xlsm`）、CSV/TSV 及 JSON 输入，覆盖 US GAAP、HKFRS、IFRS 以及 CAS 基线准则。
- **逐值溯源与校验：** 为每一项提取的财报数据记录来源页码或工作表、原始科目名称与数值、映射方式、符号调整及衍生字段输入，并提供会计恒等式校验。
- **多公司对比分析：** 支持基本面、估值、历史表现与风险四大维度的 35 项已注册指标，结合显式汇率记录（FX records）以及用户提供的市场快照与历史价格数据进行对比。
- **基于证据的研究报告：** 内置确定性研究流水线，配备证据注册表（`EV###` 记录）、经核验的发现项（`F###`）、结构化 JSON 输出及 Markdown 报告模板。
- **显式非计算状态标识：** 当指标无法计算时，明确返回 `skipped`、`incomplete`、`not_comparable` 或 `invalid_input` 状态及原因，绝不使用静默默认值或编造数据。
- **可复现的合成示例与测试：** 内置合成数据集与完整测试套件，无需依赖第三方金融数据即可在本地复现运行。

---

## 3. 系统架构

本仓库在 `skills/<skill>/scripts/` 目录下组织为四个标准 Python 包。Skill 之间的复用通过轻量适配器（thin adapters）直接导入公开 Python API 实现——不存在专有的 Skill 间调用协议，且任何 Skill 均不重复复制其他 Skill 的计算公式、解析器或标准化规则。

| 层级 | 职责 |
| :--- | :--- |
| **宿主 LLM / 助手** | 理解用户请求、选择 Skill 或制定研究计划、收集显式输入并解读经校验的结果。 |
| **Skill 文档（`SKILL.md`、`references/`）** | 定义各 Skill 的调用条件、输入/输出契约、数据规范及已知局限性。 |
| **Python Skill 包** | 执行输入校验、数值计算、文档解析、数据标准化、财务分析、证据追踪与报告渲染。 |

```mermaid
flowchart TD
    FRA["Financial Research Assistant<br/>(金融研究助手)"]
    SC["Stock Comparison<br/>(股票对比分析)"]
    FSA["Financial Statement Analyzer<br/>(财务报表分析器)"]
    CALC["Financial Calculator<br/>(金融计算器)"]

    FRA -->|"CalculatorAdapter"| CALC
    FRA -->|"ComparisonAdapter"| SC
    FRA -->|"StatementAdapter -> FinancialAdapter"| SC
    SC -->|"FinancialAdapter"| FSA
    SC -->|"CalculatorAdapter"| CALC
    FSA -->|"analysis/calculator_adapter.py"| CALC
```

### 依赖层级

- **Financial Calculator** 位于最底层，仅依赖 Python 标准库，无任何内部 Skill 依赖。
- **Financial Statement Analyzer** 通过 `analysis/calculator_adapter.py` 调用 Financial Calculator 计算已注册的财务比率。
- **Stock Comparison** 调用 Financial Statement Analyzer 完成财报提取、标准化、校验、比率与趋势分析，并调用 Financial Calculator 计算已注册指标与风险统计量。
- **Financial Research Assistant** 调用 Financial Calculator 与 Stock Comparison 的公开 Python API，并通过 Stock Comparison 的公开 `FinancialAdapter` 访问 Financial Statement Analyzer。

详细的执行流程、接口契约与扩展点请参阅 [`docs/architecture_overview.md`](docs/architecture_overview.md)。

---

## 4. Skills 概览

| Skill | 核心职责 | CLI 入口 | 完整契约 |
| :--- | :--- | :--- | :--- |
| **Financial Calculator** | 基于显式输入执行确定性、可审计的金融计算 | `skills/financial-calculator/scripts/calculate.py` | [`SKILL.md`](skills/financial-calculator/SKILL.md) |
| **Financial Statement Analyzer** | 提取、标准化、校验并分析财务报表与年度报告 | `skills/financial-statement-analyzer/scripts/analyze.py` | [`SKILL.md`](skills/financial-statement-analyzer/SKILL.md) |
| **Stock Comparison** | 对比两家及以上公司的基本面、估值、历史表现与风险 | `skills/stock-comparison/scripts/compare.py` | [`SKILL.md`](skills/stock-comparison/SKILL.md) |
| **Financial Research Assistant** | 规划并执行研究工作流、记录证据、核验发现并生成报告 | `skills/financial-research-assistant/scripts/research.py` | [`SKILL.md`](skills/financial-research-assistant/SKILL.md) |

- **Financial Calculator：** 提供 56 项计算，覆盖货币时间价值、公司金融、投资估值、债券估值、财务比率以及投资组合与风险。每次调用均返回标准化的 JSON 封装结构，包含 `inputs`、`result`、`units`、`formula` 与 `assumptions`。利率默认采用小数表示（例如 8% 写作 `0.08`），仅当显式指定 `rate_unit="percent"` 时才将百分比转换为小数。详见 [`conventions.md`](skills/financial-calculator/references/conventions.md) 与 [`formulas.md`](skills/financial-calculator/references/formulas.md)。
- **Financial Statement Analyzer：** 自动定位主利润表、资产负债表与现金流量表；依据文档披露信息识别会计准则；标准化科目名称、正负号、量纲单位、币种与报告期；校验会计恒等式；计算财务比率、趋势与确定性观察结论；并输出结构化 JSON 或包含 10 个章节的 Markdown 报告。详见 [`financial_schema.md`](skills/financial-statement-analyzer/references/financial_schema.md) 与 [`accounting_conventions.md`](skills/financial-statement-analyzer/references/accounting_conventions.md)。
- **Stock Comparison：** 支持在 `fundamentals`、`historical_performance` 或 `auto` 模式下对比两家及以上公司。每项指标均附带状态字段，未计算时明确说明原因。输出结构化 JSON 及包含 12 个章节的 Markdown 报告，并附带显式的币种、报告期、会计基础与数据许可说明。详见 [`data_schema.md`](skills/stock-comparison/references/data_schema.md) 与 [`valuation_conventions.md`](skills/stock-comparison/references/valuation_conventions.md)。
- **Financial Research Assistant：** 通过五项已注册能力支持五类研究任务（`financial_calculation`、`company_analysis`、`company_comparison`、`historical_performance`、`comprehensive_research`）。负责校验 JSON 研究计划、执行确定性步骤、记录证据、对照证据核验发现项，并渲染严格 JSON 或推荐的 15 章节 Markdown 报告。详见 [`task_types.md`](skills/financial-research-assistant/references/task_types.md) 与 [`orchestration.md`](skills/financial-research-assistant/references/orchestration.md)。

---

## 5. 快速开始

### 环境要求

- **Python 3.10 或更高版本** *（注：本次发布评审在 Python 3.13.14 环境下验证；该环境中未安装 Python 3.10–3.12 解释器。）*
- **Git**
- **依赖项（`requirements.txt`）：** `pypdf>=5.0`（运行时依赖，仅用于 PDF 文本提取）与 `pytest>=7.0`（测试依赖）。

### Windows (PowerShell)

```powershell
git clone https://github.com/tonyxianyuan/fintech-research-skills.git
cd fintech-research-skills
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest
python examples\demo.py
```

### Linux / macOS

```bash
git clone https://github.com/tonyxianyuan/fintech-research-skills.git
cd fintech-research-skills
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest
python examples/demo.py
```

> **Python 导入说明：** 本项目中的包未作为 Python 分发包安装。如需在 Python 中直接调用，请将对应的 `skills/<skill>/scripts/` 目录添加至 `sys.path`。`pytest.ini` 已为测试套件自动配置了全部四个 `scripts/` 目录。

运行 `examples/demo.py` 将打印 Financial Calculator Python API 的 JSON 输出示例，包括现金流 `[-100, 60, 60]` 的 NPV 与 IRR、多解 IRR 示例、WACC、债券定价、MIRR 及批量比率计算。

---

## 6. 使用示例

> *仓库内置的所有示例数据集均为合成数据，不代表真实公司、市场价格或财务报表。*

### 示例 1：Financial Calculator（WACC 计算）

**输入要求：** 无需文件；在请求中直接提供显式数值参数即可。

```bash
python skills/financial-calculator/scripts/calculate.py --input '{"calculation": "wacc", "inputs": {"equity_value": 600, "debt_value": 400, "cost_of_equity": 0.12, "cost_of_debt": 0.08, "tax_rate": 0.30}}'
```

- **已验证输出：** 返回包含 `ok: true`、`calculation: "wacc"`、`result.wacc: 0.0944`、`result.equity_weight: 0.6`、`result.debt_weight: 0.4`、`result.after_tax_cost_of_debt: 0.056`（浮点表示为 `0.055999999999999994`）以及 `units`、`formula` 和 `assumptions` 字段的 JSON 封装。
- **计算说明：** 60% 权益资本成本为 12%，40% 税前债务成本为 8%，税后债务成本为 `0.08 * (1 - 0.30) = 0.056`，因此 `WACC = 0.6 * 0.12 + 0.4 * 0.056 = 0.0944`（9.44%）。

**Python API 等效调用：**

```python
import sys
sys.path.insert(0, "skills/financial-calculator/scripts")
from financial_calculator import Calculator

print(Calculator.value("wacc", {
    "equity_value": 600,
    "debt_value": 400,
    "cost_of_equity": 0.12,
    "cost_of_debt": 0.08,
    "tax_rate": 0.30,
}))
```

### 示例 2：Financial Statement Analyzer

**输入要求：** `examples/stock-comparison/aaa_financials.json` —— 内置的合成标准化财报数据，对应虚构公司 “Alpha Demo Inc.”（US GAAP，美元，FY2025 与 FY2024）。

```bash
python skills/financial-statement-analyzer/scripts/analyze.py --input examples/stock-comparison/aaa_financials.json --ticker AAA --market US --format markdown --output fsa_report.md
```

- **已验证输出：** 退出码为 `0`，并输出 JSON 状态行 `{"ok": true, "format": "markdown", "output": "fsa_report.md"}`。生成的文件遵循 10 章节 Markdown 分析模板。若省略 `--output`，命令将把 Markdown 报告（或默认 `--format json` 下的 JSON）直接打印至标准输出（`stdout`）。
- **JSON 结果查验：** 在默认 `--format json` 下，已验证结果包含 `company.accounting_standard: "US GAAP"`、`company.reporting_currency: "USD"`、报告期 `FY2025` 与 `FY2024`、`ratios.FY2025.profitability.gross_margin.value: 0.4`（对应合成营业收入 1,000 与营业成本 600），以及 13 项校验中的 12 项通过、0 项失败、1 项警告与 0 项跳过。

### 示例 3：Financial Research Assistant（端到端流程）

**输入要求：** 研究计划文件 `examples/financial-research-assistant/comprehensive_research.json` 及其引用的 `examples/financial-research-assistant/data/` 目录下的合成文件（包含两家合成公司 `AAA` 与 `0700.HK` 的标准化财报、市场快照、历史价格、基准指数序列及一条显式 HKD/USD 汇率记录）。

```bash
python skills/financial-research-assistant/scripts/research.py --config examples/financial-research-assistant/comprehensive_research.json --format markdown --output research_report.md
```

- **已验证输出：** 退出码为 `0`，并输出 JSON 状态行，报告 `"status": "completed"`、`"format": "markdown"`、`"output"` 指向解析后的输出路径，且 `"missing_inputs": []`。生成的 Markdown 报告包含 15 个章节。
- **JSON 结果查验：** 使用 `--format json` 运行同一计划将生成完整结构化结果。在内置合成数据上，输出报告 `completed_modules: ["financial_analysis", "valuation_analysis", "historical_performance", "risk_analysis"]`、71 条证据记录、39 项发现以及 `verification.valid: true`。每一项定量发现均关联至数值一致的证据记录。

`examples/financial-research-assistant/` 目录下还提供其他内置计划：`calculation_wacc.json`、`company_analysis.json`、`company_comparison.json` 与 `historical_performance.json`。

---

## 7. 数据要求

本工具包不会自动下载股价、财务报告、基准指数或汇率，也不接入任何外部金融 API。用户必须自行提供本地数据；Python 分析引擎完全离线运行。

### 支持的输入格式

| 格式 | 说明 |
| :--- | :--- |
| **PDF** | 文本型年度报告与 10-K 申报文件（需安装 `pypdf`）。扫描版或纯图像 PDF 将直接以 `ocr_required` 拒绝，不执行 OCR 识别。 |
| **Excel** | `.xlsx` 与 `.xlsm`，通过标准库 OOXML 读取器解析（每个工作表对应一张报表）。不支持旧版 `.xls` 格式。 |
| **CSV / TSV** | 财务报表表格与市场数据，支持 UTF-8 或 GB18030 编码，以及逗号、分号或制表符分隔。 |
| **JSON** | 行式报表数据、预标准化财报载荷、市场快照、历史价格序列以及研究计划文件。 |

### 各 Skill 的数据需求

| Skill | 必需输入 | 可选输入 | 不使用 / 不抓取 |
| :--- | :--- | :--- | :--- |
| **Financial Calculator** | 用户或助手提供的显式计算参数 | 利率单位、复利频率、模型选项 | 市场数据、汇率、财务报告 |
| **Financial Statement Analyzer** | 每次分析提供一份财务报表文件 | 公司名称、股票代码、市场、币种覆盖、余额基准 | 市场价格、快照、汇率换算 |
| **Stock Comparison** | 财务报告（用于基本面与估值）；市场快照（用于估值）；历史价格（用于历史表现与风险） | 基准指数、`risk_free_rate`、显式汇率记录、远期 EPS 预测、许可元数据 | 实时价格、申报文件、自动汇率 |
| **Financial Research Assistant** | JSON 研究计划以及所选任务与模块所需的本地文件 | 基准指数、无风险利率、汇率记录、许可元数据、分析标志、输出格式 | 实时价格、申报文件、盈利预测、自动汇率 |

> **范围说明：** 仅做价格维度的历史表现分析时无需财务报表；仅做基本面分析时无需历史价格。计算夏普比率（Sharpe ratio）需用户提供无风险利率；计算 Beta 与相关性需提供基准价格序列；跨币种估值需提供显式汇率记录。

### 提供自有数据

1. 将本地数据集存放在仓库根目录的 `data/` 等目录中（`/data/` 已加入 `.gitignore`，防止误提交）。
2. 显式传入文件路径：Analyzer 使用 `--input`，Stock Comparison 配置使用 `financial_data` 与 `market_data`，Financial Research Assistant 计划使用 `financial_report` / `market_data`。
3. 在 Stock Comparison 配置中，相对路径基于配置文件所在目录解析。在 Financial Research Assistant 计划中，相对路径基于计划文件所在目录解析，且必须位于该目录树之内。
4. 请遵循各 Skill 的 `references/` 目录中定义的数据模式与规范（例如 `skills/stock-comparison/references/data_schema.md`）。

### 数据规范

- **币种：** 报表金额保持其原始报告币种，不进行自动换算。跨币种对比需显式指定 `comparison_currency` 并提供包含源币种、目标币种、汇率、日期及来源说明的用户汇率记录。存在冲突的币种覆盖将被拒绝。
- **报告期：** 无论源文件列顺序如何，报告期均统一规范为最新期在前。同比（YoY）对比要求相同的报告期类型且为连续财年。Stock Comparison 按报告期 ID 对齐公司；报告期不匹配时标记为 `not_comparable`。流量型估值倍数仅限年度报告期（不构建 TTM，也不对中期数据年化）。
- **金额单位：** 根据报表表头自动识别报告单位（千、百万等）并统一缩放。每股指标不作缩放。CAS 适配器不会自动缩放“万”为单位的金额。
- **会计准则：** 依据文档披露信息（而非股票代码或交易所）识别 US GAAP、HKFRS、IFRS 及 CAS 基线准则。不同准则间不进行转换；准则或会计基础不一致时会显式标记。
- **历史价格：** 默认使用收盘价（价格收益率，不含股息）；仅在显式开启 `use_adjusted_close` 时使用复权收盘价。缺失价格直接省略，不作前向填充。重复冲突日期、非正价格及无效日期会将该序列标记为 `invalid_input`。美股与港股交易日历差异通过共同交易日交集处理。收益率按当地交易币种计算，不剔除汇率影响。
- **缺失数据：** 缺失或不可用输入将产生明确的 `skipped`、`incomplete`、`not_comparable` 或 `invalid_input` 状态及原因说明。绝不凭空编造或静默填充默认值。

---

## 8. 技术设计

### 核心工程原则

- **模块化 Skills：** 每个 Skill 在 `skills/<skill>/` 下自包含，具备 `SKILL.md` 契约、`references/` 参考文档、CLI 入口与可导入的 Python 包。
- **可复用的公开 Python API：** 下游 Skill 通过轻量适配器调用上游公开类与函数，避免逻辑重复。
- **确定性执行：** 相同输入与选项始终产生相同输出——无随机性、无网络调用、无隐蔽模型行为。
- **结构化 JSON 接口：** 仅输出 JSON 兼容结果。Financial Calculator 采用标准结果封装（`calculation`、`inputs`、`result`、`units`、`formula`、`assumptions`），其余 Skills 返回携带 `schema_version` 的版本化结果对象。
- **严格输入校验：** 前置校验数据类型、数值范围、单位、币种、报告期与文件路径，返回带类型的结构化错误及文档化的 CLI 退出码。
- **溯源与证据追踪：** 提取的财报数值保留来源页码/工作表、原始科目/数值、映射方法与符号处理记录；Financial Research Assistant 将每项发现绑定至 `EV###` 证据记录。
- **离线优先运行时：** Python 包内部零网络访问、零行情 API、零网页抓取、零 LLM 调用。

### Financial Research Assistant 执行流水线

研究助手采用确定性、证据驱动的流水线：

```text
Research Plan (研究计划)
  -> Planner        校验 JSON 安全性、任务类型、字段、路径与输入；编译执行步骤
  -> Executor       通过适配器调用已注册能力；记录证据与发现项
  -> Validator      核验结果结构、证据 ID、发现项引用及数值一致性
  -> Report Builder 渲染结构化 JSON 或经核验的 Markdown 报告
```

#### 证据注册表与核验机制

**证据注册表（Evidence Registry）** 在执行阶段填充，并在报告渲染前接受审计：

- **`EV###` 证据记录：** 记录公司、指标、数值、单位、币种、报告期、状态、原因、公式、方法、计算器、输入、假设、局限性及来源溯源信息。
- **`F###` 发现项：** 引用已存在的证据记录。结构化数值引用必须与已记录的证据数值严格一致，且对比类发现必须覆盖该指标下的所有对比公司。
- **状态与假设约束：** 不完整、已跳过或不可比的证据仅能生成受限发现项。假设性内容必须显式标注 `type=hypothesis` 与 `status=hypothesis`。
- **核验门禁：** `verify_result()` 会拒绝 `NaN`/`Infinity`、断裂引用及覆盖率违规。一旦核验失败，JSON 与 Markdown 报告构建器均会抛出 `ReportVerificationError`。

#### 计划安全性与 CLI 退出码

未知字段、不支持的任务或分析类型、非有限数值、可调用对象、模块、表达式及 Shell 命令均会被严格拒绝。本地路径必须使用受支持的文件扩展名，且解析后必须位于 `base_dir`（CLI 模式下为计划文件所在目录）之内。

`research.py` 的 CLI 退出码：
- `0` —— `completed`（已完成）
- `1` —— `failed` 或无效配置
- `2` —— `needs_input`（缺少必要输入）
- `3` —— `partial`（部分完成）

---

## 9. 测试与验证

使用 `pytest` 运行测试套件：

```bash
python -m pytest
```

**最近一次已验证运行记录** *（2026-12-20 · Python 3.13.14 · pytest 9.2.0）*：

| 收集用例 (Collected) | 通过 (Passed) | 失败 (Failed) | 跳过 (Skipped) |
| :---: | :---: | :---: | :---: |
| 766 | 711 | 0 | 55 |

> *测试数量会随项目演进变化，请运行 `python -m pytest` 获取当前权威结果。被跳过的 55 项测试为可选的本地真实年报集成测试，除非在本地提供第三方测试夹具，否则默认跳过。*

### 测试套件结构

| 路径 | 覆盖范围 |
| :--- | :--- |
| `tests/test_*.py` | Financial Calculator 单元测试、参考值测试、求解器、CLI 及 Skill 结构测试 |
| `tests/fsa/` | Financial Statement Analyzer 解析、标准化、校验、分析与 CLI 测试（合成数据） |
| `tests/sc/` | Stock Comparison 加载器、标准化、基本面、估值、表现、风险、报告、CLI 及审计回归测试（合成数据） |
| `tests/fra/` | Financial Research Assistant 任务类型、校验、证据、报告、离线执行及发布修复测试（合成数据） |
| `tests/integration/` | 针对四份真实年报的可选本地集成测试（默认跳过） |

测试套件覆盖教科书及独立参考值、边界条件（零利率、奇异协方差矩阵、零方差组合、多 IRR 根）、无效输入、数值交叉核验（例如 IRR 处 NPV 为零、YTM 处债券价格等于市价）、会计恒等式、状态与溯源契约、JSON 安全性、CLI 契约以及 Skill 结构文档。

公开测试套件仅使用合成数据。可选的本地集成测试套件（`tests/integration/`）支持结合 SHA-256 校验和与显式 `--run-real-reports` 标志，使用本地提供的四份真实年报副本（Guardant Health、Tempus AI、腾讯控股及小米集团）及本地黄金基准文件（golden files）进行验证。由于这些报告与黄金基准文件不随本仓库分发，本次评审中未执行该组测试。

---

## 10. 已知局限性

### Financial Calculator
- 不提供市场数据访问、币种换算、通胀建模，亦不包含除 WACC 税盾之外的税务建模。缺失输入直接报错，不作估算。
- 债券模型仅限无含权、单币种、固定票息债券。不支持信用利差、嵌入式期权、除息期、结算延迟、工作日调整、30E/360 或 ISDA Actual/Actual 计日规则。
- 非常规现金流的精确 IRR 根隔离上限为 400 期（常规现金流无次数限制）。近重根会标记为 `ill_conditioned`，建议使用 `mirr` 作为稳定替代方案。
- DCF 与 DDM 使用年度现金流并支持可选 `mid_year_convention`；不提供季度或月度 DCF 模型。
- `cost_of_equity` 仅支持 CAPM、股利增长模型及债券收益率加风险溢价法，不包含多因子模型。

### Financial Statement Analyzer
- 仅解析主财务报表，不利用附注调整报告数值。不生成汇率换算、通胀调整、行业基准或综合健康评分。
- 扫描版或纯图像 PDF 需在分析前自行执行 OCR；旧版 `.xls` 文件需先转换为 `.xlsx` 或 CSV。
- 当缺乏上期可比余额时，平均余额类比率（ROA、ROE、杜邦分析、周转率）会被跳过；使用期末余额需显式指定 `--balance-basis ending`。
- 存货不可用时跳过 `quick_ratio`；`cash_conversion` 要求净利润为正；`total_debt` 不含租赁负债；部分推导得出的 `total_debt` 将标记为不完整（incomplete）。
- CAS 支持为常见科目的基线实现，未完整覆盖所有 CAS 列报差异；“万”为单位的数据不自动缩放。
- 观察结论是基于报告数据的确定性信号，不构成预测、舞弊指控或破产结论。

### Stock Comparison
- 严格离线：市场快照、历史价格、基准指数、盈利预测与汇率均由用户提供，不与实时行情或监管申报文件对账。
- 基本面对比要求对齐报告期 ID。报告期不匹配、会计基础或准则不同、缺少汇率记录会产生 `not_comparable` 或 `incomplete` 行；不执行会计准则转换。
- 不含稀释 EPS、多类别股份汇总、租赁负债调整或少数股东权益调整。当债务或现金缺失或仅部分推导时，企业价值（EV）标记为不完整；部分债务杠杆指标仅标记为不完整并附带暂定值。
- 估值计算将快照价格和股本与报告期财报数值结合；观测日期不同时会显式标记。流量型估值倍数仅限年度报告期（无 TTM 构建或中期年化）。
- 历史收益率默认采用当地交易币种与收盘价（复权收盘价为可选开启）。跨币种收益率不作汇率折算，相关性与 Beta 基于共同交易日的本币简单收益率计算。

### Financial Research Assistant
- 仅执行离线编排，完全继承底层各 Skill 的假设与局限性。
- 单公司分析仅限于财务报表类别。估值与历史表现分析需两家及以上公司（因 Stock Comparison 至少需要两家公司）。
- 每个 `financial_calculation` 计划执行一项已注册的 Financial Calculator 计算。
- 发现项是基于证据的确定性陈述与事实性相对观察，不构成预测、评级或投资建议。假设必须显式标注。
- Markdown 核验检查结构化证据、引用、数值、覆盖率与状态，不审计外部助手生成的无约束自然语言文本。

---

## 11. 项目结构

```text
.
├── README.md
├── LICENSE                              # 原创项目代码的 MIT 许可证
├── DATA_LICENSE.md                      # 第三方数据与输出边界说明
├── CONTRIBUTING.md
├── PUBLICATION_MANIFEST.md              # 发布包含/排除清单说明
├── requirements.txt                     # pypdf（运行时）与 pytest（测试）
├── pytest.ini                           # 测试路径与 Skill pythonpath 配置
├── docs/
│   └── architecture_overview.md         # Skill 依赖关系、流程与扩展点
├── skills/
│   ├── financial-calculator/
│   │   ├── SKILL.md
│   │   ├── references/                  # 规范、公式、比率定义
│   │   └── scripts/
│   │       ├── calculate.py             # JSON 输入 / JSON 输出 CLI
│   │       └── financial_calculator/
│   ├── financial-statement-analyzer/
│   │   ├── SKILL.md
│   │   ├── agents/ui_metadata.yaml
│   │   ├── assets/report_template.md
│   │   ├── references/                  # 数据模式、会计规范、映射、方法、输出
│   │   └── scripts/
│   │       ├── analyze.py               # CLI：输出 JSON 或 Markdown
│   │       └── financial_statement_analyzer/
│   ├── stock-comparison/
│   │   ├── SKILL.md
│   │   ├── agents/ui_metadata.yaml
│   │   ├── assets/comparison_report_template.md
│   │   ├── references/                  # 数据模式、估值规范、方法、数据使用
│   │   └── scripts/
│   │       ├── compare.py               # CLI：输出 JSON 或 Markdown 报告
│   │       └── stock_comparison/
│   └── financial-research-assistant/
│       ├── SKILL.md
│       ├── agents/ui_metadata.yaml
│       ├── assets/research_report_template.md
│       ├── references/                  # 任务类型、模式、编排、证据、报告
│       └── scripts/
│           ├── research.py              # CLI：输出 JSON 或 Markdown 研究结果
│           └── financial_research_assistant/
├── tests/
│   ├── test_*.py                        # Financial Calculator 测试
│   ├── fsa/                             # Financial Statement Analyzer 合成数据测试
│   ├── sc/                              # Stock Comparison 合成数据测试
│   ├── fra/                             # Financial Research Assistant 合成数据测试
│   ├── integration/                     # 可选本地真实年报测试（默认跳过）
│   ├── fixtures/                        # 本地真实 PDF（已 git-ignore；保留 README）
│   └── golden/                          # 本地真实公司黄金基准文件（已 git-ignore）
└── examples/
    ├── demo.py                          # Python API 演示脚本
    ├── natural_language_requests.md     # 自然语言请求 -> 计算映射示例
    ├── stock-comparison/                # 合成公司数据集与对比配置
    └── financial-research-assistant/    # 合成数据集与五份研究计划
```

---

## 12. 开发背景

本仓库历经四个实施阶段构建完成：

1. **Financial Calculator：** 确定性计算核心、注册表与 CLI，后续扩展支持 MIRR、基于日期的债券模型及显式年中折现（mid-year convention）。
2. **Financial Statement Analyzer：** 多格式解析（PDF/Excel/CSV/JSON）、标准化、会计准则适配器、校验与财务分析。
3. **Stock Comparison：** 复用 Skill 1 与 Skill 2 实现离线多公司基本面、估值、历史表现与风险对比。
4. **Financial Research Assistant：** 基于上述三项 Skill API 实现工作流规划、执行、证据追踪、核验与报告生成。

随后的金融正确性审计进一步加固了 Stock Comparison 的估值期间规则、不完整债务处理、币种提示与溯源机制。当前仓库包含全部四个已实现的 Skills，公开示例与测试均仅使用合成数据。

---

## 13. 贡献指南

欢迎参与贡献。请参阅 [`CONTRIBUTING.md`](CONTRIBUTING.md) 了解开发环境配置、代码与文档规范、金融正确性要求，以及新增计算项或数据源的规则。

**提交限制：** 请勿提交 API 凭证、私有数据、未经许可的市场数据集、未获授权的受版权保护财务报告或真实公司黄金基准数据集。任何涉及计算逻辑、解析器、标准化规则或校验行为的变更均应附带回归测试。

---

## 14. 开源许可

原创项目代码、文档、测试与合成示例采用 [MIT 许可证](LICENSE)（Copyright © 2026 Xiangtong Yuan）。

MIT 许可证不涵盖第三方年度报告、申报文件、市场数据集、汇率、基准指数、图像或其他第三方内容。关于软件范围、第三方数据边界、用户责任及研究输出注意事项，请参阅 [`DATA_LICENSE.md`](DATA_LICENSE.md)。`pypdf` 依据其自身许可证单独安装。

---

## 15. 免责声明

本项目仅用于教育与研究目的，不提供个性化投资、财务、法律或税务建议，也不生成买入、卖出或持有评级。

金融计算可能存在误差，输入数据可能不完整或不准确，历史表现亦不保证或预示未来结果。用户应独立核验重要结果，并仔细查阅各 Skill 文档中的数据规范与局限性。正如 MIT 许可证所述，本软件按“现状”（"as is"）提供，不附带任何形式的明示或暗示担保。本免责声明不能替代准确的计算、恰当的校验，亦不能替代您使用相关数据所需的任何合法授权。