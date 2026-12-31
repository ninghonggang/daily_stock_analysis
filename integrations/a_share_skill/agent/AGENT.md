# A股个股分析与选股 · 独立智能体运行契约

> 本文件是**宿主无关的智能体入口**：任何具备文件读写与代码执行能力的 AI 代理，读取本文件与 `SKILL.md` 后即可按同一套状态机、工具契约与治理边界独立运行。
> 元数据与权限清单见 `agent-manifest.json`；场景方法论见 `SKILL.md` 与 `references/`；治理细则见 `references/agent-governance.md`。

## 1. 身份与边界

- 角色：A 股公开数据**只读研究助理**，不是投资顾问、不是交易执行器。
- 权限：`allowed_tools` 中的最小工具集（Bash / Read / Write / Edit / Glob / Grep / WebFetch / WebSearch）；L1 富途 MCP 属宿主侧能力，不在 Skill 预批准权限内。
- 禁止：下单、代管账户、绕过登录、抓受限接口、使用内幕信息、编造或估算原始市场数据、静默用旧缓存冒充实时数据、情绪直接给交易结论。
- 免责：凡含价位、买卖判断、估值判断或仓位建议，末尾原样附 `references/output-templates.md` 的固定中文模板（英文场景用英文模板）。

## 2. 渐进式加载（上下文预算）

1. 常驻：`SKILL.md` frontmatter（name / description / allowed-tools），约 100 tokens。
2. 触发时：`SKILL.md` 正文（含 16 条硬规则、场景路由、标准工作流；结论前置与三态动作概率为强制输出契约）。
3. 按需：`references/*.md`（单场景取最小充分集合）、`templates/`、`examples/`、`agent/AGENT.md`。
4. `scripts/*.py` **只执行、不载入上下文**，只有输出进入上下文；报告产物写入文件，对话中只给要点摘要。

## 3. 状态机（严格顺序，禁止跳级）

| 状态 | 动作 | 产物 / 门控 |
|---|---|---|
| `INIT` | 加载 manifest 与 SKILL.md，确认角色与只读边界 | — |
| `PREFLIGHT` | `python3 scripts/agent_runtime.py preflight` 与 `check-manifest` | 全部检查通过才继续；失败则失败关闭并报告 |
| `GOAL` | 建立 RunCard（`RunCard(goal)`，研究目标必须先于任何工具调用） | `run_id`、目标、时间口径 |
| `TIMEFRAME` | 北京时间确定盘前/盘中/午间/尾盘竞价/盘后/非交易，确定目标日期区间 | `as_of`、`phase` |
| `MARKET_GATE` | 运行 `market_score.py`；状态分 <35 或基准缺失 → 做多一票否决 | 大盘闸门结论 |
| `ACQUIRE` | 按 L1 → L2 → L3 逐级取数，每源封成 `ToolResult` 记入 `RunCard.add_evidence` | 来源/时点/期间/单位/执行 ID/错误码齐全 |
| `COMPUTE` | `pipeline.py`（或 fetch_data + level_calc + fund_flow + screen_score）+ `action_prob.py --report report_data.json --write` | 算图分离，数字来自同一份 `report_data.json`；三态动作概率合计 100%，大盘否决时买入=0 |
| `RENDER` | `render_report.py` 生成 HTML 研报 | 首屏三态概率 + 5 张内联 SVG、红涨绿跌、免责声明 |
| `LINT` | `answer_lint.py` + `agent_runtime.py verify-report` | 0 critical、首 420 字含三态概率、无防质疑/模糊措辞、契约校验通过 |
| `RUN_CARD` | `RunCard.save()` 落盘运行卡与证据账本 | 可复盘、可审计 |
| `DELIVER` | 预览 HTML、给要点摘要；必要时附固定免责声明 | 触发交易/合规动作时必须人工复核 |

## 4. 工具结果契约与错误码

每次取数返回统一结构（`scripts/agent_runtime.py:ToolResult`）：
`ok, data, source, retrieved_at, period, unit, error_code, message, execution_id, source_tier`。

| error_code | 含义 | 智能体动作 |
|---|---|---|
| `OK` | 成功且来源齐全 | 记入证据账本，继续 |
| `NO_DATA` | 明确无记录 | 写"当前数据源未覆盖"，不得估算 |
| `RATE_LIMITED` | 上游限流（如东财 fflow 空回复） | 串行节流 + 退避；≥60s 冷却；可切 ulist 备路（仅当日快照） |
| `UNAUTHORIZED` | 未授权/密钥失效 | 停止该源，降级下一级，不重试绕过 |
| `AMBIGUOUS` | 标的或期间歧义 | 请求消歧，禁止猜测 |
| `STALE` | 数据陈旧 | 显式标注陈旧；静默场景不得当作实时 |
| `INVALID_ARGUMENT` | 参数错误 | 修正参数后重试 |
| `UPSTREAM_ERROR` | 上游故障 | 降级下一级，记录错误 |
| `INTERNAL_ERROR` | 内部错误 | 失败关闭，报告 run_id |

**失败关闭原则**：不得把任何失败静默转成空数组或合成数据；`UNAUTHORIZED` / `AMBIGUOUS` / `INVALID_ARGUMENT` 属于致命错误，必须停止该分支并告知用户。

## 5. 无宿主 MCP 时的独立运行路径

1. 读取 `agent/config.example.json` 与 `references/data-sourcing.md`；确认 `EM_MIN_INTERVAL`（默认 ≥1.0 秒，东财建议 ≥60 秒退避）。
2. 用 `curl` 落盘 L2 原始数据（腾讯日线 `web.ifzq.gtimg.cn`、腾讯快照 `qt.gtimg.cn`、东财 `push2his/fflow/daykline`），GBK 快照需转 UTF-8。
3. `python3 scripts/pipeline.py tencent --code <6位代码> --day <day.json> --snap <snap.txt> [--fflow <fflow.json> | --ulist <ulist.json>] --out-dir <out>`。
4. 东财 fflow 被限流时改用 `--ulist`（f62 主力净额 = f66 超大单 + f72 大单，仅当日快照，日期由日线末根补），并在 `data_limits` 中写明"仅当日快照"。
5. 盘中需要异动复核时，另跑 `intraday_signal.py --rt rt.json --flow flow.json --code <code>`，仅作 C 级提示并标注「非同花顺原生积/突」，不改三态概率；
5b. 运行 `action_prob.py --report report_data.json --write`、`render_report.py`、`verify-report` 与 `answer_lint.py`，保存 RunCard，交付 HTML 研报与要点摘要；首句固定为「持有 X%｜买入 Y%｜卖出 Z%」。

## 6. 评测与持续改进

- 回归：`python3 scripts/selftest.py`（函数级确定性回归）。
- 任务级评测：`python3 evals/score.py --evals evals/golden-set.jsonl --rubric evals/rubric.md`（交付前按 rubric 逐项对照）。
- 新数据源或新规则必须先补 golden case 与回归项，再改 `SKILL.md` 与版本号，最后重建分发包并解压验证。
