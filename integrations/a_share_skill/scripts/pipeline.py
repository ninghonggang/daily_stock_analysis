#!/usr/bin/env python3
"""One-click pipeline: raw data -> levels -> fund-flow -> report_data.json.

The pipeline itself does NOT fetch from the internet; it reads already-obtained
raw JSON files and drives the standard scripts.  The caller is responsible for
acquiring raw data using the source priority documented in data-sourcing.md:

  1. Futu MCP  (quote + kline + capital + valuation + finance)
  2. Tencent/Eastmoney public APIs
  3. Tushare   (daily + daily_basic)

Example:
  python3 pipeline.py futu --code SH.601857 --quote quote.json --kline kline.json \
        --capital capital.json --valuation valuation.json --finance finance.json \
        --market market.json --out-dir ./out

  python3 pipeline.py tencent --code 601857 --snap snap.txt --day day.json \
        --fflow fflow.json --market market.json --out-dir ./out
"""
import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import action_prob  # noqa: E402
import subprocess
import sys
from datetime import datetime

SKILL_DIR = os.path.dirname(os.path.abspath(__file__))


def run_py(script, *args):
    cmd = ["python3", os.path.join(SKILL_DIR, script)] + list(args)
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0:
        sys.stderr.write(out.stderr)
        raise RuntimeError("%s failed: %s" % (script, out.stderr[:200]))
    return out.stdout


def load_json(path):
    with open(path, encoding="utf-8") as fp:
        return json.load(fp)


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as fp:
        json.dump(obj, fp, ensure_ascii=False, indent=2)


def normalize_code(code):
    """Strip exchange prefix for display."""
    if code.startswith(("SH.", "SZ.", "SH", "SZ")):
        return code.replace(".", "")[-6:]
    return code


def build_report_data(raw_dir, code, market_score, market_verdict, phase_label, as_of, headline, action, confidence, levels_res, levels_sup, lv_meta=None):
    snap = load_json(os.path.join(raw_dir, "snapshot.json"))
    lv_meta = lv_meta or {}
    bars = []
    with open(os.path.join(raw_dir, "bars.csv"), newline="", encoding="utf-8") as fp:
        for r in csv.DictReader(fp):
            bars.append({
                "date": r["date"], "open": float(r["open"]), "high": float(r["high"]),
                "low": float(r["low"]), "close": float(r["close"]),
                "volume": float(r["volume"]) if r["volume"] else 0,
            })
    # last 40 bars for charting
    chart_bars = bars[-40:]

    levels_out = []
    for side, arr in (("resistance", levels_res), ("support", levels_sup)):
        for lv in arr[:3]:
            srcs = lv.get("sources") or []
            levels_out.append({
                "type": "压力" if side == "resistance" else "支撑",
                "price": str(lv["price"]),
                "basis": ",".join(srcs[:2]),
                "side": "up" if side == "resistance" else "down",
            })
    levels_out.sort(key=lambda x: float(x["price"]))

    price = snap.get("last_price") or bars[-1]["close"]
    prev = snap.get("prev_close") or bars[-2]["close"]
    chg = snap.get("change_pct") or round((price / prev - 1) * 100, 2) if prev else None

    # ---- intraday / volume guard ----
    intraday = ("盘中" in str(as_of)) or ("盘中" in str(phase_label))
    vol = lv_meta.get("volume") or {}
    notes = list(lv_meta.get("notes") or [])
    notes_zh = []
    for n in notes:
        s = str(n)
        if s.startswith("price above MA20"):
            notes_zh.append("价格站上 MA20")
        elif s.startswith("price below MA20"):
            notes_zh.append("价格位于 MA20 下方")
        elif "bearish alignment" in s:
            notes_zh.append("MA5<MA10<MA20 空头排列")
        elif "bullish alignment" in s:
            notes_zh.append("MA5>MA10>MA20 多头排列")
        elif s.startswith("high volatility"):
            notes_zh.append("波动偏高（ATR14≥4%）")
        elif s.startswith("volume contraction"):
            notes_zh.append("成交量较 20 日均量萎缩至 0.7 倍以下")
        elif s.startswith("volume expansion"):
            notes_zh.append("成交量较 20 日均量放大")
    data_limits = "无（核心块均可用）"
    if intraday:
        vr = vol.get("last_vol_ratio_20")
        # drop volume-based notes which are misleading on a partial session
        notes_zh = [x for x in notes_zh if "成交量" not in x]
        if vr is not None:
            data_limits = ("盘中快照：当日成交量为上一交易日的 %.0f%%（量比 %.2f，非全天量），量能结论须待收盘确认。" % (vr * 100, vr))
    if notes_zh:
        data_limits = data_limits + " ｜ " + "；".join(notes_zh) if data_limits != "无（核心块均可用）" else "；".join(notes_zh)

    # ---- fund flow ----
    flow_path = os.path.join(raw_dir, "flow.csv")
    fund_flow = []
    fund_summary = {"streak": "无资金流数据", "tendency": "信号不足", "evidence": "缺失", "cumulative": "—"}
    if os.path.exists(flow_path) and os.path.getsize(flow_path) > 0:
        ffout = json.loads(run_py("fund_flow.py", "--csv", flow_path, "--unit", "yi"))
        fund_summary = {
            "streak": "连续 %d 日%s" % (ffout["streak"]["days"], "净流入" if ffout["streak"]["direction"] == "inflow" else "净流出"),
            "tendency": ffout["tendency"],
            "evidence": ffout["evidence_level"],
            "cumulative": "3日累计 %.4f亿" % (ffout["cum"]["d3"]["main_net"] if ffout["cum"].get("d3") else 0),
        }
        for r in csv.DictReader(open(flow_path, newline="", encoding="utf-8")):
            if r.get("main_net"):
                fund_flow.append({"date": r["date"], "main_net": float(r["main_net"])})

    # ---- auto six-dim scores (transparent, derived from the computed evidence) ----
    def _clamp(x):
        return max(0.0, min(10.0, round(x, 1)))

    ma = lv_meta.get("ma") or {}
    above_ma20 = price > (ma.get("ma20") or price)
    ma20, ma60 = ma.get("ma20"), ma.get("ma60")
    trend_ok = bool(ma20 and price > ma20 and (ma60 is None or ma20 > ma60))
    pos52 = lv_meta.get("position_52w")
    s_pos = 5.0 + (2.0 if above_ma20 else -2.0) + (1.0 if trend_ok else -1.0)
    if pos52 is not None:
        s_pos += 0.5 if 30 <= pos52 <= 70 else (-0.5 if pos52 > 85 else 0)
    ev = str(fund_summary.get("evidence") or "")
    s_flow = 5.0 + (1.5 if fund_summary.get("tendency") == "吸筹倾向" else (-1.5 if fund_summary.get("tendency") == "派发倾向" else 0))
    if ev in ("C", "D", "insufficient", "缺失", ""):
        s_flow = 5.0
    atr_pct = lv_meta.get("atr14_pct")
    s_risk = 5.0 - (1.5 if (atr_pct or 0) >= 4 else (-1.0 if (atr_pct or 99) <= 1.5 else 0))
    hi52, lo52 = lv_meta.get("high_52w"), lv_meta.get("low_52w")
    rng = (hi52 - lo52) if (hi52 and lo52) else None
    dist_up = ((hi52 / price - 1) * 100) if hi52 else None
    dist_dn = ((lo52 / price - 1) * 100) if (lo52 and price) else None
    s_odds = 5.0
    if dist_up is not None and dist_dn is not None:
        s_odds = 5.0 + (min(2.0, max(-2.0, (dist_up / 10.0 - dist_dn / 10.0))))
    s_fund = 5.0
    s_cat = 5.0
    scores = [
        {"name": "位置与结构", "score": _clamp(s_pos)},
        {"name": "量价与资金", "score": _clamp(s_flow)},
        {"name": "基本面与估值", "score": _clamp(s_fund)},
        {"name": "催化与板块", "score": _clamp(s_cat)},
        {"name": "风险控制", "score": _clamp(s_risk)},
        {"name": "赔率结构", "score": _clamp(s_odds)},
    ]

    report = {
        "stock_name": snap.get("name") or code,
        "stock_code": normalize_code(code),
        "price": price,
        "change_pct": chg,
        "as_of": as_of,
        "phase_label": phase_label,
        "market_score": market_score,
        "market_verdict": market_verdict,
        "headline": headline,
        "action": action,
        "confidence": confidence,
        "key_levels": " | ".join(["%s %s（%s）" % (l["type"], l["price"], l["basis"]) for l in levels_out[:2]]),
        "guardrail_reason": "",
        "data_limits": data_limits,
        "phase_decision": {
            "window": phase_label + "跟踪",
            "immediate": "按条件执行" if action != "观望" else "观望",
            "watch": "价格与量能方向一致",
            "next_check": "下一交易日",
            "data_limits": data_limits,
        },
        "bars": chart_bars,
        "levels": levels_out,
        "scenarios": [
            {"name": "基准", "prob": 34, "trigger": "价格在关键支撑与压力之间区间震荡，量能维持常态", "target": "区间内反复"},
            {"name": "冲高", "prob": 33, "trigger": "放量站上上一条关键压力并站稳", "target": "上方下一档压力"},
            {"name": "回落", "prob": 33, "trigger": "跌破下方关键支撑且量能放大", "target": "下方下一档支撑"},
        ],
        "trade": {"entry": price,
                  "stop": levels_sup[0]["price"] if levels_sup else round(price * 0.95, 2),
                  "target": levels_res[0]["price"] if levels_res else round(price * 1.05, 2)},
        "fund_flow": fund_flow[-20:],
        "fund_summary": fund_summary,
        "scores": scores,
        "branches": {
            "holding": {"action": "持有，止损 %s（收盘有效跌破执行）" % (levels_sup[0]["price"] if levels_sup else round(price * 0.95, 2)),
                        "stop": str(levels_sup[0]["price"] if levels_sup else round(price * 0.95, 2)),
                        "invalidation": "收盘跌破 %s 且成交量放大" % (levels_sup[0]["price"] if levels_sup else round(price * 0.95, 2))},
            "flat": {"action": "不设买入区",
                     "stop": "不适用（无仓位）",
                     "trigger": "收盘后大盘状态分 ≥35 且放量站稳 %s" % (levels_res[0]["price"] if levels_res else round(price * 1.05, 2))},
        },
        "real_doubts": "",
        "watchlist": ["大盘成交额变化", "板块轮动", "关键价位突破/跌破"],
        "sources": [
            {"ref": "[1]", "detail": "富途牛牛行情与资金流（商业数据口径，L1）" if snap.get("source") == "futu" else "腾讯自选股行情（第三方行情口径，L2）"},
            {"ref": "[2]", "detail": "东方财富公开资金流（第三方行情口径，L2，若已接入）"},
            {"ref": "[3]", "detail": "Tushare 日线/复权（L3，用于交叉校验）"},
            {"ref": "[4]", "detail": "公司最新财报（一手来源，富途财报接口）"},
            {"ref": "[5]", "detail": "公开市场新闻与公告（非一手，需核实原文）"},
        ],
    }
    ap_res = action_prob.compute(action_prob.from_report(report))
    report["action_probs"] = ap_res
    report["conclusion_basis"] = "｜".join(f["reading"] for f in ap_res["factors"])
    report["headline"] = "%s；持有 %d%%｜买入 %d%%｜卖出 %d%%" % (
        headline, ap_res["hold"], ap_res["buy"], ap_res["sell"])
    return report


def cmd_futu(args):
    raw_dir = os.path.join(args.out_dir, "raw")
    cmd = ["fetch_data.py", "futu",
           "--quote", args.quote, "--kline", args.kline,
           "--capital", args.capital, "--out-dir", raw_dir]
    if args.valuation:
        cmd += ["--valuation", args.valuation]
    if args.finance:
        cmd += ["--finance", args.finance]
    run_py(*cmd)
    lv_args = ["--csv", os.path.join(raw_dir, "bars.csv")]
    if args.price:
        lv_args += ["--price", str(args.price)]
    levels_json = run_py("level_calc.py", *lv_args)
    levels = json.loads(levels_json)
    levels_res = sorted(levels.get("resistance", []), key=lambda x: x["price"])
    levels_sup = sorted(levels.get("support", []), key=lambda x: x["price"], reverse=True)

    market = load_json(args.market) if args.market else {"score": 40, "verdict": "震荡档，未触发做多否决"}
    report = build_report_data(
        raw_dir, args.code, market.get("score", 40), market.get("verdict", "震荡"),
        args.phase, args.as_of, args.headline, args.action, args.confidence, levels_res, levels_sup, levels)
    write_json(os.path.join(args.out_dir, "report_data.json"), report)
    run_py("render_report.py", "--data", os.path.join(args.out_dir, "report_data.json"),
           "--out", os.path.join(args.out_dir, "report.html"))
    print("report:", os.path.join(args.out_dir, "report.html"))


def cmd_tencent(args):
    raw_dir = os.path.join(args.out_dir, "raw")
    cmd = ["fetch_data.py", "tencent", "--day", args.day, "--code", args.code, "--out-dir", raw_dir]
    if args.snap:
        cmd += ["--snap", args.snap]
    if args.fflow:
        cmd += ["--fflow", args.fflow]
    if getattr(args, "ulist", None):
        cmd += ["--ulist", args.ulist]
    run_py(*cmd)
    levels_json = run_py("level_calc.py", "--csv", os.path.join(raw_dir, "bars.csv"))
    levels = json.loads(levels_json)
    levels_res = sorted(levels.get("resistance", []), key=lambda x: x["price"])
    levels_sup = sorted(levels.get("support", []), key=lambda x: x["price"], reverse=True)
    market = load_json(args.market) if args.market else {"score": 40, "verdict": "震荡档，未触发做多否决"}
    report = build_report_data(
        raw_dir, args.code, market.get("score", 40), market.get("verdict", "震荡"),
        args.phase, args.as_of, args.headline, args.action, args.confidence, levels_res, levels_sup, levels)
    write_json(os.path.join(args.out_dir, "report_data.json"), report)
    run_py("render_report.py", "--data", os.path.join(args.out_dir, "report_data.json"),
           "--out", os.path.join(args.out_dir, "report.html"))
    print("report:", os.path.join(args.out_dir, "report.html"))


def main():
    ap = argparse.ArgumentParser(description="a-share analyst pipeline")
    sub = ap.add_subparsers(dest="source", required=True)

    p = sub.add_parser("futu", help="Futu raw JSONs")
    p.add_argument("--code", required=True)
    p.add_argument("--quote", required=True)
    p.add_argument("--kline", required=True)
    p.add_argument("--capital", required=True)
    p.add_argument("--valuation")
    p.add_argument("--finance")
    p.add_argument("--market", help="market_score JSON")
    p.add_argument("--phase", default="盘后")
    p.add_argument("--as-of", default=datetime.now().strftime("%Y-%m-%d 盘后"))
    p.add_argument("--headline", default="基于富途一手数据生成")
    p.add_argument("--action", default="观望")
    p.add_argument("--confidence", default="中等")
    p.add_argument("--price", type=float, default=None)
    p.add_argument("--out-dir", default="./out")

    p = sub.add_parser("tencent", help="Tencent/Eastmoney raw files")
    p.add_argument("--code", required=True)
    p.add_argument("--snap")
    p.add_argument("--day", required=True)
    p.add_argument("--fflow")
    p.add_argument("--ulist", help="Eastmoney ulist.np snapshot JSON (fallback when fflow is rate-limited)")
    p.add_argument("--market")
    p.add_argument("--phase", default="盘后")
    p.add_argument("--as-of", default=datetime.now().strftime("%Y-%m-%d 盘后"))
    p.add_argument("--headline", default="基于公开行情数据生成")
    p.add_argument("--action", default="观望")
    p.add_argument("--confidence", default="中等")
    p.add_argument("--out-dir", default="./out")

    args = ap.parse_args()
    if args.source == "futu":
        cmd_futu(args)
    elif args.source == "tencent":
        cmd_tencent(args)


if __name__ == "__main__":
    main()
