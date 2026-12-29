# 开源项目复核与设计依据（2026-12-23 首版，2026-12-24 源码深读补充）

star 数来自 GitHub API / GitHub 搜索页（2026-12-23 首版、2026-12-24 补充查询，实时变动）。Google 搜索只返回了社媒与视频讨论（如 "This 70K Star AI Stock Agent" 对应 daily_stock_analysis），未提供额外可核对的数据，因此以 GitHub 为准。

## 一、高星项目清单

| 项目 | Stars | 类型 | 合理之处 | 边界 / 不照搬的原因 |
|---|---:|---|---|---|
| TauricResearch/TradingAgents | 127,089 | 多智能体投研（TS，v1.0.3） | 主 agent 规划 + 4 个专家（股票研究/宏观/量化/风险）+ 15 类技能（公司快照、财报前瞻与复盘、DCF、相对估值、情景分析、技术分析、组合复盘、论点复核等）；**每个数字标来源、文末编号来源清单**；只研究不下单 | 依赖 Tauric API key（申报文件/财报/新闻）；多角色 LLM 成本高；结论不可验证 |
| ZhuLinsen/daily_stock_analysis | 78,675（12-24） | 自选股每日分析+推送 | 决策仪表盘结构好：结论、评分、趋势、买卖点位、风险警报、催化、操作检查清单；20 种内置策略；GitHub Actions 零成本定时；多市场；**源码内还含阶段决策护栏、canonical 决策口径、8 态数据质量门控、后验评估闭环**（见第五节） | 免费源限流/接口变动不保证稳定；需要部署与密钥；作者声明仅供学习 |
| virattt/ai-hedge-fund | 65,239 | 多角色 LLM 基金 | 投资者人格 + 风控 + 组合经理分工；纸面交易哈希链账本（NAV 是记录不是重置）；带回测与基准对比 | 依赖 Financial Datasets API；教育用途；无 A 股；不实盘 |
| microsoft/qlib | 51,318 | AI 量化平台 | 因子库 + 模型 + 回测 + point-in-time 数据观 | 需自备数据与学习成本；是研究平台不是问答工具 |
| akfamily/akshare | 23,849 | 数据接口库 | 免费、覆盖广，适合作为取数参考 | 接口易变、限流 |
| AI4Finance FinGPT / FinRL / FinRobot | 21,846 / 17,373 / 8,639 | 金融大模型 / 强化学习 / Agent 平台 | 领域模型与 RL 交易框架完整 | 偏研究与美股，部署重 |
| microsoft/RD-Agent | 15,876 | 因子/模型自动演化（Qlib） | 假设→实现→回测→反馈闭环，因子可审计 | 仅 Linux/Docker；LLM 生成代码需迭代；声明不适用实际投资 |
| myhhub/stock | 15,705 | A股数据+选股+回测 | 200+ 条件综合选股、11 策略、61 种 K 线形态、筹码分布（CYQ）、指标对齐同花顺/东财 | 依赖东财/同花顺反爬（代理、Cookie）；阈值硬编码；回测无手续费滑点；自动交易仅打新 |
| shy3130/tick-stock-panel | 9,304 | A股策略+监控+回测工作台 | 自托管、插件化、LLM 辅助策略定制 | 偏工程平台，不解决"单次回答的纪律" |
| ArvinLovegood/go-stock | 8,466 | 桌面分析工作台 | 15 路买卖点信号、每日复盘、盘前策略、本地 REST + MCP | 桌面应用，需本地部署 |
| wbh604/UZI-Skill | 7,862 | 个股深度分析 Skill（已上架 WorkBuddy） | 66 位评审团 × 9 大流派 × 22 维 × 22 机构方法；**13 条机械自查 gate（critical 不过不出报告）**；**缺失值不伪装成 0/False、无证据规则弃权、全员弃权≠看空**；三档深度 lite/medium/deep | 采集与渲染重、依赖多个网页数据源；评分体系复杂，不适合轻量问答 |
| simonlin1212/TradingAgents-astock | 4,254 | A股版多智能体 | **7 分析师：市场/舆情/新闻/基本面/政策/游资/解禁** + 质量门控 + 多空辩论 + 三方风控 + 组合经理；免费数据源（mootdx/腾讯/东财/新浪/同花顺/财联社/百度）；T+1、涨跌停、手数约束 | 无北向数据；历史复盘时估值/一致预期/解禁/新闻只有当前值（前视失真）；方向正确率≠回测；样本 <20 条是噪音；不给价位与仓位 |
| AlphaGBM/skills | 3,512 | 研究型 Skills 集（24 个任务包） | **显式声明 data / access / usage 限制**；"no synthetic fallback, fabricated dates, prices"；Python 脚本零依赖；证据先行 | 数据集与账户查询需付费 API key；偏美股/期权 |
| TNT-Likely/PanWatch | 2,718 | AI 盯盘监控 | 组合洞察、实时提醒、多市场 | 监控工具，不做方法论约束 |
| qusong0627/QuantMind | 2,128 | Qlib + RD-Agent 量化平台 | 因子挖掘 + 回测一体 | Docker/重基础设施 |
| YoungCan-Wang/WyckoffTradingAgent | 801 | 威科夫量价 Agent + A股选股 | **研究/交易许可分离：候选 ≠ 买单**；NEUTRAL/RISK_ON 禁新开；"警告只观察，确认破位才 EXIT/TRIM"；无人值守只自动改止损；**待批准队列 12 小时过期**（隔夜按旧价成交不作数） | AGPL-3.0；依赖付费数据源与云服务；重运维 |
| bharinosha/stock-research / yennanliu/InvestSkill / wudengyao/stock-analysis-team | 521 / 306 / 193 | 同类 Skills | 与 AlphaGBM、多 agent 股神框架同源思路 | 多为美股或提示词汇编 |
| xiongcp/stock-skill | 140 | 确定性 K 线结构 Skill | **算图分离**（脚本算一次，图只读结果，禁止看图猜数）；**先大盘后个股，大盘状态分 <35 一票否决做多**；**零前视**；三重障碍风控（入场区/硬止损/TP1/TP2/移动保本）；**概率术语边界**（规则分不叫胜率，回测胜率须附样本量与 Wilson 区间）；`DATA_UNAVAILABLE` 不补数；`lint_response.py` 回复守门 | star 少但工程纪律最完整；偏技术面，基本面/新闻不在范围 |

## 二、三条复核结论

1. **高星 ≠ 预测力**。头部项目（TradingAgents 12.7 万、daily_stock_analysis 7.9 万、ai-hedge-fund 6.5 万）卖点是"能跑的多角色系统 + 话题性"；多个项目自己在 README 里写明"不是回测、样本小是噪音、仅供学习"。star 反映工程完成度与传播度，不构成有效性证据。
2. **真正稀缺的是纪律，不是编排**。最有价值的做法反而出现在小体量 Skill 里：来源编号（TradingAgents）、机械自查 gate 与缺失值处理（UZI-Skill）、大盘闸门/算图分离/概率术语边界（xiongcp）、候选≠买单与信号过期（Wyckoff）。
3. **问答型 Skill 不应复制平台**。取数用宿主已有能力、计算用确定性脚本、判断用规则约束，是成本最低、最可审计的形态。

## 三、v2 吸收与不吸收

| 来源 | 吸收为 | 落在哪 |
|---|---|---|
| TradingAgents | 关键数字来源编号 + 文末来源清单 | `output-templates.md`、`answer_lint.py` |
| TradingAgents-astock | 多空对辩、A股特色数据（龙虎榜/游资/解禁/质押）、T+1/涨跌停、方向正确率≠回测、样本<20 噪音 | `single-stock.md`、`data-sourcing.md`、`screening.md` |
| UZI-Skill | 13 条机械自查 gate、缺失值不伪装、全员弃权≠看空、三档深度 | `SKILL.md`、`answer_lint.py` |
| xiongcp/stock-skill | 大盘闸门与一票否决、算图分离、无合成兜底、三重障碍与保本移动、概率术语边界、前视偏差 | `SKILL.md`、`technical-levels.md`、`trade-plan.md`、`data-sourcing.md` |
| WyckoffTradingAgent | 候选≠买单、警告只观察、确认破位才减仓、信号 12 小时过期、只自动止损 | `SKILL.md`、`screening.md`、`trade-plan.md` |
| AlphaGBM/skills | 显式 data/access/usage 边界声明 | `SKILL.md` 开头 |
| daily_stock_analysis | v2.2：决策仪表盘字段（结论/评分/趋势/买卖点位/风险/催化/检查清单）；v2.4 源码深读后增补五项纪律，见第五节 | `output-templates.md`、`decision-discipline.md`、`data-sourcing.md`、`answer_lint.py`、`SKILL.md` |

不吸收：多 agent 编排与 LLM 角色扮演（成本高、结论不可验证，用"多空对辩清单"替代）；爬虫与数据采集（宿主已有取数能力）；回测引擎与因子挖掘（超出问答边界，需要时指向 qlib / RD-Agent / StockAgent）；付费数据源与密钥管理。

## 四、何时推荐用户换用其他工具

- 需要真实历史回测、因子挖掘：qlib、RD-Agent、StockAgent（需自备数据与算力）。
- 需要每日自动盯盘/推送：daily_stock_analysis、PanWatch、go-stock。
- 需要 A 股龙虎榜/游资/解禁的细粒度数据：TradingAgents-astock 的数据源组合（mootdx/东财/同花顺）或 akshare。
- 需要期权/美股深度：AlphaGBM/skills。
- 需要因子诊断、选择偏差校正（Purged CV、Deflated Sharpe Ratio）：`ml4t/diagnostic`（Stefan Jansen ML4T 生态）。

## 五、v2.4 源码深读补充：daily_stock_analysis（2026-12-24）

首版复核只看了 README 与高星概览，对 DSA 的吸收仅一行"决策仪表盘字段"。本次 clone 全仓（1486 文件、约 20 万行 Python、MIT、arXiv 2608.26990、最新提交 2026-12-23）实读核心源码与契约文档，发现其真正值钱的是把"分析纪律"工程化：

| 源码位置 | 机制 | v2.4 吸收为 / 落点 |
|---|---|---|
| `src/phase_decision_guardrail.py`、`src/analyzer.py` 的 `SYSTEM_PROMPT` | 盘前/盘中/午休/尾盘竞价/盘后/非交易六阶段的 `phase_decision` 与即时动作禁词 | 六阶段动作窗口 + 即时措辞禁词 → `decision-discipline.md` 第一节、`answer_lint.py` 的 `phase_guard` |
| `docs/decision-signals.md`（`decision-scale-v1`、`guardrail_reason`、`MIN_ACTIONABLE_CONFIDENCE`） | 分数区间与最终 action 不一致须写原因；可执行 buy/add 需失效条件与合法价格关系 | 动作一致性与 `护栏理由`（不照搬其 0–100 分，改用本技能已有健康度/证据等级/赔率）→ `decision-discipline.md` 第二节 |
| `src/analysis_context_pack_prompt.py`、`docs/analysis-context-pack.md` | 8 态字段状态（available/missing/not_supported/fallback/stale/estimated/partial/fetch_failed）+ 核心块降级不得高置信 + 提示词注入防护 | 8 态门控与 `数据限制` → `decision-discipline.md` 第三节、`answer_lint.py` 的 `quality_guard` |
| `docs/screening-engine.md`「日线新鲜度」 | 盘前只认上一收盘日、盘中覆盖上一收盘日、收盘后须含当日；盘中缓存收盘后作废；逐行交易日校验 | 日线新鲜度门控 → `data-sourcing.md` 第十节 |
| `docs/decision-signals.md`「后验评估与 ReviewMemory」 | 命中率/MAE/outcomes；completed <30 不解读命中率，样本不足固定 `observe` 不给置信偏移；历史命中率不得变仓位信号 | 后验口径与样本门槛 → `decision-discipline.md` 第四节、`answer_lint.py` 的 `posterior_sample` |

**可选增强（未吸收，留待数据可得时）**：`signal_attribution` 六字段（技术/舆情/基本面/市场贡献度 + 最强看多/看空信号）、`chip_structure` 筹码结构（获利比例/平均成本/集中度）、`strategies/*.yaml` 20 种带量化判据的策略卡片、✅⚠️❌ 检查清单。原因：本技能是宿主无关的问答型 skill，不保证筹码分位等数据可得，强行加入易诱发编造，且会显著膨胀体积。

**仍不吸收**：FastAPI/SQLite/通知渠道、定时调度、多 Agent 编排、爬虫与回测引擎、浏览器近分候选轮换（基于匿名 `variant_seed`）。再次验证第三节第 3 条结论：问答型 skill 不该复制平台。

## 六、2026-12-24 新增横向对照

| 项目 | Stars | 许可 | 可学之处 | 边界 / 不吸收 |
|---|---:|---|---|---|
| `ZhuLinsen/alphasift` | 826 | Apache-2.0 | DSA 同源选股引擎：YAML 多因子、公告排雷、14 工具 MCP、**公开 T+N 验真账本**（后验留痕的最佳参考） | 完整选股服务与 MCP，超出问答边界；思路已由第五节后验口径覆盖 |
| `Weaxs/stock-analysis-plugin` | 123 | MIT | 显式"事实与推断分开""列来源""下次财报该验证什么"；支持**跟踪投资逻辑并按原口径复核** | 73 工具 + 21 skills 插件，依赖 MCP 与多市场数据源；论点跟踪思路可借鉴，插件本体不引入 |
| `belos-street/stock-analytics-agent` | 58 | MIT | 工具统一信封 `{ok, data, meta}` 带 `source/asOf/unit`；计算层由工具计算不靠心算；合规词表；强制空方论点 | 双运行时（托管 IDE + LangChain.js CLI）属平台形态；其"统一信封 + 不靠心算"与本技能算图分离一致 |
| `ml4t/diagnostic` | 63 | MIT | Purged CV、Deflated Sharpe Ratio、选择偏差校正、因子诊断 | 仅作"何时该转专业库"的指向；本技能不内置回测，不自行造权重校准结论 |
