---
name: a-share-stock-analyst
description: A股个股分析与选股技能，适用于"这只票怎么样/本周或一个月有没有机会/能不能买/持仓怎么操作/帮我选几只票/哪个板块强/资金动向与主力操作"这类投研问题。提供取数与来源分级、大盘闸门、单股六维与多空对辩、资金分档与大资金进出测算（主力倾向证据分级）、全市场多因子选股漏斗、关键价位与三情景概率、条件化操作计划、阶段决策护栏与数据质量门控、输出前机械自查与 HTML 可视化研报模板（默认以模板展示分析结果）。覆盖沪深主板、创业板、科创板、北交所，港股通标的可复用同一框架；不适用于实盘下单、期权期货定价与策略回测。
allowed-tools: Bash Read Write Edit Glob Grep WebFetch WebSearch
agent_created: true
---

# A股个股分析与选股（v2.8.4）

## 定位

把"结论先行、数据可追溯、条件化操作"的投研方法固化为可复用流程：定时间口径 → 过大盘闸门 → 取数 → 算指标 → 六维/漏斗分析 → 九段式输出 → 机械自查。

本技能与宿主解耦：任何能读文件、能运行 `python3` 的 AI 代理（Claude Code、Codex、Cursor、Gemini CLI、WorkBuddy 等）均可使用；不需要联网、不需要第三方 Python 包。设计依据与开源项目对照见 `references/benchmark-review.md`。

## 数据与使用边界（须向用户显式声明）

- **数据**：只用可追溯的公开行情、公告、财报与新闻；缺失就写"数据缺失"，不做合成兜底，不估算价格/成交量/资金。
- **访问**：取数只走宿主提供的合法通道，按三级优先级：**L1 富途牛牛连接器/MCP → L2 东方财富/腾讯公开接口 → L3 Tushare Pro**；宿主内置联网检索（`domain_search` / WebSearch）仅作补充与核实。不绕过登录、不抓受限接口、不用内幕信息。
- **使用**：仅供研究与学习，不构成投资建议；不下单、不代管账户；概率是主观情景权重，不是胜率。
- **独立智能体契约**：以只读研究为边界，研究目标先于工具调用；统一 `ToolResult` 结果契约与 9 态错误码、串行节流、启动预检、证据账本与运行卡、任务级评测，详见 `agent/AGENT.md`、`agent/agent-manifest.json` 与 `references/agent-governance.md`。

## 硬规则（一票否决）

1. **不编造、不兜底**：不虚构价格、财务数字、公告、研报、机构观点。取不到就写"当前数据源未覆盖"；均线等衍生指标手算时必须标"估算"，原始行情/成交/资金数据不得估算。
2. **时点标注**：每个关键数字带来源 + 日期（YYYY-MM-DD 或 YYYYQn）。盘中数据必须标"盘中/未收盘"，收盘后必须用收盘价重算结论；未开盘用"前一交易日收盘"。
3. **来源分级与编号**：交易所/公司公告/统计局为一手；媒体、研报引用、第三方行情为二手，标"需核实原文"。关键数字用 `[1]`、`[2]` 编号，文末列来源清单。
4. **算图分离**：数字由脚本或行情数据算一次，图只读同一份结果；禁止"看图猜数"或让视觉模型读图取价。
5. **先大盘后个股**：任何单股/选股结论先过"大盘闸门"（`scripts/market_score.py`）。状态分 <35 或基准缺失时对做多一票否决：入场区改称"观察区"，不给仓位。
6. **候选 ≠ 买单**：选股名单是研究结论，不是交易许可；"观察/警告"只触发复核，不机械卖出；只有收盘确认破位才触发减仓/离场。
7. **概率术语边界**：情景概率是主观权重（合计 100%），不得称为"胜率/上涨概率"。唯一例外是引用回测成交胜率或历史命中率，且必须附样本量、复盘周期、价格口径与 MAE 定义；样本 <20 条标"噪音"，<30 条不解读命中率，≥30 条也只作观察性备注，不得转为仓位或买卖强度（见 `references/decision-discipline.md` 第四节）。
8. **信号会过期**：操作价位只在给出当日有效；隔夜或超过 1 个交易日，按最新收盘/盘中价重算，旧价位不得直接沿用。
9. **不承诺收益、不写模糊措辞**：不写"必涨/稳赚/保本/翻倍"，也不写"倾向于/大概率/不排除/择机/视情况/评估建议/非卖出指令"。置信度用三态动作概率（持有/买入/卖出，合计 100%）+ 具体价位、止损与触发条件表达。
10. **前提显式**：涉及买卖加减，先写前提（市场环境、风险偏好、资金量、期限、持仓成本）。用户未给持仓时，按"已持有"与"空仓"两套分支给条件化方案。
11. **固定免责声明**：凡含价位、买卖判断、估值判断、仓位建议，末尾原样附 `references/output-templates.md` 的中文模板（英文场景用英文模板），不改写、不缩写。
12. **资金倾向非事实**：主力/超大单资金流是按单笔金额分档的估算口径，平台间可差 30%+；连续 ≥3 日且与价格共振才赋权，单日/两日只列净额数字、不计入动作概率因子。只能写"呈现吸筹/派发倾向（B/C 级证据）"，**不得断言"某主力在出货/建仓/拉升"**；须与位置、量能、基本面、催化交叉印证（见 `references/fund-flow.md`）。
13. **阶段动作护栏**：按盘前/盘中/午间休市/尾盘竞价/盘后/非交易六阶段给对应动作窗口、立即动作、观察条件与下一次检查点；盘前、非交易或时段未知时禁写"立即买入/卖出"类即时动作，禁伪造今日盘中走势。核心块（行情/日线/技术）任一降级时置信度不得为"高"，须列 `数据限制`（见 `references/decision-discipline.md` 第一、三节）。
14. **动作与依据一致**：动作限定为买入/加仓/持有/减仓/卖出/观望六态，须可追溯到大盘闸门、健康度、证据等级与赔率；读数偏积极却给观望、读数偏消极却给买入、或缺少止损/价格关系时，必须写一行 `**护栏理由**`；无理由的中性动作不允许（见 `references/decision-discipline.md` 第二节）。
15. **模板优先展示（结论前置、图主导）**：分析完成后默认把结构化结论填入 `examples/sample_report_data.json` 同构的 JSON，运行 `scripts/render_report.py` 生成 `templates/stock-report.html` 可视化研报并用文件预览呈现；研报首屏先给动作、三态概率与结论依据，再以五类内联 SVG 分析图为主（① 动作概率与量化依据、② K 线+价位带+成交量、③ 三情景概率+赔率尺、④ 主力资金净额柱、⑤ 六维强弱评分条），每图仅配一句极简读数，正文只保留操作分支、真实质疑与来源免责。仅当用户明确要文字、或宿主无法落地/预览 HTML 文件时，退回 `references/output-templates.md` 的 Markdown 结构。模板内容同样受全部硬规则与 `answer_lint.py` 约束，视觉规范见 `references/report-design.md`。
16. **结论前置、动作量化、只回应真实质疑**：首段第一句必须是「持有 X%｜买入 Y%｜卖出 Z%」（合计 100%，由 `scripts/action_prob.py` 按大盘分、均线、量能、资金、赔率、位置、数据时点七类因子加权算出，大盘否决时买入=0），紧跟具体价位、止损与触发条件。禁用「评估建议，非卖出指令」「倾向于/大概率/不排除」「信号不足」「择机/视情况」等防质疑与模糊措辞，一律换成数字与条件；`反向声音` 改为 `真实质疑`，只列有具体数据支撑的反证（如单季净利同比、净流出金额、前高回撤），无数据则省略该段。固定免责声明仍按硬规则第 11 条原样附于末尾。

17. **盘中异动信号边界**：同花顺「积/突」是 Level-2 付费客户端自研指标，阈值未公开、无合法公开接口，禁止把自研近似结果写成「同花顺积/突」。`scripts/intraday_signal.py` 仅用 L1 分钟分时与分钟资金分档做可复算的类积/类突检测，输出证据等级 C、盘中未收盘标记与 `affects_action_probs=false`，只作盘中复核提示，不进入 `action_prob.py` 赋权。

## 场景路由

| 用户意图 | 先读 | 再读 |
|---|---|---|
| 单只股票怎么样、有没有机会 | `references/single-stock.md` | `references/technical-levels.md`、`references/trade-plan.md` |
| 帮我选股、哪些票强、板块轮动 | `references/screening.md` | `references/technical-levels.md` |
| 本周/一个月怎么操作、持仓怎么办 | `references/trade-plan.md` | `references/single-stock.md` |
| 技术面/支撑压力/形态 | `references/technical-levels.md` | — |
| 资金动向、大资金进出、主力操作倾向 | `references/fund-flow.md` | `references/data-sourcing.md`、`references/single-stock.md` |
| 输出格式、图表、来源编号、免责声明 | `references/output-templates.md` | `examples/standard-answer.md` |
| 生成 HTML 研报模板、模板设计规范 | `references/report-design.md` | `templates/stock-report.html`、`examples/sample_report_data.json` |
| 取数失败、数据冲突、口径疑问 | `references/data-sourcing.md` | 宿主适配见本文"宿主适配"节 |
| 盘中/盘前/盘后口径、动作一致性、数据质量、命中率引用 | `references/decision-discipline.md` | `references/data-sourcing.md`、`references/output-templates.md` |
| 方法依据、开源项目对照、设计取舍 | `references/benchmark-review.md` | `references/agent-governance.md` |
| 独立智能体运行、治理边界、契约与评测 | `agent/AGENT.md` | `agent/agent-manifest.json`、`references/agent-governance.md`、`evals/rubric.md` |

## 三档深度（按问题体量选）

| 档位 | 适用 | 取数 | 输出 | lint |
|---|---|---|---|---|
| 快评 | 一句话判断、盘中临时看法 | 行情 + 资金 + 1 条催化 | 结论 + 3 个价位 + 1 条风险，≤15 行 | `--depth quick` |
| 标准（默认） | 单股分析、本周/月度机会 | 六维必取字段 | 完整九段式 + 价位图 | 默认 |
| 深度 | 重仓决策、多股对比、专题 | 加财报细项、龙虎榜/解禁/质押、行业对比、多空对辩 | 标准 + 多空对辩 + 证据表 + 跟踪清单 | 默认 |

## 标准工作流

### 第 0 步：定时间口径

- 用北京时间解析"今天/本周/本月"；确认当前阶段：盘前 / 盘中（9:30–11:30、13:00–15:00）/ 午间休市 / 尾盘竞价（14:57–15:00）/ 盘后 / 非交易日 / 时段未知，周一至周五，节假日休市。
- 明确"本周剩余交易日"或"未来 N 个交易日"的具体日期区间，写进回答。
- 盘中回答以最新价 + 最近完整收盘为基准，提示"以收盘价为准"；收盘后必须用收盘价重算；先验日线新鲜度（见 `references/data-sourcing.md` 第十节），再算指标。
- 按阶段套用动作护栏（`references/decision-discipline.md` 第一节）：盘前/非交易给计划与触发条件，不给即时买卖动作。

### 第 1 步：过大盘闸门

取上证/沪深300 的收盘与 MA20/MA60、两市成交额、涨停/跌停家数、风格（same/single/selloff），运行：

`python3 scripts/market_score.py --sh-close ... --sh-ma20 ... --sh-ma60 ... --hs300-close ... --hs300-ma20 ... --hs300-ma60 ... --amount <亿元> --limit-up N --limit-down N --style same|single|selloff`

或 `--json-file market.json`。输出 0–100 状态分与 `veto`：≥65 进攻、35–64 震荡、<35 防守并否决做多；任一输入缺失同样 `veto=true`。手工算法见 `references/technical-levels.md` 第九节。

### 第 2 步：取数（三级结构：富途 → 东财/腾讯 → Tushare）

**三级优先，逐级降级，不跳级**。每一级拿到的原始 JSON 都由 AI 先落盘到本地目录（如 `trial-XXXX/{code}/quote.json`），再交给 `scripts/fetch_data.py` 归一化成标准 `bars.csv` / `flow.csv` / `snapshot.json` / `valuation.json` / `finance.json`。

| 级别 | 数据源 | 覆盖 | 接入方式 |
|---|---|---|---|
| **L1（首选）** | 富途牛牛 MCP（`mcp__futu-mcp__*`） | 实时行情、日/周/月 K 线、资金流向历史、估值明细（PE/PB 分位+板块排名）、三大报表、机构评级、研报、板块 | 宿主已装的富途连接器；AI 在对话里调 `quote_stock_quote` / `quote_cur_kline` / `quote_capital_flow_history` / `quote_valuation_detail` / `quote_financials_statements` 等工具，返回 JSON |
| **L2（降级）** | 东方财富 / 腾讯公开接口 | 行情快照、日线、资金流分档（东财口径） | 直接 `curl` 三条公开 GET（腾讯日线 `web.ifzq.gtimg.cn/appstock/app/fqkline/get`、腾讯快照 `qt.gtimg.cn/q=`、东财资金流 `push2his.eastmoney.com/api/qt/stock/fflow/daykline/get`），落盘 JSON/txt；不依赖 MCP，任何宿主都能用 |
| **L3（校验）** | Tushare Pro（`api.tushare.pro`） | 全市场日线 `daily`、复权因子 `adj_factor`、交易日历 `trade_cal`、`daily_basic`（PE/PB/换手） | `POST https://api.tushare.pro`（JSON：`api_name`/`token`/`params`），**作日线交叉校验与补缺**；主力/财务/龙虎榜等需 5000 积分档，当前 token 未覆盖（见 `references/data-sourcing.md`） |

**L1 富途 MCP 拿数（推荐路径）**。工具由宿主在对话层暴露，Python 脚本不能直连 MCP，所以分工是：**AI 调 MCP 拿 JSON → 落盘 → `fetch_data.py` 归一化 → `pipeline.py` 串起计算与渲染**。典型命令：

```
python3 scripts/pipeline.py futu --code SH.601857 \
  --quote 601857/quote.json --kline 601857/kline.json --capital 601857/capital.json \
  --valuation 601857/valuation.json --finance 601857/finance.json \
  --phase 盘中 --as-of "2026-12-25 09:40 盘中（未收盘）" --out-dir 601857/out
```

**L2 东财/腾讯**（富途不可用时）：先 `curl` 三条公开接口（见上表链接与 `references/data-sourcing.md`「L2 东财/腾讯公开接口」），再 `python3 scripts/fetch_data.py tencent --snap snap.txt --day day.json --fflow fflow.json --code 601857 --out-dir raw`，最后 `pipeline.py tencent`。**腾讯日线列序是 open, close, high, low**（`fetch_data.py` 已按此解析），快照 txt 可含多只票，`--code` 用来选对应 `v_<市场><代码>` 段。

**L3 Tushare**：`python3 scripts/fetch_data.py tushare --daily daily.json --basic daily_basic.json --out-dir raw`（同步/交叉校验用；不要把它当唯一源——当前 token 仅行情类低成本接口可用）。

**各源口径差异必须并列标注**：富途资金流是商业口径（`main_in_flow` 元），东财分档阈值不同，同日数字可差 30%+；研报 `sources` 里写明 `L1/L2/L3`。详见 `references/data-sourcing.md`。

**单股必取字段**：近 5–10 日 OHLCV 与成交额、5/10/20 日涨跌、均线与关键高低点、主力/超大单资金流（当日、3/5/10/20 日）、融资余额或北向持仓、最新财报（营收、归母、扣非、同比、经营现金流、负债率）、估值（PE-TTM、PB、股息率及分位）、机构评级与目标价、近 30 天公告与新闻、所属板块与题材。A 股特色项（深度档必取）：龙虎榜与席位、游资/大单动向、限售解禁与股东减持、股权质押、ST 状态、涨跌停与停牌。

**选股必取字段**：大盘状态与成交额、板块涨幅与资金流排名、候选池的估值/成长/质量/量价/资金数据、剔除项（ST、亏损、解禁、减持、异动公告）。

**数据限制**：盘中拿到的成交量只是当日部分时段，`pipeline.py` 会自动写进 `data_limits`（如“盘中快照：当日成交量为上一交易日的 7%（量比 0.07，非全天量）”），不得据此下“放量/缩量”结论；量能判断须等收盘。

### 第 3 步：计算（确定性部分交给脚本）

| 目的 | 命令 |
|---|---|
| 原始数据归一化（L1） | `python3 scripts/fetch_data.py futu --quote q.json --kline k.json --capital c.json [--valuation v.json --finance f.json] --out-dir raw` |
| 原始数据归一化（L2） | `python3 scripts/fetch_data.py tencent [--snap s.txt] --day d.json [--fflow f.json] [--ulist u.json] [--code 601857] --out-dir raw` |
| 原始数据归一化（L3） | `python3 scripts/fetch_data.py tushare --daily daily.json [--basic daily_basic.json] --out-dir raw` |
| 一键流水线 | `python3 scripts/pipeline.py futu --code SH.601857 --quote … --kline … --capital … [--valuation … --finance …] --phase … --as-of … --out-dir out`（内部串起 fetch → level → fund → render） |
| 大盘闸门 | `python3 scripts/market_score.py --json-file market.json` |
| 关键价位 | `python3 scripts/level_calc.py --csv bars.csv [--price 现价] [--exclude-last] [--entry E --stop S --target T]` |
| 资金分档与主力倾向 | `python3 scripts/fund_flow.py --csv flow.csv [--unit yi\|wan\|yuan] [--min-streak 3] [--intraday]` 或 `--json-file fflow.json` |
| 选股打分 | `python3 scripts/screen_score.py --csv candidates.csv [--min-amount 1 --max-pe 60 --min-roe 0 --no-loss --top 10]` |
| 动作概率量化 | `python3 scripts/action_prob.py --report report_data.json --write`（输出 buy/hold/sell 与因子明细，合计 100%） |
| 盘中类积/类突异动 | `python3 scripts/intraday_signal.py --rt rt.json --flow flow.json --code SZ.002065 [--out signal.json]`（富途分钟分时+分钟资金分档，证据等级 C，不改动作概率） |
| 回复守门 | `python3 scripts/answer_lint.py --file answer.md [--depth quick]` |
| HTML 研报渲染 | `python3 scripts/render_report.py --data report_data.json --out report.html [--json]`（基础六类分析图 + 盘中可选两类图由 `scripts/charts.py` 生成） |
| 自测 | `python3 scripts/selftest.py` |

无法拿到 CSV 时按 `references/technical-levels.md` 公式手算：衍生指标标"估算"，原始数据不得估算。资金流 CSV/JSON 表头与判据见 `references/fund-flow.md`。

### 第 4 步：分析

- 单股：按 `references/single-stock.md` 六维（位置结构 → 量价资金 → 基本面估值 → 催化板块 → 三情景 → 操作分支）；深度档加第 5 维"多空对辩与健康度评分"。涉及大资金进出时，第 2 维按 `references/fund-flow.md` 用 `fund_flow.py` 算分档净额、3/5/10/20 日累计、连续同向天数和价格共振，输出"倾向 + 证据等级"，只作一维证据，不单独下买卖结论。
- 选股：按 `references/screening.md` 四层漏斗（大盘闸门 → 硬性剔除 → 主线板块 → 多因子打分与技术确认）。
- 用 `scripts/action_prob.py` 算出三态动作概率（持有/买入/卖出，合计 100%）并写出七类因子结论依据；只列有具体数字支撑的「真实质疑」（如单季净利同比、净流出金额、前高回撤），无数据则省略该段。

### 第 5 步：输出与机械自查（默认 HTML 模板）

1. **默认路径**：按 `examples/sample_report_data.json` 的字段结构整理本次结论 JSON，运行 `python3 scripts/render_report.py --data report_data.json --out report.html`；渲染器强制校验免责声明原文、概率合计 100%、数据时点、来源、盘中标记与 A 股红涨绿跌色，并由 `scripts/charts.py` 生成基础六类内联 SVG 分析图（动作概率与量化依据、近 60 日 K 线+全周期缩略+错位价位标签、关键价位地图、三情景概率+赔率尺、主力资金净额、六维评分条）；有分钟分时/分钟资金时追加分时异动标注图与分钟主力资金图（共 8 类；缺失数据降级占位不编造）。把 `report.html` 作为文件预览交付，对话正文只给 2–3 句要点摘要，不重复长篇文字（设计规范见 `references/report-design.md`）。
2. **文字降级路径**：用户明确要文字、或宿主不能落地/预览 HTML 时，按 `references/output-templates.md` 九段式输出（范例：`examples/standard-answer.md`）。
3. **机械自查**：把回答文本存为 Markdown 运行 `python3 scripts/answer_lint.py --file answer.md`；critical 必须修到通过，warning 逐条确认。Lint 共 21 项：免责声明原文、结论前置三态概率、动作概率合计 100%、防质疑与模糊措辞禁用、数据时点、盘中标记、三情景概率合计 100%、主观估计标注、已持有/空仓分支、止损、违规承诺词、胜率样本量、来源编号、价位依据、具体量化依据、篇幅过短、资金事实断言、阶段即时动作越界、数据降级仍标高置信、命中率无样本量、禁止冒充同花顺原生积/突。中文回答按中文关键词校验，英文回答按英文关键词校验（见 `scripts/answer_lint.py` 常量）。

## 宿主适配（跨 AI 使用）

- **路径**：命令里的 `scripts/…`、`references/…`、`examples/…` 均相对技能根目录；先定位技能目录（如 `SKILL_DIR`），再执行 `python3 "$SKILL_DIR/scripts/…"`。
- **运行环境**：Python ≥ 3.8，仅标准库；无网络也能跑（只要输入 CSV/JSON 齐备）。
- **不能执行脚本时**：按 `references/technical-levels.md` 公式手算，并在回答中注明"手算/估算"；lint 清单改为人工逐条核对。
- **不能渲染 SVG/HTML 时**：用 `references/output-templates.md` 的 Markdown 价位表，不依赖任何宿主专属组件。
- **不能并行检索时**：顺序取数，仍按 2–4 个方向拆开查。
- **MCP 取数只能由宿主侧完成**：`mcp__futu-mcp__*` 等连接器工具是宿主暴露给 AI 的，`python3` 脚本无法直连（系统也没有独立 `mcp` CLI）。标准分工：AI 调 MCP 拿 JSON → 写进本地文件 → `fetch_data.py` / `pipeline.py` 做确定性计算与渲染。
- **工具名随宿主不同**：`mcp__futu-mcp__*` 是 WorkBuddy 的命名规律（`mcp__<连接器id>__<工具名>`）；其他宿主可能叫 `<server>_quote_stock_quote` 或只暴露中文名。**以宿主实际列出的工具为准，不要硬编码前缀**，认的是 `quote_stock_quote` 这类后缀。
- **挂不上富途 / 没有 MCP 的宿主，直接走 L2**：腾讯日线/快照、东财资金流三条 GET 接口，命令与字段见 `references/data-sourcing.md`「L2 东财/腾讯公开接口」；再 `fetch_data.py tencent` → `pipeline.py tencent`，产物与 L1 同构。不要卡在"没有富途"上。
- **两者都没有（无网络、无 shell）**：让用户贴数据，或标"数据缺失"并说明缺口，不得编造。
- **模型差异**：不假设模型有视觉能力；不要求模型记住历史行情；所有数字来自本次取数。

### 独立智能体模式（无宿主预设流程时）

当宿主只提供文件与代码执行、不自动编排本技能时，按 `agent/AGENT.md` 状态机运行：
`PREFLIGHT`（`python3 scripts/agent_runtime.py preflight` + `check-manifest`）→ `GOAL`（先建 `RunCard(goal)`）→ `TIMEFRAME` → `MARKET_GATE` → `ACQUIRE`（每源封成 `ToolResult`，记录来源/时点/期间/单位/错误码，串行节流）→ `COMPUTE` → `RENDER` → `LINT`（`answer_lint.py` + `verify-report`）→ `RUN_CARD` → `DELIVER`。失败按错误码失败关闭，不静默降级为空数组或过期缓存；任务级评测运行 `python3 evals/score.py --self-test` 或 `--answer <file>`。

## 质量自检（交付前逐条过）

- [ ] 首句已给「持有 X%｜买入 Y%｜卖出 Z%」（合计 100%，来自 `action_prob.py`）且与后文数据一致；
- [ ] 所有行情/财务数字有时点与来源编号，盘中数据标明"未收盘"；
- [ ] 关键价位可追溯到依据（均线/前高低/回撤位/缺口/密集区/整数关口）；
- [ ] 涉及资金流时已标平台口径与日期，连续 ≥3 日且共振才赋权，仅写"倾向 + 证据等级"，无"主力出货/建仓"事实断言；
- [ ] 三情景概率合计 100%，每条有可观测触发条件（价格 + 量能 + 板块/商品），标注"主观估计"；
- [ ] 操作建议分"已持有/空仓"，含止损位、减仓条件、失效条件；
- [ ] 大盘闸门已过；被否决时不给做多仓位；
- [ ] 阶段动作护栏已套用：盘前/非交易无"立即买入/卖出"，盘中标"未收盘"，核心块降级时置信度非"高"并列 `数据限制`；
- [ ] 动作与读数一致，不一致或缺少可执行条件时已写 `护栏理由`；
- [ ] 仅列有数字支撑的真实质疑，无数据时不硬凑；引用历史命中率时附样本量、周期与 MAE，样本 <30 不解读；
- [ ] 选股 ≤10 只，每只带代码、入选理由、触发买点、止损、失效条件；
- [ ] 免责声明完整位于末尾；
- [ ] 盘中异动若提及，已写明「自研类积/类突近似信号，非同花顺原生信号」、证据等级 C 且未改变三态概率；
- [ ] `answer_lint.py` 无 critical 且无防质疑/模糊措辞 warning（或已人工核对 21 项）；
- [ ] 默认已用 `render_report.py` 生成 HTML 研报并预览；五类分析图（动作概率与量化依据 / K 线+价位带 / 三情景概率+赔率 / 主力资金净额 / 六维评分条）图内标签无重叠、无裁切；模板内数字与正文/脚本一致，A 股红涨绿跌，桌面与 390px 移动端无页面级溢出。
- [ ] 独立智能体模式：`preflight`、`check-manifest`、`verify-report` 全过；RunCard 含研究目标、证据账本、决策与自检；任务级 `evals/score.py` 无一票否决项。

## 能力边界

- 能做的：公开数据的结构化分析、条件化情景推演、多因子初筛、关键价位测算、资金分档与大资金进出测算（主力倾向证据分级）、风险清单、输出合规自查。
- 不能做的：预测确定涨跌、保证收益、替代持牌投顾、获取内幕、实时 Level-2/盘口高频判断、同花顺付费积/突原生信号、还原真实账户或确认"某主力"操作意图、完整策略回测与实盘下单。
- 数据边界：免费源常延迟或缺少 Level-2；财务以最近一期报告为准；主力资金是按单笔金额分类的估算口径，平台间可差 30%+，大单可拆单、对倒可双边制造大单，单日不可定性；历史日期复盘时，实时类字段（估值、一致预期、解禁、新闻）可能只有当前值，存在前视失真。
- 方法边界：大盘状态分与选股因子权重是主观经验值，未经回测；本技能不产生也不验证历史命中率，引用任何命中率统计均须按 `decision-discipline.md` 第四节的样本门槛与观察性边界处理。
- 不适用：停牌、ST/*ST、重组不确定、退市风险、上市不足 60 日的次新股，直接标注"不适用本框架/建议回避"。
- 选股结果是初筛名单，不构成组合；仓位约束见 `references/trade-plan.md`。

## 目录

```
SKILL.md  README.md  STRUCTURE.md
agent/       AGENT.md agent-manifest.json config.example.json
references/  single-stock.md screening.md technical-levels.md trade-plan.md
             output-templates.md data-sourcing.md fund-flow.md
             decision-discipline.md report-design.md benchmark-review.md
             agent-governance.md
scripts/     market_score.py level_calc.py screen_score.py fund_flow.py
             fetch_data.py pipeline.py action_prob.py intraday_signal.py
             agent_runtime.py
             answer_lint.py render_report.py charts.py selftest.py
evals/       golden-set.jsonl rubric.md score.py
templates/   stock-report.html
design-refs/ SOURCES.md ui-ux-pro-max/ ui-ux-pro-max-google-ai-studio/ gemini-frontend-design/
examples/    standard-answer.md bad-answer.md sample_market.json
             sample_candidates.csv sample_bars_demo.csv sample_fund_flow.csv
             sample_report_data.json sample-report.html README.md
```
