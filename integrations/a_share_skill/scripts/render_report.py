#!/usr/bin/env python3
"""Render a chart-driven A-share HTML report from a JSON data file.

Stdlib only (Python >= 3.8). Generates 4 inline SVG analysis charts via charts.py:
K-line + price bands, scenario probabilities + odds, main capital flow, six-dimension
scores. Enforces discipline checks: fixed disclaimer, scenario probability sum = 100%,
data timestamp, source refs, intraday unclosed mark, A-share red-up/green-down, no
unreplaced placeholders.

Usage:
  python3 render_report.py --data report_data.json --out report.html
  python3 render_report.py --data report_data.json --out report.html --json
"""
import argparse
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import charts  # noqa: E402

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_TEMPLATE = os.path.join(BASE, "templates", "stock-report.html")

DISCLAIMER_CN = (
    "免责声明：以上内容基于公开数据和量化分析，仅供参考，不构成投资建议。"
    "市场有风险，投资需谨慎。任何投资决策应结合个人风险承受能力、资金状况和投资目标独立判断，"
    "必要时咨询持牌专业机构。过往表现不预示未来收益。"
)

REQUIRED = [
    "stock_name", "stock_code", "price", "change_pct", "as_of",
    "phase_label", "market_score", "market_verdict", "headline", "action",
    "action_probs", "scenarios", "branches", "sources",
]
ESCAPE = lambda v: html.escape(str(v if v is not None else ""), quote=True)


def validate(data):
    """Return a list of critical error strings."""
    errs = []
    missing = [k for k in REQUIRED if k not in data or data[k] in (None, "", [], {})]
    if missing:
        errs.append("missing required fields: " + ", ".join(missing))
    for key in ("price", "change_pct", "market_score"):
        if key in data and not isinstance(data[key], (int, float)):
            errs.append("%s must be a number" % key)
    if "disclaimer" in data and DISCLAIMER_CN.replace(" ", "") not in str(data["disclaimer"]).replace(" ", ""):
        errs.append("disclaimer must be the fixed Chinese template verbatim (do not override)")
    scenarios = data.get("scenarios") or []
    probs = []
    for s in scenarios:
        p = s.get("prob")
        if not isinstance(p, (int, float)):
            errs.append("scenario prob must be numeric: %s" % s.get("name"))
        else:
            probs.append(float(p))
    if len(probs) < 2:
        errs.append("need at least 2 scenarios")
    elif abs(sum(probs) - 100.0) > 2:
        errs.append("scenario probabilities sum to %g, expected 100" % sum(probs))
    as_of = str(data.get("as_of", ""))
    if "盘中" in as_of and "未收盘" not in (
        as_of + str(data.get("data_limits", "")) + str(data.get("phase_immediate", ""))
    ):
        errs.append("intraday as_of must mark '未收盘'")
    if not data.get("sources"):
        errs.append("sources list is empty")
    ap = data.get("action_probs") or {}
    if not isinstance(ap, dict):
        errs.append("action_probs must be an object")
    else:
        vals = []
        for k in ("buy", "hold", "sell"):
            v = ap.get(k)
            if not isinstance(v, (int, float)):
                errs.append("action_probs.%s must be numeric" % k)
            else:
                vals.append(float(v))
        if len(vals) == 3 and abs(sum(vals) - 100.0) > 0.01:
            errs.append("action_probs sum to %g, expected 100" % sum(vals))
        if ap.get("veto") and float(ap.get("buy", 0) or 0) > 0:
            errs.append("market veto requires action_probs.buy = 0")
    return errs


def _price_class(change_pct):
    return "up" if change_pct > 0 else ("down" if change_pct < 0 else "neutral")


def _change_text(change_pct):
    sign = "+" if change_pct > 0 else ""
    arrow = "▲" if change_pct > 0 else ("▼" if change_pct < 0 else "—")
    return "%s%.2f%% %s" % (sign, change_pct, arrow)


def _branch_html(b):
    if isinstance(b, str):
        return "<p>%s</p>" % ESCAPE(b)
    b = b or {}
    parts = []
    for label, key in (("动作", "action"), ("止损", "stop"), ("失效条件", "invalidation"), ("触发条件", "trigger")):
        if b.get(key):
            parts.append("<p><strong>%s：</strong>%s</p>" % (label, ESCAPE(b[key])))
    return "".join(parts) or "<p class=\"muted\">未给出</p>"


def _auto_captions(data):
    """Generate one-line captions strictly from supplied fields (no fabricated numbers)."""
    caps = data.get("captions") or {}
    # candle
    if caps.get("candle"):
        c_candle = caps["candle"]
    elif data.get("key_levels"):
        c_candle = "关键价位：" + str(data["key_levels"]) + "。"
    else:
        c_candle = "红涨绿跌，虚线为压力/支撑带，实线为现价。"
    # scenarios
    if caps.get("scenarios"):
        c_scen = caps["scenarios"]
    else:
        parts = ["%s %.0f%%" % (s.get("name", ""), float(s.get("prob", 0) or 0)) for s in data.get("scenarios", [])]
        c_scen = " ｜ ".join(parts) + "（三情景权重合计 100%）。"
    # fund flow
    if caps.get("fund"):
        c_fund = caps["fund"]
    else:
        fs = data.get("fund_summary") or {}
        if fs:
            c_fund = " · ".join(str(fs[k]) for k in ("streak", "tendency", "evidence", "cumulative") if fs.get(k)) + "（富途分档口径）。"
        else:
            c_fund = "红进绿出，按单笔金额分档统计。"
    # scores
    if caps.get("scores"):
        c_scores = caps["scores"]
    else:
        sc = data.get("scores") or []
        if sc:
            try:
                ranked = sorted(sc, key=lambda x: float(x.get("score", 0)), reverse=True)
                c_scores = "最强：%s（%.1f）｜最弱：%s（%.1f）。" % (
                    ranked[0].get("name", ""), float(ranked[0].get("score", 0)),
                    ranked[-1].get("name", ""), float(ranked[-1].get("score", 0)))
            except (TypeError, ValueError):
                c_scores = "六维主观评分（0–10）。"
        else:
            c_scores = "六维主观评分（0–10）。"
    return {"candle": c_candle, "scenarios": c_scen, "fund": c_fund, "scores": c_scores}


def _extra_figures(data):
    """Optional value-added figures: price ladder + intraday timeline + minute capital flow."""
    figs = []
    sig = data.get("intraday_signal") or {}
    levels = data.get("levels") or []
    trade = data.get("trade") or {}
    if levels or trade.get("stop") or trade.get("target"):
        figs.append('<figure>\n  <h2>关键价位地图</h2>\n  %s\n  <figcaption>%s</figcaption>\n</figure>'
                    % (charts.chart_price_ladder(levels, data.get("price"), trade),
                       ESCAPE("按价格从高到低排列，标注距现价百分比与形成依据；红为压力/目标，绿为支撑/止损。")))
    tl = data.get("intraday_timeline") or []
    if tl:
        figs.append('<figure>\n  <h2>分时走势与盘中异动标注</h2>\n  %s\n  <figcaption>%s</figcaption>\n</figure>'
                    % (charts.chart_intraday_timeline(tl, sig, data.get("prev_close")),
                       ESCAPE(_intraday_caption(data, sig))))
    fl = data.get("intraday_flow") or []
    if fl:
        figs.append('<figure>\n  <h2>分钟主力资金净额</h2>\n  %s\n  <figcaption>%s</figcaption>\n</figure>'
                    % (charts.chart_intraday_flow(fl, sig),
                       ESCAPE("蓝线为分钟累计主力净额（亿元），浅色柱为分钟净增量；自研近似信号时点以虚线标出，证据等级 C，不改动作概率。")))
    return "\n\n".join(figs)


def _intraday_caption(data, sig):
    parts = []
    for key, lab in (("ji_like", "类积"), ("tu_like", "类突")):
        s = sig.get(key) or {}
        if s.get("triggered"):
            parts.append("%s %s" % (lab, s.get("latest", {}).get("time", "")))
    tail = "；".join(parts) if parts else "未触发类积/类突"
    prefix = "收盘：" if not sig.get("intraday", True) else "盘中未收盘："
    return "%s%s。均为自研近似口径，非同花顺原生信号，证据等级 C，不计入动作概率赋权。" % (prefix, tail)


def build_context(data):
    pd = data.get("phase_decision") or {}
    branches = data.get("branches") or {}
    caps = _auto_captions(data)
    ap_data = data.get("action_probs") or {}
    probs_text = "持有 %s%% ｜ 买入 %s%% ｜ 卖出 %s%%" % (
        ap_data.get("hold", "-"), ap_data.get("buy", "-"), ap_data.get("sell", "-"))
    basis_text = data.get("conclusion_basis") or data.get("guardrail_reason") or ap_data.get("basis", "")
    basis_block = ('<p class="basis"><strong>结论依据：</strong>%s</p>' % ESCAPE(basis_text)) if basis_text else ""
    doubts = data.get("real_doubts") or data.get("reverse_voice") or ""
    doubts_html = ('<div class="doubts"><strong>真实质疑：</strong>%s</div>' % ESCAPE(doubts)) if str(doubts).strip() else ""
    sources = []
    for s in data.get("sources", []):
        sources.append("<li>%s</li>" % ESCAPE(s if isinstance(s, str) else
                                              "%s %s" % (s.get("ref", ""), s.get("detail", ""))))
    watch = data.get("watchlist") or []
    if watch:
        basis_block += '<p class="small muted" style="margin-top:6px">盯盘：%s</p>' % ESCAPE("；".join(str(x) for x in watch))
    return {
        "STOCK_NAME": ESCAPE(data["stock_name"]),
        "STOCK_CODE": ESCAPE(data["stock_code"]),
        "PRICE": "%.2f" % float(data["price"]),
        "PRICE_CLASS": _price_class(float(data["change_pct"])),
        "CHANGE_TEXT": _change_text(float(data["change_pct"])),
        "AS_OF": ESCAPE(data["as_of"]),
        "PHASE_LABEL": ESCAPE(data["phase_label"]),
        "MARKET_SCORE": ESCAPE(data["market_score"]),
        "MARKET_VERDICT": ESCAPE(data["market_verdict"]),
        "ACTION": ESCAPE(data["action"]),
        "ACTION_PROBS": ESCAPE(probs_text),
        "CAP_ACTION": ESCAPE("因子加权得分：" + str(ap_data.get("basis", ""))),
        "HEADLINE": ESCAPE(data["headline"]),
        "CONCLUSION_BASIS": basis_block,
        "CHART_ACTION": charts.chart_action_probs(ap_data),
        "CHART_CANDLE": charts.chart_candlestick(data.get("bars") or [], data.get("levels") or [], data.get("price")),
        "EXTRA_FIGURES": _extra_figures(data),
        "CHART_SCENARIOS": charts.chart_scenarios(data.get("scenarios") or [], data.get("price"), data.get("trade") or {}),
        "CHART_FUND": charts.chart_fund_flow(data.get("fund_flow") or [], data.get("fund_summary") or {}),
        "CHART_SCORES": charts.chart_scores(data.get("scores") or []),
        "CAP_CANDLE": ESCAPE(caps["candle"]),
        "CAP_SCENARIOS": ESCAPE(caps["scenarios"]),
        "CAP_FUND": ESCAPE(caps["fund"]),
        "CAP_SCORES": ESCAPE(caps["scores"]),
        "BRANCH_HOLDING": _branch_html(branches.get("holding")),
        "BRANCH_FLAT": _branch_html(branches.get("flat")),
        "REAL_DOUBTS": doubts_html,
        "SOURCE_ITEMS": "".join(sources),
        "DISCLAIMER": ESCAPE(DISCLAIMER_CN),
    }


def render(data, template_path=DEFAULT_TEMPLATE):
    with open(template_path, "r", encoding="utf-8") as f:
        tpl = f.read()
    for k, v in build_context(data).items():
        tpl = tpl.replace("{{%s}}" % k, v)
    left = re.findall(r"\{\{[A-Z_]+\}\}", tpl)
    if left:
        raise ValueError("unreplaced placeholders: " + ", ".join(sorted(set(left))))
    return tpl


def main():
    ap = argparse.ArgumentParser(description="Render chart-driven A-share analysis report")
    ap.add_argument("--data", required=True, help="path to report data JSON")
    ap.add_argument("--out", required=True, help="path to output HTML")
    ap.add_argument("--template", default=DEFAULT_TEMPLATE)
    ap.add_argument("--json", action="store_true", help="print validation summary as JSON")
    args = ap.parse_args()

    with open(args.data, "r", encoding="utf-8") as f:
        data = json.load(f)
    errs = validate(data)
    if errs:
        if args.json:
            json.dump({"pass": False, "errors": errs}, sys.stdout, ensure_ascii=False, indent=2)
            print()
        else:
            print("render_report: FAIL\n" + "\n".join("  - " + e for e in errs), file=sys.stderr)
        sys.exit(1)

    out = render(data, args.template)
    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(out)
    summary = {"pass": True, "out": os.path.abspath(args.out),
               "bytes": len(out.encode("utf-8")), "charts": out.count('<svg class="chart"'),
               "scenarios": len(data["scenarios"]), "sources": len(data["sources"]),
               "action_probs": {k: (data.get("action_probs") or {}).get(k) for k in ("buy", "hold", "sell")}}
    if args.json:
        json.dump(summary, sys.stdout, ensure_ascii=False, indent=2)
        print()
    else:
        print("render_report: PASS -> %s (%d bytes, %d charts)" % (
            summary["out"], summary["bytes"], summary["charts"]))


if __name__ == "__main__":
    main()
