# 取数、来源与口径

## 同花顺积/突与盘中近似信号（v2.8.1）

同花顺「积」「突」为 Level-2 付费客户端自研指标，官方仅公开条件描述、未公开阈值与公式，公开接口不提供该字段（`d.10jqka.com.cn` 返回 403/forbidden）。宿主只有富途连接器时，可用 L1 `quote_rt_data`（分钟 OHLCV）+ `quote_capital_flow`（分钟资金分档累计净额）经 `scripts/intraday_signal.py` 做可复算的类积/类突检测；分钟主力净增量由 `big_in_flow + super_in_flow` 一阶差分得到。输出证据等级 C、盘中未收盘标记与 `affects_action_probs=false`，禁止表述为「同花顺积/突」。

## 一、三级取数路由（逐级降级，不跳级）

| 级别 | 数据源 | 覆盖 | 何时用 |
|---|---|---|---|
| **L1（首选）** | 富途牛牛 MCP（`mcp__futu-mcp__*`） | 实时行情、日/周/月 K 线、资金流向历史、估值明细（PE/PB 分位 + 板块排名）、三大报表、机构评级/研报、板块 | 宿主已装富途连接器时一律先走这层 |
| **L2（降级）** | 东方财富 / 腾讯公开接口 | 行情快照、日线、资金流分档（东财口径） | L1 未连接、未覆盖、报错或无结果 |
| **L3（校验/补缺）** | Tushare Pro（`api.tushare.pro`） | 全市场日线 `daily`、复权因子 `adj_factor`、交易日历 `trade_cal`、`daily_basic`（PE/PB/换手） | L1/L2 的日线交叉校验与补缺；不单独作为唯一源 |

**降级链**：L1 → L2 → L3 → 宿主内置联网检索（`domain_search` / WebSearch）补充 → 用户提供数据 / 标注"数据缺失"。

**权威优先级**：交易所、公司公告、统计局 = 一手；富途 = 商业行情口径（L1，行情/资金/估值/财报结构完整）；东财/腾讯 = 第三方行情口径（L2）；Tushare = 数据商口径（L3，作交叉校验）。媒体/研报引用一律标"媒体名 + 日期 + 非一手，需核实原文"。

### 三级之间的分工（重要）

- **MCP 只能由宿主侧调用**：`mcp__futu-mcp__*` 是宿主暴露给 AI 的工具，`python3` 脚本无法直连，系统也没有独立 `mcp` CLI。标准分工是：**AI 在对话里调 MCP 拿 JSON → 落盘 `trial-XXXX/{code}/*.json` → `scripts/fetch_data.py` 归一化 → `scripts/pipeline.py` 串起计算与渲染**。
- **富途 5 个必取工具**：
  - `quote_stock_quote(code_list=[...])` → `data.quote_list[]`（批量行情）
  - `quote_cur_kline(symbol, num≤370, ktype=2 日线, autype)` → `data.kline_list[]`（`*_price` 字段、`date` 为 int）
  - `quote_capital_flow_history(symbol, period_type="DAY", count)` → `data.flow_list[]`（`capital_flow_item_time` 毫秒时间戳，金额单位元）
  - `quote_valuation_detail(symbol, valuation_type=1 即 PE, interval_type=3 即 1Y)` → `data.trend` / `plate_distribution` / `market_distribution`
  - `quote_financials_statements(symbol, statement_type=1 利润表, financial_type=11 累计季报, limit)` → `data.report_list[].item_list[]`（`display_name`/`data`/`yoy`）
- **L3 Tushare 当前能力边界**（实测本机 token）：`stock_basic` / `daily` / `weekly` / `monthly` / `adj_factor` / `trade_cal` / `daily_basic` 可用，但 `daily_basic` 限频严厉（初 1 次/分钟，反复调用后降为 1 次/小时）；`moneyflow`、`hsgt_top10`、`top_list`、`stk_limit`、`stk_factor`、`fina_indicator`、`income`、`balancesheet`、`cashflow` 均 40203 无权限。**要拿资金流/财务/龙虎榜这些，需升到 5000 积分档**（覆盖 A 股/转债/基金/期货/期权 + 低频行情 + 财务 + 参考数据[质押/解禁/回购/增减持/龙虎榜/融资融券] + 概念板块）。
- **口径冲突并列**：富途资金流是商业口径（`main_in_flow` 元，main=super+big），东财按单笔金额分档，同日数字可差 30%+；研报 `sources` 里写明 `L1/L2/L3`，冲突时并列不取舍。

### L2 东财/腾讯公开接口（可直接 curl，无需 token）

三个接口都在宿主机上实测可用（2026-12-25）。落盘后交 `fetch_data.py tencent` 归一化。

| 用途 | URL（GET） | 返回结构 | 关键字段 |
|---|---|---|---|
| **日线**（腾讯，前复权） | `https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh601857,day,,,300,qfq` | `{"code":0,"data":{"sh601857":{"qfqday":[[date,open,close,high,low,vol],...]}}}` | **列序是 open, close, high, low**（close 在 high/low 之前！）；date 为 `YYYY-MM-DD` 字符串；n 根上限约 640。深市前缀 `sz`，沪市 `sh`，北交 `bj` |
| **快照**（腾讯） | `https://qt.gtimg.cn/q=sh601857`（可批量 `q=sh601857,sz002065`） | 纯文本 `v_sh601857="1~中国石油~601857~12.51~12.78~..."`，`~` 分隔 88 段 | 0=市场标志 1=名称 2=代码 3=现价 4=昨收 5=今开 6=成交量(手) 30=时间戳 31=涨跌 32=涨跌幅% 33=最高 34=最低。**多只票会返回多行 `v_xxx="..."`，必须按代码选段**（`fetch_data.py tencent` 已用 `--code` 自动匹配）。编码 GBK，需 `iconv -f gbk -t utf-8` 或 `decode("gbk")` |
| **资金流分档**（东财） | `https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get?lmt=0&klt=101&secid=1.601857&fields1=f1,f2,f3,f7&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65` | `{"data":{"code":"601857","klines":["2026-12-24,main,small,medium,large,super,...",...]}}` | 每行逗号分隔：0=日期 1=主力净额 2=小单 3=中单 4=大单 5=超大单（单位元，`fetch_data.py` 除 1e8 转亿）；`secid` 前缀 `1.` 沪市 / `0.` 深市 |

**实测注意（2026-12-25 复查，含限流证据）**：

- **东财是主动限流，不是代理断了**。测法：同一出口 IP 直连与走 Clash 代理结果一致；TLS 握手成功、证书校验通过，随后 `curl: (52) Empty reply from server`。随后对东财其他端点（`push2his.../kline/get`、`push2.../stock/get`）立即恢复 200，说明不是全站封禁而是**速率限制**。实测恢复节奏：连续请求后约 **45 秒**冷却可恢复一次成功；冷却 60 秒/90 秒后再打 fflow 仍空。**可行做法**：每次只抓一个 URL、**间隔 ≥60s**、失败退避重试 2–3 次；或换出口 IP；或改走下面的实时资金流备路。
- **东财实时资金流备路（`ulist.np/get`，push2 域，实测 200）**：`https://push2.eastmoney.com/api/qt/ulist.np/get?secids=1.601857&fields=f12,f14,f2,f3,f62,f184,f66,f69,f72,f75,f78,f81,f84,f87` → `data.diff[]`：f12 代码 / f14 名称 / f2 现价(分) / f3 涨跌幅 / **f62 主力净额(元)** / f184 主力净占比% / f66 超大单净额 / f69 超大单占比 / f72 大单净额 / f75 大单占比 / f78 中单净额 / f81 中单占比 / f84 小单净额 / f87 小单占比。**只有当日快照**（无历史序列），要看连续天数用 `push2his.../fflow/daykline/get`（历史）；两者同源同口径（主力 = 超大单 + 大单）。
- 腾讯两个接口（`web.ifzq.gtimg.cn` 日线、`qt.gtimg.cn` 快照）在同样网络下稳定可达，且**不吃限流**，可连续抓多只。请求头带 `-A "Mozilla/5.0"`；东财还建议带 `Referer: https://quote.eastmoney.com/`。
- L2 全挂时降级到 L3 Tushare（只能补日线）或让用户提供数据。

**L2 落盘命名（与 `trial-*/raw/` 一致）**：

```bash
curl -s "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh601857,day,,,300,qfq" -o raw/day_sh601857.json
curl -s "https://qt.gtimg.cn/q=sh601857" | iconv -f gbk -t utf-8 > raw/snap.txt
curl -s -A "Mozilla/5.0" "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get?lmt=0&klt=101&secid=1.601857&fields1=f1,f2,f3,f7&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65" -o raw/fflow_1.601857.json
python3 scripts/fetch_data.py tencent --code 601857 --snap raw/snap.txt --day raw/day_sh601857.json --fflow raw/fflow_1.601857.json --out-dir raw
```

fflow 被限流（empty reply）时改走实时快照备路（只得到当日一行资金流）：

```bash
curl -s -A "Mozilla/5.0" "https://push2.eastmoney.com/api/qt/ulist.np/get?secids=1.601857&fields=f12,f14,f2,f3,f62,f184,f66,f69,f72,f75,f78,f81,f84,f87" -o raw/ulist_1.601857.json
python3 scripts/fetch_data.py tencent --code 601857 --snap raw/snap.txt --day raw/day_sh601857.json --ulist raw/ulist_1.601857.json --out-dir raw
```

`fetch_data.py tencent` 的归一化产物与 L1 完全同构（`bars.csv`/`flow.csv`/`snapshot.json`），可直接接 `pipeline.py tencent`（同样支持 `--ulist`）或任何下游脚本。

### 其他宿主没有富途 MCP 时怎么办

- **工具名映射**：`mcp__futu-mcp__*` 是 WorkBuddy 宿主的命名（`mcp__<连接器id>__<工具名>`）。Claude Code 等同规律（`mcp__futu-mcp__quote_stock_quote`）；别的宿主可能叫 `<server>_quote_stock_quote` 或根本不暴露。**以宿主实际列出的工具为准，不要硬编码前缀**；SKILL.md 里写的 `quote_stock_quote` 是工具后缀名。
- **挂得上就用 L1，挂不上直接走 L2**（上表三条 curl 命令），不要停在"没有富途所以做不了"。
- **两者都没有**（无网络/无 shell）：走 §5 手工降级——让用户贴数据，或输出"数据缺失"并说明缺口，不得编造。

### 检索委派规范（domain_search / WebSearch 类工具通用）

- 一句话检索意图：标的/代码 + 大方向。例：`东华软件（002065）2026年12月21日以来股价走势、成交、资金流向与最新消息`。
- 禁止：拆成字段清单、要求输出表格/报告、写"全面/详细/深入/覆盖以下 N 个方面"。
- 可并行 2–4 条：个股行情资金、板块与题材、公告与催化、宏观/商品联动。

## 二、单股取数清单

| 类别 | 字段 | 备注 |
|---|---|---|
| 行情 | 近 5–10 日 OHLCV、成交额、换手、振幅、5/10/20/60 日涨跌、52 周高低 | 盘中数据标"未收盘" |
| 技术 | MA5/10/20/30/60/250、近期高低点、缺口、量比 | 可用 `level_calc.py` |
| 资金 | 超大单/大单/中单/小单净额（当日、3/5/10/20 日）、主力净额与连续同向天数、融资余额与净买入、龙虎榜、北向 | 标注平台口径；计算与判据见 `fund-flow.md` |
| 基本面 | 最新财报营收/归母/扣非/同比、经营现金流、负债率、毛利率、ROE | 注明报告期 |
| 估值 | PE-TTM、PB、股息率、历史分位、行业中位数 | 周期股注明 PE 陷阱 |
| 预期 | 机构评级家数、一致目标价、盈利预测（含下一年） | 标"非一手，需核实原文" |
| 催化 | 近 30 日公告、新闻、政策、行业数据、商品价格 | 标日期 |
| 板块 | 所属行业/概念、板块当日与近 5 日涨跌、板块资金流 | 判断个股 vs 板块强弱 |

## 三、选股取数清单

- 大盘：上证/沪深300/创业板/科创50/中证1000/中证2000 涨跌与成交额、涨停/跌停家数、连板高度；
- 行业：申万一级近 5/10 日涨跌、主力净流入排名；
- 候选池：估值、成长、质量、量价、资金字段（见 `screening.md` 打分表）；
- 排雷：解禁日历、减持公告、业绩预告、监管公告、ST 名单。

## 四、口径陷阱（必须核对）

1. **盘中 vs 收盘**：10:00 的"收盘价/最新价"字段常是最新价，不能当收盘价；回答里写"截至 10:01 盘中"。
2. **陈旧页面**：搜索结果里可能混入去年同日的旧文（价格、市值、同比全对不上），用价格/市值/日期交叉校验，明显矛盾的整条丢弃。
3. **主力资金口径**：东财按单笔金额分超大单/大单；同花顺、腾讯、证券时报口径不同，数字可差 30%+；并列来源或注明"某平台口径"。主力=超大单+大单为估算口径，大单可拆单、对倒可双边制造大单，单日不可定性；完整判据与措辞边界见 `fund-flow.md`。
4. **PE 口径**：动态 PE（年化当期）、TTM、静态 PE 不同；破净股 PB 优先；周期股盈利高点 PE 低是陷阱。
5. **复权**：均线与历史高低点必须用前复权；除权缺口不等于真实下跌。
6. **归母 vs 扣非 vs 净利**：写"归母净利润"，扣非为负要单独指出。
7. **成交额单位**：亿元 / 万元 / 万手 / 手，换算后再比较；1 手 = 100 股。
8. **H 股与 A 股**：同一公司两地价格不同，A/H 溢价率单独列；不要拿 H 股价格算 A 股市值。
9. **日线字段顺序**：不少公开行情接口的日线行序是 `date, open, close, high, low, volume`（收盘价在最高/最低之前），组装 CSV 前先核对列序；再用"脚本算出的昨收 = 实时快照的昨收"交叉校验，不一致先查字段映射而不是改结论。
10. **富途字段命名**：K 线是 `kline_list[]` + `open_price/close_price/high_price/low_price` + `date` 为 int(20261225) 且带 `time_key`(ms)；资金流是 `flow_list[]` + `capital_flow_item_time`(ms) + `main_in_flow` 等（元）；行情是 `data.quote_list[]`。`fetch_data.py` 已按实测形态归一化，改前先看它的 docstring。
11. **盘中量能**：盘中拿到的当日成交量只是部分时段（一条 9:40 快照可能只有 20 日均量的 7%），**不得据此写"放量/缩量"**；`pipeline.py` 会把它写进 `data_limits`，量能判断须等收盘。

## 五、数据缺失时怎么办

- 缺失字段：写"当前数据源未覆盖"，不用相近数字替代，不凭记忆补。
- 多源冲突：列两个来源 + 采信理由（优先交易所/公告/一手），或写"数据源冲突，需进一步核实"。
- 财务滞后：用最近一期报告并写"截至 2026Q3"，不把旧报告说成最新季度。
- 停牌/新股/退市风险：直接标注不适用框架。

## 六、快速校验（拿到数据后 30 秒内做）

- 价格 × 股本 ≈ 市值？（总股本/流通股本分开）
- 成交额 ÷ 成交量 ≈ 均价，是否落在当日最高最低之间？
- 涨跌幅 ≈（现价/昨收 − 1）？
- 日期是否为最近交易日？
- 同一指标两个来源是否一致？（如 12-24 收盘：富途/Tushare `daily`/腾讯 三方应一致）

## 七、A 股特色数据（深度档必查）

| 数据 | 看什么 | 陷阱 |
|---|---|---|
| 龙虎榜 | 买卖前五席位、机构专用席位、净买卖额 | 游资对倒、一日游；上榜不等于看好 |
| 游资/大单 | 大单净额与股价方向是否一致、连续 3 日以上才有效 | 单日大单流入可能是对倒 |
| 限售解禁 | 未来 3 个月解禁市值 / 流通市值 | >10% 为显著供给冲击 |
| 股东减持/质押 | 控股股东及一致行动人计划、质押比例 | 高质押（>70%）+ 下跌 = 强平风险 |
| 北向/沪深港通 | 持股变动、连续净买卖 | 数据披露口径与频率变化 |
| 涨跌停/停牌/ST | 是否一字板、是否有风险警示 | 一字板买不进卖不出；ST 涨跌幅 5% |

## 八、前视偏差（复盘/历史日期必查）

- 实时类字段（估值分位、一致预期、解禁股东持股、龙虎榜、滚动新闻）在历史日期上往往只有"当前值"，用于复盘会引入未来信息。
- 历史复盘必须写明"该结论使用了当时可得数据"；无法确认时标"存在前视失真，仅作参考"。
- 财报以公告日/入库时间为准判断"是否已公布"，不用法定截止日推断。
- ST 状态、行业分类按当前值回填历史，同样有污染风险，需注明。

## 九、缺失值与证据门控

- 缺失指标不得当成 0 或"否"：打分时给中性分并标注"数据缺失"，缺失 ≥4 项直接剔除。
- 无证据的规则不投票；全部维度缺失时结论写"数据不足，不做判断"，**不等于看空**。
- 数据源失败与"真实为零"要区分：亏损是真实值，抓取失败是缺失。
- 同一结论至少 2 条 A/B 级证据（见 `single-stock.md` 证据等级）；只有媒体/研报引用（C 级）时降级为"待核实"。

## 十、日线新鲜度门控（拿到 K 线先验日期）

按交易日历（A 股周一至周五，节假日休市；以北京时间计）核验最新一根日线的日期，**先验新鲜度，再算指标**：

| 取数时段 | 日线必须满足 | 不合格处理 |
|---|---|---|
| 盘前 | 最新日期 = 上一已收盘交易日；拒绝当日占位 K 线 | 标 `stale`，不据此给当日入场价 |
| 盘中 | 至少覆盖上一已收盘交易日，且最新日期为实际交易日 | 盘中当日 K 线标"未收盘"，用 `--exclude-last` 剔除后再算收盘口径（见 `technical-levels.md`） |
| 收盘后 | 覆盖当日 | 缺当日则标 `stale`，改用最近完整收盘并写明截止日 |
| 周末/节假日 | 覆盖最近已收盘交易日 | 拒绝把休市日伪日线计入 |

补充硬约束：

- **盘中缓存收盘后作废**：盘中生成的缓存即使含当日部分 K 线，收盘后也不得视为完整日线，必须刷新。
- **逐行交易日校验**：数据行中夹杂周末、节假日、无法解析或超出现今日期的 bar 时整行拒绝，不能只看最后一行日期合法。
- **必须有有效收盘价**：无收盘价的 bar 不参与日期核验与指标计算。
- **全源陈旧时**：取日期最新的有效收盘数据，标 `stale` 与陈旧时长，并按 `decision-discipline.md` 第三节降置信度；**陈旧数据不得冒充新鲜数据，也不得据此给高置信结论**。
- **跨市场/跨时区**：美股、港股按各自交易所交易日判断，不用 A 股日历套用；跨市场联动分析时点明对齐窗口。
- 与 `decision-discipline.md` 的 8 态质量门控联动：日线为 `stale / fetch_failed / partial` 时，核心块降级，置信度不得为"高"。
