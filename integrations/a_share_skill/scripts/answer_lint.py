#!/usr/bin/env python3
"""Answer lint: mechanical pre-delivery checks for A-share analysis replies.

Usage:
  python3 answer_lint.py --file answer.md
  python3 answer_lint.py --text "回复内容"
  python3 answer_lint.py --file answer.md --json

Exit code: 0 = no critical issue, 1 = at least one critical issue.
"""
import argparse
import json
import re
import sys

DISCLAIMER_CN = (
    "免责声明：以上内容基于公开数据和量化分析，仅供参考，不构成投资建议。"
    "市场有风险，投资需谨慎。任何投资决策应结合个人风险承受能力、资金状况和投资目标独立判断，"
    "必要时咨询持牌专业机构。过往表现不预示未来收益。"
)
# English template: accept any host/agent name in place of "WorkBuddy AI", but require the core clauses.
DISCLAIMER_EN_CORE = "is not a registered investment adviser or broker-dealer"
DISCLAIMER_EN_TAIL = "past performance does not guarantee future results"

FORBIDDEN = [
    "必涨", "稳赚", "稳赢", "保本保收益", "保证收益", "保证盈利", "躺赢",
    "必然上涨", "肯定涨", "一定涨", "无风险套利", "包赚",
    "guaranteed return", "guaranteed profit", "risk-free arbitrage", "sure win",
]
PROMISE_RE = re.compile(
    r"(将|会|要|必|即将|肯定|一定|有望)翻倍|翻倍在即|至少翻倍"
    r"|\b(will|going to|sure to|must|bound to)\s+double\b", re.I)
# Concrete phrasing replaces vague hedges; defensive self-justify phrases are banned.
DEFENSIVE_CN = [
    "非卖出指令", "评估建议", "不得断言", "不可断言", "不能断言", "不得据此", "不能据此",
    "不排除拆单", "不排除对倒", "信号不足", "证据等级 insufficient", "非事实",
    "不作判断", "仅作观察", "大概率", "倾向于", "不排除", "择机", "视情况",
    "适当关注", "可考虑", "评估后", "观望为主", "仅供参考", "防范质疑",
]
DEFENSIVE_EN = [
    "not a sell instruction", "assessment only", "cannot assert", "must not assert",
    "signal insufficient", "not ruled out", "likely", "lean toward", "may consider",
]
SPOOF_RE = re.compile(r"(同花顺|THS|10jqka)[^。！？\n]{0,8}?(积|突)(信号|字|提示)?", re.I)
SPOOF_NEG = ("非同花顺", "不是同花顺", "不等同于同花顺", "不能写成同花顺", "禁止写同花顺",
             "不得写同花顺", "勿写同花顺", "不写同花顺", "非原生", "自研近似口径")
ACTION_PROB_RE = re.compile(r"(买入|持有|卖出|观望|加仓|减仓|buy|hold|sell)\s*[:：]?\s*(\d{1,3})\s*%", re.I)
CONCRETE_RE = re.compile(r"(\d+(?:\.\d+)?%|\bMA\d+\b|\d+\.\d+\s*元|[≥≤><]\s*\d|止损|收盘价|量比)")
REVERSE_WORDS = ["真实质疑", "质疑与反证", "反证数据"]
REVERSE_EN = ["specific doubt", "counter-evidence"]
BASIS_WORDS = ["均线", "MA", "回撤", "前高", "前低", "低点", "高点", "缺口", "密集", "整数", "收盘", "颈线", "布林", "ATR", "平台", "箱体"]
BASIS_EN = ["moving average", "ma5", "ma10", "ma20", "ma60", "retrace", "prior high", "prior low",
            "gap", "cluster", "atr", "close", "swing high", "swing low", "fibonacci"]
PROB_RE = re.compile(
    r"(基准|乐观|中性|悲观|震荡|冲高|回落|转强|转弱|突破|破位|上行|下行|反弹"
    r"|Base|Bull|Bear|Upside|Downside|Neutral|Range|Breakout|Pullback)"
    r"[^\n%]{0,8}?[（(]?\s*(\d{1,3})(?:\s*[–\-~至到]\s*(\d{1,3}))?\s*%\s*([｜|：:，,；;）)／/]?)", re.I)
QUICK_SKIP = {"scenario_prob", "subjective_prob", "branches", "source_refs", "too_short",
              "fund_assertion", "phase_guard", "quality_guard", "posterior_sample"}
DATE_RE = re.compile(r"(20\d{2}[-/年]\d{1,2}[-/月]\d{1,2}|\b\d{1,2}/\d{1,2}\b|\b\d{1,2}月\d{1,2}日)")
REF_RE = re.compile(r"\[\d{1,2}\]")
FUND_CLAIM_RE = re.compile(r"(主力|大资金|机构资金|游资|超大单)[^。！？\n]{0,10}?(在出货|出货|建仓|吸筹|拉升|出逃|进场|洗盘|控盘)")
FUND_SOFT = ("倾向", "特征", "疑似", "可能", "不排除", "呈现", "估算", "口径", "并非",
             "不能断言", "不等于", "无法确认", "非事实", "迹象", "信号", "不代表",
             "不写成", "不得写", "不能写", "不要写", "不写", "禁止", "避免", "反例", "示例")
IMMEDIATE_ACTION_RE = re.compile(
    r"(立即|马上|即刻|立刻)(买入|加仓|卖出|减仓|清仓)"
    r"|\b(buy|sell|add|reduce)\s+now\b|\bimmediate\s+(buy|sell|add|reduce)\b", re.I)
PHASE_CONTEXT_WORDS = ("盘前", "未开盘", "非交易日", "休市", "premarket", "non-trading", "non trading")
NEGATION_PREFIXES = ("暂不", "不建议", "禁止", "不要", "无需", "避免", "不能", "不可", "不宜", "勿",
                     "不得", "不写", "do not", "don't", "not ", "no ", "avoid", "without")
HIGH_CONF_WORDS = ("高置信", "置信度高", "高度确定", "高把握", "high confidence", "highly confident")
QUALITY_DEGRADE_WORDS = ("数据缺失", "数据不足", "抓取失败", "降级", "估算", "未收盘", "盘中", "陈旧",
                         "stale", "fallback", "fetch_failed", "missing", "partial", "unclosed")
POSTERIOR_RE = re.compile(r"(命中率|正确率|历史胜率|hit rate|historical accuracy)", re.I)


def check(text):
    issues = []

    def add(level, code, msg, hint=""):
        issues.append({"level": level, "code": code, "message": msg, "hint": hint})

    t = text or ""
    tl = t.lower()
    compact = re.sub(r"[\s*_`>#]", "", t)

    # Strip the mandatory disclaimer before scanning for defensive filler words.
    body = re.sub(r">?\s*\*{0,2}免责声明\*{0,2}[:：].*$", "", t, flags=re.M)
    body = body.replace(DISCLAIMER_CN, "")
    has_cn = DISCLAIMER_CN.replace(" ", "") in compact
    has_en = DISCLAIMER_EN_CORE in tl and DISCLAIMER_EN_TAIL in tl
    if not (has_cn or has_en):
        add("critical", "disclaimer", "缺少固定免责声明原文", "在末尾原样附 output-templates.md 的中文/英文模板")

    # Conclusion-first + quantified buy/hold/sell probabilities.
    head = body[:420]
    head_m = ACTION_PROB_RE.findall(head)
    if len(head_m) < 3:
        add("critical", "conclusion_first", "结论未前置或未给出持有/买入/卖出概率数据",
            "首段直接写：持有 X%｜买入 Y%｜卖出 Z%，再写价位与条件")
    ap_m = ACTION_PROB_RE.findall(body)
    if len(ap_m) >= 3:
        d = {}
        for k, v in ap_m:
            key = {"buy": "买入", "hold": "持有", "sell": "卖出"}.get(k.lower(), k)
            d[key] = int(v)
        if len(d) >= 3 and sum(d.values()) != 100:
            add("critical", "action_prob_sum", "持有/买入/卖出概率合计 %d%%，不等于 100%%" % sum(d.values()),
                "调整三态概率使合计 100%")
    else:
        add("warning", "action_prob_sum", "未同时给出买入/持有/卖出三类概率", "写 持有 X%｜买入 Y%｜卖出 Z%")

    for w in DEFENSIVE_CN:
        if w in body:
            add("warning", "defensive_phrase", "出现防质疑/模糊措辞：%s" % w, "换成具体数字、价位与触发条件")
            break
    if "\u4e00" not in t:
        for w in DEFENSIVE_EN:
            if w in body.lower():
                add("warning", "defensive_phrase", "出现防质疑/模糊措辞：%s" % w, "replace with explicit numbers and triggers")
                break

    for line in body.splitlines():
        if SPOOF_RE.search(line) and not any(neg in line for neg in SPOOF_NEG):
            add("critical", "signal_spoof", "把自研盘中异动信号冒充同花顺原生积/突",
                "写「自研类积/类突近似信号，非同花顺原生信号」")
            break

    if not DATE_RE.search(t):
        add("critical", "time_stamp", "未找到任何数据日期", "标注数据时点，如 2026-12-23 收盘/盘中")

    if "盘中" in t or "intraday" in tl:
        if not (re.search(r"未收盘|截至|以收盘价为准|\d{1,2}:\d{2}", t)
                or "not closed" in tl or "as of" in tl or "before the close" in tl or "unclosed" in tl):
            add("warning", "intraday_mark", "出现'盘中'但未标明未收盘/截至时间", "写'盘中未收盘，以收盘价为准'")

    matches = [m for m in PROB_RE.finditer(t) if 0 < int(m.group(2)) <= 100]
    strong = [m for m in matches if m.group(4) in ("｜", "|")]

    def _dedupe(ms):
        seen, out = set(), []
        for m in ms:
            key = (m.group(1).lower(), m.group(2))
            if key not in seen:
                seen.add(key)
                out.append(m)
        return out

    all_uniq, strong_uniq = _dedupe(matches), _dedupe(strong)
    # Prefer the pipe-delimited set, but fall back to all matches when the pipe set is
    # incomplete (e.g. "基准 45% | 冲高 30% | 回落 25%。" where the last item ends with a period).
    if len(strong_uniq) >= 2 and abs(sum(int(m.group(2)) for m in strong_uniq) - 100) <= 2:
        chosen = strong_uniq
    elif len(all_uniq) >= 2 and abs(sum(int(m.group(2)) for m in all_uniq) - 100) <= 2:
        chosen = all_uniq
    elif len(all_uniq) >= 2:
        chosen = all_uniq
    else:
        chosen = strong_uniq or all_uniq
    has_range = any(m.group(3) for m in chosen)
    probs = [int(m.group(2)) for m in chosen]
    if len(chosen) < 2:
        add("warning", "scenario_prob", "未识别到三种情景的概率（如 基准 50%｜冲高 25%｜回落 25%）", "补三情景概率且合计 100%")
    elif has_range:
        add("warning", "scenario_prob", "情景概率使用了区间（如 25–30%），无法校验合计", "改为点估计（基准/冲高/回落各一个数），合计 100%")
    elif len(probs) <= 5 and abs(sum(probs) - 100) > 2:
        add("critical", "scenario_prob", "情景概率合计为 %d%%，不等于 100%%（识别到 %s）" % (sum(probs), probs), "调整概率使合计 100%")
    elif len(probs) > 5:
        add("warning", "scenario_prob", "识别到多个概率值 %s，请人工确认情景合计 100%%" % probs, "明确列出三情景概率")

    if ("概率" in t or "probability" in tl) and not CONCRETE_RE.search(body):
        add("warning", "subjective_prob", "给出概率但未附量化依据", "在概率旁注明大盘分、均线数、量比或赔率")

    if "反向声音" in t:
        add("warning", "defensive_phrase", "仍使用'反向声音'模板段", "仅列有数据支撑的真实质疑，没有则省略该段")

    has_branches_cn = "已持有" in t and "空仓" in t
    has_branches_en = bool(re.search(r"\b(holding|held|existing position|currently own)\b", tl)
                           and re.search(r"\b(flat|no position|not holding|in cash|empty-handed)\b", tl))
    if not (has_branches_cn or has_branches_en):
        add("warning", "branches", "操作建议未同时给出'已持有'与'空仓'两种分支", "按两套状态分别给条件化方案")

    if not ("止损" in t or re.search(r"stop[ -]?loss|hard stop|stop at|\bstop\b", tl)):
        add("warning", "stop_loss", "未出现止损位", "给出止损位或失效条件")

    for w in FORBIDDEN:
        if w in t or w in tl:
            add("critical", "forbidden_word", "出现违规承诺词：%s" % w, "改为具体数字、价位与三态概率")
            break
    m = PROMISE_RE.search(t)
    if m:
        add("critical", "forbidden_word", "出现收益承诺措辞：%s" % m.group(0), "用具体数字与条件化概率表述，不承诺收益")

    t_win = re.sub(r"(非|不是|并非|而非|不称|不叫|不算|不得称为|不能称为|不等于)胜率", "", t)
    if ("胜率" in t_win or re.search(r"\bwin[ -]?rate\b", tl)) and "样本" not in t and "sample" not in tl:
        add("warning", "win_rate", "提到'胜率'但未附样本量与区间", "改为三情景权重与动作概率，或附样本量")

    refs = len(REF_RE.findall(t))
    if refs < 2 and "来源" not in t and "source" not in tl:
        add("warning", "source_refs", "缺少来源编号/来源清单", "关键数字加 [1][2] 编号，文末列来源")

    if ("支撑" in t or "压力" in t) and not (any(w in t for w in BASIS_WORDS) or any(w in tl for w in BASIS_EN)):
        add("warning", "level_basis", "写了支撑/压力但未见计算依据", "注明均线/前高低/回撤位/缺口/密集区等依据")

    if not CONCRETE_RE.search(body):
        add("warning", "concrete_basis", "缺少具体量化依据（价位/百分比/均线/量比）", "用具体数字替代模糊描述")

    if len(t.strip()) < 120:
        add("warning", "too_short", "回复过短，可能缺少情景或操作分支", "确认是否符合所选深度档位")

    for seg in re.split(r"[。！？\n]", t):
        if FUND_CLAIM_RE.search(seg) and not any(s in seg for s in FUND_SOFT):
            add("warning", "fund_assertion", "资金流被写成事实断言（如'主力在出货/建仓'）",
                "改为'呈现吸筹/派发倾向（B/C级证据）'并标平台口径与连续天数")
            break

    if any(w in t or w in tl for w in PHASE_CONTEXT_WORDS):
        for seg in re.split(r"[。！？\n]", t):
            if IMMEDIATE_ACTION_RE.search(seg) and not any(p in seg for p in NEGATION_PREFIXES):
                add("warning", "phase_guard", "盘前/非交易时段出现即时买卖动作",
                    "改为'盘前计划 + 触发条件'，禁写'立即买入/卖出'")
                break

    if any(w in t or w in tl for w in HIGH_CONF_WORDS):
        if any(w in t or w in tl for w in QUALITY_DEGRADE_WORDS):
            add("warning", "quality_guard", "核心数据降级/缺失时不得标为高置信",
                "降为中等/偏低，并在'数据限制'列出降级块（如 行情: stale）")

    if POSTERIOR_RE.search(t) and not re.search(r"(样本|sample|\bn\s*=|条)", t):
        add("warning", "posterior_sample", "引用历史命中率但未附样本量",
            "附样本量与复盘周期；样本<20标噪音，<30不解读命中率，仅作观察")

    return issues


def main():
    ap = argparse.ArgumentParser(description="A-share answer linter")
    ap.add_argument("--file", default=None)
    ap.add_argument("--text", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--depth", choices=["quick", "standard", "deep"], default="standard",
                    help="quick relaxes scenario/branch/source warnings")
    args = ap.parse_args()

    if args.file:
        with open(args.file, "r", encoding="utf-8") as f:
            text = f.read()
    elif args.text is not None:
        text = args.text
    else:
        text = sys.stdin.read()

    issues = check(text)
    if args.depth == "quick":
        issues = [i for i in issues if not (i["level"] == "warning" and i["code"] in QUICK_SKIP)]
    crit = [i for i in issues if i["level"] == "critical"]
    warn = [i for i in issues if i["level"] == "warning"]

    if args.json:
        json.dump({"pass": not crit, "critical": len(crit), "warning": len(warn), "issues": issues},
                  sys.stdout, ensure_ascii=False, indent=2)
        print()
    else:
        print("answer_lint: %d critical, %d warning -> %s" % (len(crit), len(warn), "PASS" if not crit else "FAIL"))
        for i in issues:
            print("[%s] %s: %s%s" % (i["level"].upper(), i["code"], i["message"],
                                     (" | hint: " + i["hint"]) if i["hint"] else ""))
    sys.exit(0 if not crit else 1)


if __name__ == "__main__":
    main()
