# 示例与自测

本目录文件用于演示格式与回归测试，**其中的行情、财务数字仅作示例，不是实时数据，也不构成投资建议**。

| 文件 | 用途 |
|---|---|
| `standard-answer.md` | 合规的标准档回答范例：结论前置三态动作概率 + 结论依据 + 九段式（含真实质疑，无防质疑措辞） |
| `bad-answer.md` | 反例：无免责声明、承诺“必涨”、概率合计 110%、结论未前置、含防质疑措辞、无日期 |
| `sample_market.json` | `market_score.py` 输入样例（震荡档 60 分） |
| `sample_candidates.csv` | `screen_score.py` 输入样例（含亏损、高估值、低流动性、缺失数据） |
| `sample_bars_demo.csv` | `level_calc.py` 输入样例（60 根合成日线，仅演示列格式） |
| `sample_fund_flow.csv` | `fund_flow.py` 输入样例（10 日合成分档净额+收盘价，连续 6 日净流出且与价格共振 → 派发倾向 B 级） |
| `sample_report_data.json` | `render_report.py` 输入样例（HTML 研报数据契约，含 `action_probs`/`bars`/`levels`/`scenarios`/`trade`/`fund_flow`/`fund_summary`/`scores` 五类图数据，合成演示数据） |
| `sample-report.html` | 由 `sample_report_data.json` 渲染出的 HTML 可视化研报样例（图主导、文字极简，五类内联 SVG 分析图） |

## 一键自测

在技能根目录执行：

```bash
python3 scripts/selftest.py
```

预期：`selftest: 64/64 passed`。它依次验证：

1. `answer_lint.py` 对 `standard-answer.md` 无 critical；
2. `answer_lint.py` 对 `bad-answer.md` 报出 critical（免责声明、时点、概率合计、违规词、结论前置）与防质疑措辞 warning；
3. `answer_lint.py` 对英文回答（免责声明替换宿主名）与"竖线+句号"混排的三情景无 critical，对英文概率合计≠100% 报 critical；
4. `market_score.py` 对 `sample_market.json` 得 60 分、震荡、不否决；防守参数触发否决；缺数据否决；`--strict` 否决时退出码 2；
5. `screen_score.py` 对 `sample_candidates.csv` 正常输出排名并剔除不合格项；
6. `level_calc.py` 对 `sample_bars_demo.csv` 输出均线、支撑阻力、ATR 与赔率；`--exclude-last` 记录被剔除的 K 线并使窗口前移；`--entry` 缺 `--stop/--target` 时报错而非静默忽略；
7. `fund_flow.py` 对 `sample_fund_flow.csv` 给出"派发倾向 B 级"、连续 6 日与价格共振；`--min-streak 7` 时降为"信号不足"；`--unit wan` 与 `yi` 结果一致；东财 JSON 与 `--intraday` 正常解析；
8. `answer_lint.py` 对"主力在出货/大资金已经建仓"这类事实断言、盘前即时买卖动作、数据降级仍标高置信、命中率无样本量分别报 `fund_assertion` / `phase_guard` / `quality_guard` / `posterior_sample` warning（含否定语境豁免）；
9. `render_report.py` + `charts.py` 渲染样例 JSON 生成含免责声明与五类内联 SVG 分析图（动作概率与量化依据、K 线+价位带、三情景概率+赔率尺、主力资金净额、六维评分条）的 HTML，拒绝概率合计≠100%、篡改免责声明、盘中未标"未收盘"、缺必填字段，并校验 A 股跌绿配色。

## 手工运行

```bash
# 1) 回复守门
python3 scripts/answer_lint.py --file examples/standard-answer.md
python3 scripts/answer_lint.py --file examples/bad-answer.md

# 2) 大盘闸门
python3 scripts/market_score.py --json-file examples/sample_market.json
python3 scripts/market_score.py --sh-close 3300 --sh-ma20 3450 --sh-ma60 3500 \
    --hs300-close 3600 --hs300-ma20 3750 --hs300-ma60 3800 \
    --amount 8000 --limit-up 25 --limit-down 30 --style selloff

# 3) 选股打分
python3 scripts/screen_score.py --csv examples/sample_candidates.csv \
    --min-amount 1 --max-pe 80 --min-roe 0 --no-loss --top 10

# 4) 关键价位
python3 scripts/level_calc.py --csv examples/sample_bars_demo.csv \
    --entry 12.00 --stop 11.70 --target 12.80

# 5) 资金分档与主力倾向
python3 scripts/fund_flow.py --csv examples/sample_fund_flow.csv
python3 scripts/fund_flow.py --csv examples/sample_fund_flow.csv --min-streak 7

# 6) HTML 可视化研报（默认输出形态）
python3 scripts/render_report.py --data examples/sample_report_data.json --out report.html
```

## 反例触发的 lint 项

| 反例中的写法 | lint 检查项 | 级别 |
|---|---|---|
| 无免责声明 | `disclaimer` | critical |
| “现在 12.7 元”无日期 | `time_stamp` | critical |
| “必涨” | `forbidden_word` | critical |
| 50% + 30% + 30% = 110% | `scenario_prob` | critical |
| 结论未前置三态概率 | `conclusion_first` | critical |
| 动作概率合计≠100% / 防质疑措辞 | `action_prob_sum` / `defensive_phrase` | critical / warning |
| 无已持有/空仓分支、无止损、无来源、无具体量化依据 | `branches` / `stop_loss` / `source_refs` / `concrete_basis` | warning |
