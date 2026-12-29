# 智能体治理与产品级设计（v2.8.0）

本文件记录本技能升级为**独立智能体**时的治理规则、工程取舍与开源借鉴来源。与 `SKILL.md` 硬规则的关系：硬规则约束"分析结论怎么说"，本文件约束"智能体怎么运行、何时拒绝、如何审计"。

## 1. 三层解耦

| 层 | 本技能对应 | 职责 |
|---|---|---|
| 数据层 | `scripts/fetch_data.py` + L1 MCP / L2 公开接口 / L3 Tushare | 事实与口径：来源、时点、期间、单位、错误码 |
| 方法论层 | `SKILL.md` + `references/*.md` | 分析流程、阈值、措辞与输出规范 |
| 编排层 | `agent/AGENT.md` + `scripts/agent_runtime.py` | 状态机、预检、证据账本、运行卡、交付门控 |

不整体合并外部平台（避免双套调度/会话/权限）；工具按任务裁剪，脚本只执行不载入上下文（渐进式披露）。

## 2. Harness 四件套

- **Context**：运行期数据落 `RunCard.evidence`，统一 `ToolResult` 契约；跨轮上下文不靠记忆补数字。
- **Memory**：`RunCard` + 证据账本（JSONL 可导出）作为跨 run 台账，记录 run_id、目标、来源、决策、自检。
- **Trace**：每次运行卡附「执行记录」块；关键数字带 `execution_id` 可回溯到工具调用。
- **Output**：`report.html` / `report_data.json` / `run_card.md` 三类产物，目录由调用方指定，不硬编码路径。

## 3. 确定性结果契约与失败关闭

```
ToolResult = {ok, data, source, retrieved_at, period, unit,
              error_code, message, execution_id, source_tier}
```

- 错误码 9 态见 `agent/agent-manifest.json`；**缺值、限流、未授权、歧义、陈旧必须区分**，禁止把所有失败压成空数组。
- 金融场景「宁可拒绝，不可欺骗」：上游超时/限流时**不静默返回旧缓存**；缓存仅可在用户显式要求时启用并标 `STALE`。
- 实体消歧、期间对齐、单位校验在工具封装层完成（A 股成交量单位为"手"）；回测类使用需以 `snapshot_timestamp` 物理锁定时间轴，防止未来函数。

## 4. 限流与运行保障

- 东财 `push2his/fflow/daykline` 实测对出口 IP 速率限制（TLS 成功但空回复，冷却约 45–60s）；同域其他端点正常。
- 运行层 `RateLimiter` 默认串行、间隔 ≥1.0s + 0.1–0.5s 随机抖动，可用 `EM_MIN_INTERVAL` 调低速度；fflow 退避 ≥60s，最多 3 次。
- 备路：东财 `ulist.np` 当日快照（f62 主力 = f66 超大单 + f72 大单），无历史序列，须在 `data_limits` 显式说明。

## 5. 明确拒绝清单

1. 编造或估算原始价格、成交量、资金、财务数字。
2. 用空数组或过期缓存冒充实时数据；把旧缓存标成"实时"。
3. 情绪分数直接给出交易结论（缺少可验证因果与反证）。
4. 把聚合新闻当作原始公告；无来源时展示溢价折价等制造虚假精确值。
5. 断言特定主力/机构的建仓、出货或拉升意图。
6. 承诺收益，或把主观情景概率称为"胜率/上涨概率"。
7. 绕过登录、抓取受限接口、使用内幕信息、接入券商自动交易。
8. 首段未给三态动作概率或概率合计不为 100%，大盘做多否决时买入 >0。
9. 用防质疑/模糊措辞（「评估建议，非卖出指令」「倾向于/大概率/不排除/信号不足/择机」）代替具体数字、价位与触发条件。
8. 整体合并外部平台造成本技能双套调度与权限。

## 6. 人工复核与合规边界

- 默认只读；不下单、不代管账户、不自动开户、不承担合规风险，定位为"副驾驶"而非"机长"。
- 触发交易、客户沟通、估值变更对外发布、合规申报或重大资本决策时强制人工复核：**工具可用 ≠ 获准执行**。
- 含具体价位/买卖/估值/仓位判断时，末尾原样附固定免责声明（中文场景中文模板，英文场景英文模板）。

## 7. 评测与回归

- 函数级：`scripts/selftest.py`（64 项确定性回归）。
- 任务级：`evals/golden-set.jsonl` + `evals/rubric.md` + `evals/score.py`（9 条 golden case，确定性评分 ≥85 且无一票否决才进人工复核；结论前置与三态概率为一票否决维度）。
- 契约级：`agent_runtime.py preflight` / `check-manifest` / `verify-report`。
- 新增规则或数据源须同步补 golden case 与 selftest 回归；跨宿主/跨模型至少各跑一次 golden-set。

## 8. 开源借鉴映射

| 参考项目 / 规范 | 借鉴点 | 本技能落点 |
|---|---|---|
| Anthropic Agent Skills 规范 | 三级渐进式披露、frontmatter 权限声明、≤500 行正文、可移植 | `SKILL.md` + `allowed-tools` + 纯标准库 |
| `market-research-claude` | Harness 四件套、agent–skill 白名单、evals/golden-set + rubric | `agent/manifest` + `RunCard` + `evals/` |
| `TradingAgents-astock` | 东财串行节流 + 抖动（≥1s，批量语义）、决策绩效留痕思路 | `RateLimiter` + `RunCard.decisions` |
| `TradingWorkbench` / `Vibe-Trading` | Research Goal 先于工具、证据账本、run card、启动预检、默认只读、明确拒绝清单 | `AGENT.md` 状态机 + `preflight` + 第 5 节 |
| `claude-for-financial-services-cn` | manifest 自检、无出处标 `[UNSOURCED]`、只出草稿不发布、A 股制度原生 | `check-manifest` + `verify-report` + 硬规则 |
| QVeris / TickDB 金融 MCP 指南 | 结构化结果契约、明确错误码、单位/期间/来源保真、失败关闭、防未来函数 | `ToolResult` + `ERROR_CODES` |
| MCP Roadmap / 金融代理实践 | 工具按意图裁剪、缓存 ttl/陈旧标记、渐进式发现 | `allowed_tools` 最小集 + `cache.silent_stale_fallback=false` |

注：以上为 2025–2026 年公开项目文档与规范的综合对照，具体星数/版本会随时间变化，选型以各仓库当前文档为准。
