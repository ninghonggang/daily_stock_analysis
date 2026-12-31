# 结构图谱与功能复核记录（v2.8.1）

本文件是 skill 的结构化索引：用图化方式记录模块分层、数据契约与实测复核结果，随技能包一起迁移。
更新日期：2026-12-29 11:30。

## 1. 主链路

```mermaid
flowchart TD
  A["取数层 fetch_data.py<br/>L1 富途 MCP → L2 腾讯/东财 → L3 Tushare"] --> B["归一化流水线 pipeline.py<br/>raw JSON → bars.csv / flow.csv / snapshot.json"]
  B --> C1["market_score.py<br/>大盘闸门"]
  B --> C2["level_calc.py<br/>关键价位"]
  B --> C3["fund_flow.py<br/>资金分档与主力倾向"]
  B --> C4["screen_score.py<br/>全市场多因子漏斗"]
  C1 & C2 & C3 --> AP["action_prob.py<br/>七类因子加权，持有/买入/卖出合计 100%"]
  C4 --> D["render_report.py + charts.py<br/>HTML 研报，首屏三态概率 + 6~8 张图"]
  AP --> D
  D --> E["answer_lint.py<br/>结论前置 / 动作概率 / 防质疑措辞 / 禁冒充积突 / 21 项守门"]
  E --> F["report.html + 九段式回答<br/>条件化操作计划 + 真实质疑"]
```

## 2. 取数降级与备路

```mermaid
flowchart LR
  L1["L1 富途牛牛 MCP<br/>宿主侧调用"] -->|不可用| L2["L2 腾讯 / 东财公开接口<br/>curl 落盘"]
  L2 -->|tencent_day / tencent_snap / eastmoney_fflow| N["fetch_data.py tencent"]
  L2 -->|ulist.np 当日快照| N
  N -->|不可用| L3["L3 Tushare Pro<br/>api.tushare.pro"]
  N --> P["pipeline.py tencent"]
  L3 --> P
  P --> R["report_data.json → report.html"]
```

关键契约：
- 腾讯日线：`data → <代码> → qfqday`，列序 **open, close, high, low, vol**（close 在 high/low 之前）。
- 腾讯快照：`v_<市场><代码>="..."`，`~` 分隔 88 段，GBK；多票必须按 `--code` 选段。
- 东财 fflow：`klines` 逗号分隔，单位元；受出口 IP 速率限制，冷却约 45 秒。
- 东财 ulist 备路：`data.diff[]` 的 f62=主力净额(元)=f66 超大单+f72 大单，f78 中单、f84 小单；只有当日快照，日期由日线最后一根补。

## 3. 模块职责

| 层 | 脚本 / 文件 | 职责 |
|----|-------------|------|
| 取数 | `scripts/fetch_data.py` | 三级取数解析与归一化（futu / tencent / tushare） |
| 流水线 | `scripts/pipeline.py` | 编排取数 → 计算 → 渲染，生成 `report.html` 与 `report_data.json` |
| 计算 | `scripts/market_score.py` | 大盘闸门与一票否决（退出码 2） |
| 计算 | `scripts/level_calc.py` | 支撑/压力、赔率、入场止损位 |
| 计算 | `scripts/fund_flow.py` | 资金分档、连续净流入/流出与主力倾向证据分级 |
| 计算 | `scripts/screen_score.py` | 全市场多因子选股漏斗 |
| 计算 | `scripts/action_prob.py` | 七类因子确定性加权，输出持有/买入/卖出概率（合计 100%，大盘否决时买入=0）与因子明细 |
| 渲染 | `scripts/render_report.py`、`scripts/charts.py` | A股涨红跌绿、动作概率与免责声明/盘中护栏校验、6~8 张内联 SVG 图 |
| 自查 | `scripts/answer_lint.py` | 回答文本 21 项机械自查（结论前置三态概率、动作概率合计、防质疑/模糊措辞禁用、情景概率和、资金断言、阶段护栏、数据质量、后验样本等） |
| 回归 | `scripts/selftest.py` | 64 项端到端回归（含动作概率、结论前置、禁用措辞、智能体运行时契约与任务级评测器） |
| 智能体治理 | `scripts/agent_runtime.py` | ToolResult 契约、9 态错误码、串行节流、启动预检、清单校验、RunCard 证据账本、报告契约校验 |
| 智能体入口 | `agent/AGENT.md`、`agent/agent-manifest.json`、`agent/config.example.json` | 宿主无关状态机、能力/权限/边界声明、可配置参数 |
| 评测 | `evals/golden-set.jsonl`、`evals/rubric.md`、`evals/score.py` | 9 条任务级 golden case 与确定性评分（含结论前置与三态概率一票否决维度） |
| 规范 | `SKILL.md`、`references/*.md` | 流程、取数分级、单股六维、资金、选股、价位、交易计划、决策纪律、报告设计、智能体治理 |
| 资产 | `templates/stock-report.html`、`examples/*`、`design-refs/*` | 报告模板、样例与 UI 设计参考 |

## 4. 功能复核记录（2026-12-25 10:32–10:40）

- `selftest.py`：**68/68 passed**（v2.8.1），覆盖 lint、大盘闸门、价位、资金、文档护栏、报告渲染、腾讯日线/快照解析、ulist 备路、pipeline 端到端、智能体运行时契约、动作概率合计与否决约束、结论前置与禁用措辞。
- 10 个脚本 `--help` 全部正常，`ast.parse` 全部通过；纯 Python 标准库实现，无硬编码路径、不依赖 cwd。
- 真实数据端到端：以 `trial-2026-12-25-pre/raw/`（601857 盘前）跑 `pipeline.py tencent` → `report.html` 34088 bytes、`report_data.json` 11131 bytes，无异常。
- `--ulist` 备路透传：合成 ulist 快照跑 `pipeline.py tencent --ulist` → `fund_flow[0].main_net = -0.2672`（亿元），日期由日线末根补为 2026-12-24，链路验证通过。
- 可移植性：skill 目录与 `dist/a-share-stock-analyst.zip` 逐文件 MD5 一致；解压到任意目录运行 selftest 全过。
- **2026-12-31 v2.8.1 复核**：新增 `intraday_signal.py`（富途 L1 分钟分时 + 分钟资金分档一阶差分，可复算类积/类突，证据等级 C，不改动作概率）；`answer_lint.py` 新增 `signal_spoof` critical 禁止冒充同花顺原生积/突，lint 扩至 21 项；`selftest.py` 68/68 passed；东华软件 12-31 实时盘中实测通过。
- **2026-12-29 v2.8.0 复核**：新增 `action_prob.py` 与第 5 类图，模板首屏改为三态概率与结论依据，`answer_lint.py` 扩至 20 项；`selftest.py` 64/64、`agent_runtime.py check-manifest` ok:true、`evals/score.py --self-test` good=100.0 bad=0.0（9 cases）；`examples/standard-answer.md` 0 critical / 0 warning、`examples/bad-answer.md` 5 critical / 6 warning；实物 12-29 东华软件盘中报告 `trial-2026-12-29-dhc-up/` 的 `verify-report` ok:true、`answer_lint --depth deep` PASS。

## 5. 产品级设计评审与开源对照

**设计合理性结论（v2.7.0 评审基线）**：v2.6.2 已具备规范的渐进式披露、纯标准库可移植性、15 条硬规则、算图分离、三级取数降级与 43 项回归；但作为「独立智能体」当时仍缺 7 项产品级能力：独立入口与状态机、统一工具结果契约与错误码、运行时限流/预检/熔断、证据账本与运行卡、任务级评测集、frontmatter 权限声明、明确拒绝清单。

**对照与借鉴**（详见 `references/agent-governance.md` §8）：

```mermaid
flowchart LR
  A["Agent Skills 规范<br/>渐进式披露 + allowed-tools"] --> G["v2.7.0 独立智能体"]
  G --> H["v2.8.0 结论前置 + 动作概率量化"]
  H --> I["v2.8.1 可复算盘中类积/类突（C 级提示）"]
  B["market-research-claude<br/>Harness 四件套 + evals"] --> G
  C["TradingAgents-astock<br/>东财串行节流 + 决策留痕"] --> G
  D["TradingWorkbench / Vibe-Trading<br/>目标先行 + 证据账本 + 拒绝清单"] --> G
  E["claude-for-financial-services-cn<br/>manifest 自检 + UNSOURCED"] --> G
  F["QVeris / TickDB 金融 MCP<br/>结构化契约 + 9 态错误码"] --> G
```

**落地清单**：`agent/AGENT.md` 状态机、`agent/agent-manifest.json` 清单、`agent/config.example.json` 配置、`scripts/agent_runtime.py` 运行时（ToolResult / 9 态错误码 / RateLimiter / preflight / check-manifest / RunCard / verify-report）、`evals/` 任务级评测、`references/agent-governance.md` 治理与拒绝清单、`SKILL.md` frontmatter `allowed-tools`。

## 6. 打包与迁移

见 `README.md` §5.1 与 §5.2：解压后运行 `python3 scripts/selftest.py`、`python3 scripts/agent_runtime.py preflight` 与 `check-manifest` 即可验证。宿主差异（富途 MCP 工具名不同或缺失）见 `references/data-sourcing.md`。
