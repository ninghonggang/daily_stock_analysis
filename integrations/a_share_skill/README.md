# a-share-stock-analyst

A 股个股分析与选股技能（Agent Skill / 独立研究智能体，v2.8.4）。把"结论前置、动作量化、数据可追溯、条件化操作"的投研方法固化为一个可被任意 AI 代理加载的文件夹：Markdown 方法论 + 纯标准库 Python 脚本 + HTML 可视化研报模板 + 可回归的示例。

- **宿主无关**：不依赖任何特定平台的插件、组件或联网能力；只要宿主能读文件、能跑 `python3`（≥3.8，仅标准库）即可工作。
- **零第三方依赖**：离线也能跑脚本（输入 CSV/JSON 齐备即可）；HTML 模板用内联 SVG，不依赖 CDN。
- **模板优先展示**：分析完成后默认生成 `report.html` 可视化研报并预览，对话正文只给要点摘要，不再以纯文字长报告为主（设计规范融合三套 Google AI Studio / Gemini 设计 skill，原文见 `design-refs/`）。
- **结论前置与动作量化**：首句固定给「持有 X%｜买入 Y%｜卖出 Z%」（合计 100%，由 `scripts/action_prob.py` 按七类因子确定性加权，大盘否决时买入=0），紧跟价位、止损与触发条件；删掉防质疑与模糊措辞，只列有数字支撑的真实质疑。
- **可验证**：`python3 scripts/selftest.py` 一键回归 71 项；`answer_lint.py` 在交付前对回答做 21 项机械守门（支持中英文回答）。
- **三级取数**：L1 富途牛牛 MCP → L2 东财/腾讯 → L3 Tushare，逐级降级不跳级（详见 `references/data-sourcing.md` §1）。
- **不构成投资建议**：仅供研究与学习，详见文末。

---

## 1. 它解决什么问题

| 用户会怎么问 | 技能怎么答 |
|---|---|
| 这只票怎么样？本周/一个月有没有机会？ | 大盘闸门 → 六维分析（位置结构/量价资金/基本面估值/催化板块/三情景/操作分支）→ 九段式回答 → lint 自查 |
| 帮我选几只票 / 哪个板块强？ | 四层漏斗：大盘闸门 → 硬性剔除 → 主线板块 → 多因子打分（脚本算分位）+ 技术确认 |
| 持仓怎么操作？要不要卖？ | 条件化操作分支（已持有/空仓两套），含止损、+1R 保本移动、失效条件 |
| 支撑压力在哪？形态健康吗？ | `level_calc.py` 算均线/斐波那契/摆动高低/密集区/ATR/52 周分位，输出可追溯的价位依据 |
| 资金动向？大资金进出、主力怎么操作？ | `fund_flow.py` 按金额分档算主力/中小单净额、3/5/10/20 日累计、连续同向天数与价格共振，输出"倾向 + 证据等级"；明确不断言主力操作 |
| 分析完怎么展示？ | `render_report.py` 把结构化结论填入 `templates/stock-report.html`，生成**结论前置、图主导、文字极简**的单页 HTML 研报：首屏三态动作概率与结论依据 + 基础六类内联 SVG 分析图（① 动作概率与量化依据、② 近 60 日 K 线+全周期缩略+错位价位标签、③ 关键价位地图、④ 三情景概率+赔率尺、⑤ 主力资金净额柱、⑥ 六维强弱评分条；盘中追加分时异动标注与分钟主力资金图）+ 操作分支、真实质疑与来源免责，A 股红涨绿跌，桌面与 390px 移动端自适应 |

适用：沪深主板、创业板、科创板、北交所；港股通标的可复用同一框架。
不适用：停牌、ST/*ST、重组不确定、退市风险、上市不足 60 日的次新股；实盘下单、期权期货定价、策略回测。

## 2. 安装（任意 AI 宿主）

技能就是一个目录，放到宿主的技能/规则加载路径即可：

| 宿主 | 放置位置 | 加载方式 |
|---|---|---|
| WorkBuddy | `~/.workbuddy-ai/skills/a-share-stock-analyst/`（用户级）或 `<项目>/.workbuddy-ai/skills/`（项目级） | 自动发现，按 `description` 匹配触发 |
| Claude Code | `~/.claude/skills/a-share-stock-analyst/` 或 `<项目>/.claude/skills/` | 自动发现 |
| Cursor / Windsurf 等 | 解压到项目内任意目录 | 在 Rules 中引用 `SKILL.md`，或让代理先读 `SKILL.md` |
| Codex / Gemini CLI / 其他 | 解压到任意目录 | 对话开头让代理读取 `SKILL.md` 并按其工作流执行 |
| 无文件系统的对话产品 | 复制 `SKILL.md` 到系统提示/知识库 | 仅能走手工降级路径（见 §5） |

也可以直接解压发布包 `dist/a-share-stock-analyst.zip` 得到同名目录。

## 3. 目录结构

```
a-share-stock-analyst/
├── SKILL.md                        主入口：定位、边界、16 条硬规则、场景路由、三档深度、五步工作流、宿主适配、质量自检
├── README.md                       本文件
├── references/                     按需加载的方法论（代理只在需要时读对应文件）
│   ├── single-stock.md             六维框架、多空对辩、健康度评分、证据等级 A/B/C
│   ├── screening.md                四层选股漏斗、打分权重、人工复核层
│   ├── technical-levels.md         均线/斐波那契/量能/ATR/大盘状态分/A 股交易制度/三重障碍风控
│   ├── trade-plan.md               先前提与赔率、四种状态模板、+1R 保本移动、信号过期
│   ├── output-templates.md         九段式结构、可视化规范、免责声明原文、交付前自查、HTML 模板路径
│   ├── data-sourcing.md            三级取数路由（富途→东财/腾讯→Tushare）、口径陷阱、日线新鲜度门控、A 股特色数据、前视偏差、缺失值门控
│   ├── fund-flow.md                资金分档口径、连续 3 日 + 共振判据、倾向措辞模板、能力边界
│   ├── decision-discipline.md      六阶段动作护栏、动作一致性、数据质量 8 态与置信度门控、后验样本门槛
│   ├── report-design.md            三套设计 skill 融合的 HTML 研报规范（16 语义色 token、排版/禁用模式、A 股本地化）
│   └── benchmark-review.md         开源项目对照、源码深读发现、设计取舍、何时建议换用其他工具
├── templates/                      HTML 可视化研报模板
│   └── stock-report.html           单页研报骨架（浅底深字、结论前置三态概率、六类基础图 + 盘中可选图、响应式）
├── design-refs/                    三套设计 skill 原文副本与来源归功（MIT / Apache-2.0）
│   ├── SOURCES.md                  来源、许可、复制内容与融合说明
│   ├── ui-ux-pro-max/              中文版设计智能（含 README.zh.md、数据、检索脚本）
│   ├── ui-ux-pro-max-google-ai-studio/  Google AI Studio System Instruction 与行业规则
│   └── gemini-frontend-design/     Google Gemini 团队反「模板味」设计规范
├── scripts/                        确定性计算（纯标准库，JSON 输出）
│   ├── market_score.py             大盘状态分 0–100 与做多否决
│   ├── level_calc.py               关键价位、ATR、支撑阻力聚类、赔率 R/R
│   ├── screen_score.py             硬过滤 + 分位打分 + 过热惩罚 + 排名
│   ├── fund_flow.py                资金分档、累计、连续同向、价格共振、倾向与证据等级
│   ├── fetch_data.py               多源适配器：富途/腾讯/东财/Tushare 原始 JSON → 标准 bars/flow/snapshot/valuation/finance
│   ├── pipeline.py                 一键流水线：fetch → level_calc → fund_flow → action_prob → report_data → render_report
│   ├── action_prob.py              三态动作概率确定性计算器（七类因子加权，合计 100%）
│   ├── answer_lint.py              回复守门 21 项（中英文），含结论前置、防质疑措辞禁用与禁止冒充同花顺积/突，critical 退出码 1
│   ├── render_report.py            HTML 研报渲染器（JSON → HTML，内置纪律校验）
│   ├── charts.py                   基础六类 + 盘中可选两类内联 SVG 图（动作概率/近 60 日K线+价位地图/情景赔率/资金流/六维评分/分时异动/分钟资金）
│   └── selftest.py                 回归自测（71 项）
├── examples/                       示例与测试夹具（合成数据，仅演示格式）
│   ├── standard-answer.md          合规标准档范例
│   ├── bad-answer.md               反例（触发多项 critical）
│   ├── sample_market.json / sample_candidates.csv / sample_bars_demo.csv / sample_fund_flow.csv
│   ├── sample_report_data.json     HTML 研报数据契约样例
│   ├── sample-report.html          渲染出的 HTML 研报样例
│   └── README.md                   示例说明与手工运行命令
```

## 4. 快速开始

### 4.1 自测（验证环境可用）

```bash
cd a-share-stock-analyst
python3 scripts/selftest.py
# 预期输出：selftest: 73/73 passed
```

### 4.2 让 AI 使用

在任意宿主里直接问投研问题即可，例如：

- "帮我看看中国石油这周有没有机会"
- "最近哪些票比较强，帮我选 5 只"
- "我持有上海建工，成本 2.5，这周怎么操作"

代理会按 `SKILL.md` 的五步工作流执行：定时间口径 → 大盘闸门 → 取数 → 脚本计算 → 分析输出 → lint 自查。若宿主不自动触发，可显式说："请按 a-share-stock-analyst 技能分析 XXX"。

### 4.3 手工运行脚本

```bash
# 大盘闸门
python3 scripts/market_score.py --json-file examples/sample_market.json
python3 scripts/market_score.py --sh-close 3600 --sh-ma20 3580 --sh-ma60 3550 \
    --hs300-close 3956 --hs300-ma20 3980 --hs300-ma60 3900 \
    --amount 12000 --limit-up 60 --limit-down 5 --style single

# 选股打分
python3 scripts/screen_score.py --csv examples/sample_candidates.csv \
    --min-amount 1 --max-pe 80 --min-roe 0 --no-loss --top 10

# 关键价位（--exclude-last 剔除盘中未收盘 K 线）
python3 scripts/level_calc.py --csv examples/sample_bars_demo.csv \
    --price 12.02 --exclude-last --entry 12.00 --stop 11.70 --target 12.80

# 资金分档与主力倾向（CSV 或直接读东财 fflow JSON）
python3 scripts/fund_flow.py --csv examples/sample_fund_flow.csv
python3 scripts/fund_flow.py --json-file fflow_day.json --intraday

# 回复守门
python3 scripts/answer_lint.py --file examples/standard-answer.md
python3 scripts/answer_lint.py --file examples/bad-answer.md      # 预期 critical，退出码 1

# 三态动作概率量化（写入 report_data.json 的 action_probs 字段）
python3 scripts/action_prob.py --report report_data.json --write

# HTML 可视化研报（默认输出形态）
python3 scripts/render_report.py --data examples/sample_report_data.json --out report.html
```

各脚本均支持 `--help` 查看完整参数。

## 5. 宿主能力不足时的降级

| 宿主能力 | 降级方式 |
|---|---|
| 不能执行脚本 | 按 `references/technical-levels.md` 公式手算，回答中标注"手算/估算"；资金按 `references/fund-flow.md` 手工汇总分档净额与连续天数；lint 改为人工核对 21 项 |
| 不能渲染 SVG/HTML 或无法落地预览文件 | 用 `references/output-templates.md` 的 Markdown 九段式与价位表 |
| 不能并行检索 | 顺序按 2–4 个方向取数（行情资金、板块题材、催化公告、宏观商品） |
| 没有联网工具 | 请用户粘贴行情/财务数据或上传 CSV；或标注"数据缺失"并缩小结论范围 |
| 宿主没有富途等 L1 连接器 | 降到 L2：`curl` 腾讯日线/快照 + 东财资金流三条 GET（命令与字段见 `references/data-sourcing.md`「L2 东财/腾讯公开接口」），再 `fetch_data.py tencent` → `pipeline.py tencent`；仍无则用 L3 Tushare 日线补缺 |
| 模型无视觉能力 | 不读图取价；所有数字来自脚本输出或文本行情 |

## 5.1 打包与迁移（复制给另一个 AI 直接能用）

技能就是一个自包含目录：**没有第三方依赖、没有硬编码绝对路径、不依赖当前工作目录**（脚本按自身 `__file__` 定位）。所以迁移 = 打一个 zip。

```bash
# 在技能上一级目录执行（默认：~/.workbuddy-ai/skills/）
cd ~/.workbuddy-ai/skills
zip -r a-share-stock-analyst.zip a-share-stock-analyst -x "*.pyc" -x "*__pycache__*" -x "*.DS_Store"
```

**收到的 AI 怎么用**（三步，不用读别的）：

1. 解压得到 `a-share-stock-analyst/`，放到宿主的技能目录（见 §2 表）或任意目录；
2. 让它读 `SKILL.md`（主入口，含完整工作流）；需要细节再按 `SKILL.md` 开头的路由表读 `references/*.md`；
3. 验证环境：`python3 a-share-stock-analyst/scripts/selftest.py` → 应输出 `selftest: 73/73 passed`；独立智能体模式再跑 `python3 a-share-stock-analyst/scripts/agent_runtime.py preflight` 与 `check-manifest`。

**换宿主的差异**：

| 差异点 | 影响 | 应对 |
|---|---|---|
| 工具名 | `mcp__futu-mcp__*` 只是 WorkBuddy 的命名 | 认工具后缀（`quote_stock_quote` 等），以宿主实际工具为准；挂不上直接走 L2（§5 表） |
| Python 版本 | 需 ≥3.8 | 3.7 及以下会因 f-string `=`/海象等语法报错；无 Python 时走公式手算 |
| 文件系统 | 无本地磁盘的对话产品 | 只能复制 `SKILL.md` 到知识库，走手工降级路径 |
| 联网 | 无网络 | `selftest.py` 与 `render_report.py` 仍可离线跑（输入 JSON 齐备） |

**不建议放进包里的东西**：`__pycache__/`、`*.pyc`、`trial-*/`、`dist/`、任何带 `/Users/...` 绝对路径的配置。打包后可用 `unzip -l` 扫一遍确认只剩 SKILL.md / README.md / STRUCTURE.md / agent / evals / references / scripts / templates / examples / design-refs。

### 5.2 独立智能体模式（v2.8.4）

把本目录交给任意 AI 代理时，让它先读 `agent/AGENT.md`（宿主无关的运行契约）与 `agent/agent-manifest.json`（能力、权限、错误码、边界），即可按完整状态机独立运行，无需宿主预设流程：

```sh
python3 scripts/agent_runtime.py preflight          # 启动预检（环境 + 文件 + frontmatter + manifest）
python3 scripts/agent_runtime.py check-manifest      # 清单/权限/版本/降级链一致性
python3 scripts/agent_runtime.py verify-report --report <report_data.json>
python3 scripts/agent_runtime.py run-card --goal "..." --out run_card.md
python3 evals/score.py --self-test                   # 任务级评测器自检
python3 evals/score.py --answer <answer.md>          # 对回答按 golden-set 打分
```

- **治理四件套**：Context（统一 `ToolResult` 契约）、Memory（RunCard 与证据账本）、Trace（执行记录与 execution_id）、Output（HTML 研报 / report_data / run_card）。
- **失败关闭**：9 态错误码区分缺值/限流/未授权/歧义/陈旧，禁止静默旧缓存或空数组冒充无数据；东财串行节流（≥1s + 抖动、`EM_MIN_INTERVAL` 可调、fflow 退避 ≥60s）。
- **人工复核边界**：只读研究，不下单、不代管账户；触发交易/客户沟通/估值变更发布/合规申报时必须人工复核。
- **设计对照与借鉴来源**：`STRUCTURE.md` 与 `references/agent-governance.md`。

## 6. 核心规则（详见 SKILL.md）

1. 不编造、不兜底：取不到写"当前数据源未覆盖"，原始行情/成交/资金不得估算。
2. 每个关键数字带来源编号 + 日期；盘中数据标"未收盘"。
3. 来源分级：交易所/公告/统计局为一手；媒体与第三方行情为二手并标"需核实原文"。
4. 算图分离：数字由脚本算一次，图只读同一份结果。
5. 先大盘后个股：状态分 <35 或基准缺失时做多一票否决，入场区改称"观察区"。
6. 候选 ≠ 买单：名单是研究结论；"观察/警告"只触发复核，收盘确认破位才触发减仓。
7. 概率术语边界：情景概率是主观权重（合计 100%），不得称为"胜率"。
8. 信号会过期：价位当日有效，隔夜或超过 1 个交易日须按最新价重算。
9. 不承诺收益：不写"必涨/稳赚/保本/翻倍"。
10. 前提显式：涉及买卖先写前提；未给持仓时给"已持有/空仓"两套分支。
11. 固定免责声明：凡含价位/买卖/估值/仓位判断，末尾原样附模板。
12. 资金倾向非事实：连续 ≥3 日且价格共振才赋权，只写"倾向 + 证据等级"，不得断言"某主力在出货/建仓"。
13. 阶段动作护栏：盘前/盘中/午间/尾盘竞价/盘后/非交易六阶段给对应动作窗口；盘前和非交易禁"立即买入/卖出"，核心块降级时置信度不得为"高"并列出 `数据限制`。
14. 动作与依据一致：六态动作须可追溯到大盘闸门、健康度、证据等级与赔率；读数与动作不一致或缺少可执行条件时，必须写一行 `护栏理由`。
15. 模板优先展示（结论前置、图主导）：分析完成后默认用 `render_report.py` 生成 `templates/stock-report.html` 可视化研报并预览，首屏给三态动作概率与结论依据，再以基础六类内联 SVG 分析图（动作概率与量化依据、近 60 日 K 线+关键价位、关键价位地图、三情景概率+赔率尺、主力资金净额、六维评分条；盘中追加分时异动与分钟资金图）为主、每图仅一句极简读数，对话正文只给要点摘要；仅当用户明确要文字或宿主不能落地 HTML 时退回 Markdown 九段式。
16. 结论前置、动作量化、只回应真实质疑：首段第一句必须是「持有 X%｜买入 Y%｜卖出 Z%」（合计 100%，由 `action_prob.py` 按大盘分、均线、量能、资金、赔率、位置、数据时点七类因子加权算出，大盘否决时买入=0），紧跟价位、止损与触发条件；禁用「评估建议，非卖出指令」「倾向于/大概率/不排除」「信号不足」「择机/视情况」等防质疑与模糊措辞；`反向声音` 改为 `真实质疑`，只列有具体数字支撑的反证，无数据则省略。

## 7. 能力边界与已知局限

- **能做**：公开数据的结构化分析、条件化情景推演、多因子初筛、关键价位测算、资金分档与大资金进出测算（主力倾向证据分级）、风险清单、输出合规自查。
- **不能做**：预测确定涨跌、保证收益、替代持牌投顾、获取内幕、实时 Level-2 盘口判断、还原真实账户或确认"某主力"操作意图、完整策略回测与实盘下单。
- **数据局限**：免费源常延迟、缺 Level-2；主力资金是按单笔金额分类的估算口径，平台间可差 30%+，大单可拆单、对倒可双边制造大单，单日不可定性；历史日期复盘时实时类字段可能只有当前值（前视失真）。
- **方法局限**：大盘状态分权重（位置 30/量能 25/广度 25/风格 20）与选股因子权重为主观经验值，未经回测；本技能不产生也不验证历史命中率，引用命中率须附样本量、周期与 MAE，样本 <30 不解读且仅供观察；`answer_lint.py` 是正则守门，能拦格式与措辞违规，不能验证数字真实性；多空对辩与证据分级仍依赖模型执行质量。
- **开源对照**：设计依据与开源项目（TradingAgents、daily_stock_analysis、ai-hedge-fund、qlib、UZI-Skill、TradingAgents-astock 等）的取舍见 `references/benchmark-review.md`；Star 数为 2026-12-24 快照，会过期。

## 8. 版本记录

- **v2.8.4**（2026-12-31 收盘口径时点标签修复）：修复 `intraday_signal.compute()` 在 15:00 收盘后仍固定输出「盘中（未收盘）」、`intraday=True` 的缺陷，以及 `render_report._intraday_caption()` 固定写「盘中未收盘」的缺陷；收盘数据改为 `as_of … 收盘` / `intraday=False` / 图注「收盘：」，避免收盘后误标未收盘；新增 selftest 第 72–73 项回归，73/73 passed。
- **v2.8.3**（2026-12-31 盘中多段分时合并修复）：修复 `intraday_signal._parse_rt()` 仅取首个匹配 section 的缺陷，富途 `quote_rt_data` 上午/下午拆成多个 section 时按时间合并去重，盘中 14:15 分时由 121 根恢复为 197 根；新增 selftest 第 71 项回归，71/71 passed。
- **v2.8.2**（2026-12-31 图表可读性优化）：重写 `chart_candlestick()`——主图改为近 60 日自适应区间、关键价位去重合并、右侧独立标签栏防重叠错位标注、底部全周期缩略高亮主图区间；新增 `chart_price_ladder()` 关键价位地图（距现价百分比+依据）、`chart_intraday_timeline()` 分时异动标注图、`chart_intraday_flow()` 分钟主力资金图，`render_report.py` 通过 `EXTRA_FIGURES` 按数据自动追加；`selftest.py` 扩至 70/70 passed；同步 `SKILL.md`、`README.md`、`STRUCTURE.md`、`references/report-design.md`、`references/output-templates.md`、`agent/agent-manifest.json`。
- **v2.8.1**（2026-12-31 盘中异动近似信号）：新增 `scripts/intraday_signal.py`，吃 L1 富途分钟分时与分钟资金分档，确定性计算类积/类突（公开参数、一阶差分、证据等级 C、`affects_action_probs=false`）；`answer_lint.py` 新增 `signal_spoof` critical 禁止冒充同花顺原生积/突，lint 扩至 21 项；`selftest.py` 扩至 68/68 passed；同步 `SKILL.md` 第 17 条硬规则、`agent/`、`references/data-sourcing.md`、`evals/rubric.md`。
- **v2.8.0**（2026-12-29 输出风格与动作量化升级）：按用户反馈删除防质疑与模糊措辞，要求结论前置、只回应真实质疑、建议按数据量化给出持有/买入/卖出概率。新增 `scripts/action_prob.py`（七类因子确定性加权，最大余数法保证三态合计 100%，大盘否决时强制买入=0 且持有≥45%）；`charts.py` 增 `chart_action_probs()` 第 5 类图；`templates/stock-report.html` 首屏展示三态概率与结论依据、图序改为五类、`REAL_DOUBTS` 取代 `REVERSE_VOICE`；`render_report.py` 把 `action_probs` 列为必填并校验合计 100% 与否决时买入=0；`pipeline.py` 自动计算并写入动作概率；`answer_lint.py` 新增 `conclusion_first`、`action_prob_sum`、`defensive_phrase`、`defensive_phrase(反向声音)` 规则并将 lint 扩至 20 项；`SKILL.md` 增第 16 条硬规则并统一第 9/12 条措辞；同步更新 `references/`、`examples/`、`agent/`、`evals/`（golden-set 扩至 9 条、rubric 增「结论前置与动作量化」一票否决维度）；`selftest.py` 扩至 64/64 passed。
- **v2.7.0**（2026-12-25 产品级设计升级）：验证整体架构合理性并对照 GitHub 同类项目（TradingAgents-astock、market-research-claude、claude-for-financial-services-cn、Hunter、TradingWorkbench、QVeris/TickDB、Anthropic Agent Skills 规范）补齐独立智能体能力。新增 `agent/AGENT.md`（宿主无关状态机与运行契约）、`agent/agent-manifest.json`（能力/权限/错误码/只读边界/拒绝清单）、`agent/config.example.json`、`scripts/agent_runtime.py`（ToolResult 契约、9 态错误码、RateLimiter 串行节流+抖动、preflight、check-manifest、RunCard 证据账本与运行卡、verify-report）、`evals/`（7 条 golden-set + rubric + 确定性评分器）、`references/agent-governance.md`、`STRUCTURE.md`；`SKILL.md` frontmatter 增 `allowed-tools`；README §5.1 修正回归项数并新增 §5.2 独立智能体模式；回归扩至 58 项。
- **v2.6.2**（2026-12-25 二次复核）：实测东财 `push2his/fflow/daykline` 的间歇 empty reply 是**速率限制**而非代理断线——直连与走 Clash 代理结果一致（TLS 握手成功、证书校验通过后服务器空回复）、同域其他端点（`push2his/kline/get`、`push2/stock/get`）立即 200、冷却约 45s 可恢复一次成功而 60–90s 后仍空；文档补抓取节律（单 URL、间隔 ≥60s、退避重试）与**实时资金流备路** `push2.eastmoney.com/api/qt/ulist.np/get`（实测 200；f62 主力净额 = f66 超大单 + f72 大单，仅当日快照，字段 f12/f14/f2/f3/f62/f184/f66/f69/f72/f75/f78/f81/f84/f87）；`fetch_data.py tencent` 新增 `--ulist` 解析器、`pipeline.py` 新增 `--ulist` 透传；`selftest.py` 增 ulist 备路项 → 43 项全过。
- **v2.6.1**（2026-12-25 复核）：修 `fetch_data.py` 的 `tencent_day()`（腾讯真实结构 `data→代码→qfqday`，列序 open,close,high,low，原实现解析出 0 根）与 `tencent_snap()`（原取第一段 `v_` 导致多票串号，新增 `--code` 按代码选段，并修正 name/code 索引写反）；`pipeline.py tencent` 传 `--code`；`references/data-sourcing.md` 补 L2 三条可 curl 接口的 URL/返回结构/字段索引与「其他宿主没有富途 MCP 时怎么办」；`SKILL.md` 宿主适配节增工具名映射与 L2 直连指引；`README.md` 增 §5.1 打包与迁移；`selftest.py` 新增 4 项（tencent qfqday 解析、snap 按 code 选段、snap 隔离、pipeline tencent 端到端）→ 42 项全过。收紧 `data-sourcing.md` 口径。
- **v2.6**：取数层升级为三级结构——L1 富途牛牛 MCP（`mcp__futu-mcp__*`：行情/K 线/资金流历史/估值明细/三大报表）、L2 东方财富/腾讯公开接口（降级）、L3 Tushare Pro（日线/复权/交易日历交叉校验）；新增 `scripts/fetch_data.py`（多源原始 JSON 归一化：futu/tencent/tushare 子命令，实测字段见 docstring）与 `scripts/pipeline.py`（一键 fetch→level→fund→render，含盘中量能护栏与自动六维评分），`SKILL.md` 第 2 步与 `data-sourcing.md` 第一节改写为三级表；实测富途 5 工具全通、Tushare 当前 token 仅行情类可用（5000 积分档为性价比拐点）；`selftest.py` 38 项全过。
- **v2.5**：新增 HTML 可视化研报模板与「模板优先展示」默认输出——复制三套设计 skill 原文到 `design-refs/`（UI/UX Pro Max 中文版、UI/UX Pro Max for Google AI Studio、Google Gemini `gemini-frontend-design`，含许可与来源归功）；融合为 `references/report-design.md`（16 语义色 token、排版与禁用模式、A 股红涨绿跌本地化）；新增 `templates/stock-report.html`、`scripts/render_report.py` 与 `scripts/charts.py`（JSON 驱动、**图主导文字极简**的四类内联 SVG 分析图：K 线+价位带+成交量 / 三情景概率+赔率尺 / 主力资金净额柱 / 六维强弱评分条，强制免责声明与概率校验，缺数据降级占位不编造）；视觉自检修复左侧标签遮挡、赔率尺标题重叠与窄屏字号；`SKILL.md` 增第 15 条硬规则；`selftest.py` 扩至 38 项；`examples/` 增 `sample_report_data.json` 与 `sample-report.html`。
- **v2.4**：源码深读 `ZhuLinsen/daily_stock_analysis` 后补齐决策纪律层——新增 `references/decision-discipline.md`（六阶段动作护栏、动作一致性与护栏理由、数据质量 8 态与置信度门控、后验口径与样本门槛）、`references/data-sourcing.md` 第十节日线新鲜度门控；`SKILL.md` 增第 13/14 条硬规则与阶段口径；`answer_lint.py` 扩至 18 项（阶段即时动作、数据降级高置信、命中率无样本量）；`selftest.py` 扩至 31 项；`benchmark-review.md` 补源码深读与 4 个新项目。
- **v2.3**：新增资金动向能力——`scripts/fund_flow.py`（分档净额、3/5/10/20 日累计、连续同向天数、价格共振、倾向与证据等级，支持 CSV 与东财 JSON）、`references/fund-flow.md`（口径、判据、措辞模板、边界）、`examples/sample_fund_flow.csv`；`SKILL.md` 增第 12 条硬规则与场景路由；`answer_lint.py` 增"资金事实断言"守门（共 15 项）；`selftest.py` 扩至 23 项。
- **v2.2**：复核修复——`answer_lint.py` 修正三情景混排分隔符导致漏算概率的问题，新增英文回答校验（免责声明核心条款、英文关键词）；`level_calc.py` 输出 `excluded_last_bar` 追溯、`--entry/--stop/--target` 缺一报错；`technical-levels.md` 输出字段与脚本对齐；`screening.md` 大盘闸门判据与脚本对齐；`data-sourcing.md` 取数层级补齐、新增日线字段顺序陷阱；`standard-answer.md` 补价位地图成完整九段式；`selftest.py` 扩至 18 项。
- **v2.1**：新增 `market_score.py`、`selftest.py`、`examples/` 示例库与 README；`SKILL.md` 增加"宿主适配（跨 AI 使用）"；`level_calc.py` 增加 `--exclude-last`；`screen_score.py` 增加 `--amount-unit auto` 并修正缺失值剔除与 `--no-loss` 判据；`answer_lint.py` 修正概率区间、免责声明比对与"非胜率"误报。
- **v2.0**：重写为 11 条硬规则、三档深度、五步工作流；吸收开源项目的来源编号、多空对辩、A 股特色数据、机械自查、大盘闸门、信号过期等设计。
- **v1.0**：初始版本。

## 9. 免责声明

本技能输出的所有内容仅供研究与学习使用，不构成任何投资建议或收益承诺。股市有风险，投资需谨慎。技能内的示例数据均为合成数据，不代表任何真实标的的行情或财务状况。使用者应独立判断并自行承担投资决策的全部风险。
