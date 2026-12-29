#!/usr/bin/env python3
"""Deterministic buy/hold/sell probability calculator (stdib only, Python >= 3.8).

Turns observable, numeric inputs into a 100%-summing action distribution plus a
factor breakdown. No model opinion and no historical hit-rate claim: the numbers
are a weighted score of today's evidence, recomputable from the same inputs.

Usage:
  python3 action_prob.py --json-file inputs.json
  python3 action_prob.py --report report_data.json --write
"""
import argparse
import json
import math
import os
import sys

HOLD_MIN_WHEN_VETO = 45


def _num(v, default=0.0):
    try:
        if v is None or v == "":
            return default
        return float(v)
    except (TypeError, ValueError):
        return default


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def _largest_remainder(raw, total=100):
    """Round three non-negative scores to integers summing exactly to total."""
    s = sum(raw)
    if s <= 0:
        return [total // 3, total // 3, total - 2 * (total // 3)]
    exact = [v * total / s for v in raw]
    base = [int(math.floor(x)) for x in exact]
    rem = total - sum(base)
    order = sorted(range(3), key=lambda i: (exact[i] - base[i], raw[i]), reverse=True)
    for i in order[:rem]:
        base[i] += 1
    return base


def _ma(closes, n):
    if len(closes) < n:
        return None
    return sum(closes[-n:]) / n


def from_report(d):
    """Extract numeric evidence from a report_data.json structure."""
    price = _num(d.get("price"))
    bars = d.get("bars") or []
    closes = [_num(b.get("close")) for b in bars if b.get("close") is not None]
    mas = {}
    for n in (5, 10, 20, 30, 60):
        v = _ma(closes, n)
        if v is not None:
            mas["ma%d" % n] = round(v, 4)
    above = sum(1 for v in mas.values() if price > v) if mas else 0
    ma_ratio = above / float(len(mas)) if mas else 0.0

    vol_ratio = None
    if len(bars) >= 21:
        vols = [_num(b.get("volume")) for b in bars]
        avg20 = sum(vols[-21:-1]) / 20.0
        if avg20 > 0:
            vol_ratio = vols[-1] / avg20

    win = bars[-250:] if len(bars) >= 60 else bars
    hi = max(_num(b.get("high"), _num(b.get("close"))) for b in win)
    lo = min(_num(b.get("low"), _num(b.get("close"))) for b in win)
    pos_pct = None
    if hi > lo:
        pos_pct = round(100.0 * (price - lo) / (hi - lo), 1)

    as_of = str(d.get("as_of", ""))
    intraday = ("盘中" in as_of and "未收盘" in as_of) or bool(d.get("intraday"))
    if vol_ratio is not None and intraday:
        # Half-day volume cannot be scored against a full-day average.
        vol_ratio = None

    tr = d.get("trade") or {}
    odds = _num(d.get("odds"), None)
    if odds is None:
        stop = _num(tr.get("stop"))
        target = _num(tr.get("target"))
        if stop > 0 and price > stop and target > price:
            odds = (target - price) / (price - stop)

    fs = d.get("fund_summary") or {}
    streak_txt = str(fs.get("streak", ""))
    streak = 0
    if "连续" in streak_txt:
        n = "".join(c for c in streak_txt if c.isdigit())
        if n:
            streak = int(n)
            if "流出" in streak_txt:
                streak = -streak
    cum3 = 0.0
    cum_txt = str(fs.get("cumulative", ""))
    if "累计" in cum_txt:
        import re
        tail = cum_txt.split("累计", 1)[1].replace("−", "-")
        m = re.search(r"([+\-]?\d+(?:\.\d+)?)", tail)
        if m:
            cum3 = float(m.group(1))
    evidence = str(fs.get("evidence", "")).lower()
    fund_confirmed = (abs(streak) >= 3 and "insufficient" not in evidence and "信号不足" not in str(fs.get("tendency", "")))

    return {
        "market_score": _num(d.get("market_score")),
        "market_verdict": str(d.get("market_verdict", "")),
        "price": price,
        "ma": mas,
        "ma_above": above,
        "ma_count": len(mas),
        "ma_ratio": ma_ratio,
        "vol_ratio": vol_ratio,
        "pos_pct": pos_pct,
        "odds": odds,
        "fund_streak": streak,
        "fund_cum3": cum3,
        "fund_confirmed": fund_confirmed,
        "fund_intraday_net": _num(d.get("intraday_main_net"), None),
        "intraday": intraday,
        "veto": bool(d.get("market_veto", False)) or (_num(d.get("market_score"), 100) < 35),
        "data_quality": str(d.get("data_quality", "usable")),
    }


def compute(inp):
    """Return {buy, hold, sell, basis, factors, veto, intraday}."""
    ms = _num(inp.get("market_score"))
    veto = bool(inp.get("veto")) or (0 < ms < 35)
    intraday = bool(inp.get("intraday"))
    ma_ratio = _num(inp.get("ma_ratio"), None)
    if ma_ratio is None:
        above = _num(inp.get("ma_above"))
        cnt = _num(inp.get("ma_count"), 5)
        ma_ratio = above / cnt if cnt > 0 else 0.0
    vr = inp.get("vol_ratio")
    vr = _num(vr, None)
    odds = _num(inp.get("odds"), None)
    pos = _num(inp.get("pos_pct"), None)
    streak = int(_num(inp.get("fund_streak")))
    cum3 = _num(inp.get("fund_cum3"))
    intraday_net = _num(inp.get("fund_intraday_net"), None)
    quality = str(inp.get("data_quality", "usable")).lower()

    factors = []

    def add(name, reading, w, b, h, s):
        factors.append({"name": name, "reading": reading, "weight": w,
                        "buy": round(b * w, 2), "hold": round(h * w, 2), "sell": round(s * w, 2)})

    # 1. Market gate (weight 2.0)
    if veto or ms < 35:
        add("大盘闸门", "%g分 防守/否决" % ms, 2.0, 0.0, 0.5, 1.0)
    elif ms >= 65:
        add("大盘闸门", "%g分 进攻" % ms, 2.0, 1.0, 0.25, 0.0)
    else:
        add("大盘闸门", "%g分 震荡" % ms, 2.0, 0.3, 0.7, 0.2)

    # 2. Moving-average structure (weight 1.5)
    if ma_ratio >= 0.8:
        add("均线结构", "站上 %.0f%% 关键均线" % (ma_ratio * 100), 1.5, 1.0, 0.2, 0.0)
    elif ma_ratio >= 0.5:
        add("均线结构", "站上 %.0f%% 关键均线" % (ma_ratio * 100), 1.5, 0.55, 0.55, 0.15)
    elif ma_ratio >= 0.2:
        add("均线结构", "站上 %.0f%% 关键均线" % (ma_ratio * 100), 1.5, 0.2, 0.65, 0.4)
    else:
        add("均线结构", "站上 %.0f%% 关键均线" % (ma_ratio * 100), 1.5, 0.0, 0.4, 1.0)

    # 3. Volume confirmation (weight 1.2); intraday is explicitly unconfirmed
    if intraday or vr is None:
        add("量能确认", "盘中未收盘，量能不计入" if intraday else "量能数据缺失", 1.2, 0.08, 1.0, 0.08)
    elif vr >= 1.2:
        add("量能确认", "收盘量比 %.2f（≥1.2）" % vr, 1.2, 1.0, 0.25, 0.0)
    elif vr >= 0.8:
        add("量能确认", "收盘量比 %.2f" % vr, 1.2, 0.5, 0.65, 0.25)
    else:
        add("量能确认", "收盘量比 %.2f（<0.8）" % vr, 1.2, 0.15, 0.65, 0.7)

    # 4. Fund flow resonance (weight 1.2)
    if abs(streak) >= 3 and (streak > 0) == (cum3 >= 0):
        if streak > 0:
            add("资金共振", "连续 %d 日净流入、3日 %+.2f亿" % (streak, cum3), 1.2, 1.0, 0.15, 0.0)
        else:
            add("资金共振", "连续 %d 日净流出、3日 %+.2f亿" % (abs(streak), cum3), 1.2, 0.0, 0.15, 1.0)
    elif intraday and intraday_net is not None:
        add("资金共振", "盘中分档净额 %+.2f亿（未收盘）" % intraday_net, 1.2, 0.35, 0.6, 0.15)
    else:
        add("资金共振", "连续 %d 日、3日 %+.2f亿，未达共振" % (streak, cum3), 1.2, 0.15, 0.8, 0.15)

    # 5. Odds (weight 1.0)
    if odds is None:
        add("近端赔率", "无有效止损/目标位", 1.0, 0.0, 1.0, 0.2)
    elif odds >= 2.0:
        add("近端赔率", "%.2f（≥2.0）" % odds, 1.0, 1.0, 0.2, 0.0)
    elif odds >= 1.5:
        add("近端赔率", "%.2f" % odds, 1.0, 0.7, 0.5, 0.1)
    elif odds >= 1.0:
        add("近端赔率", "%.2f（<1.5）" % odds, 1.0, 0.2, 0.75, 0.3)
    else:
        add("近端赔率", "%.2f（<1.0）" % odds, 1.0, 0.0, 0.55, 1.0)

    # 6. 52-week position (weight 0.6)
    if pos is None:
        add("52周分位", "数据缺失", 0.6, 0.0, 1.0, 0.0)
    elif pos < 30 and ma_ratio >= 0.6:
        add("52周分位", "%.1f%% 且站上多数均线" % pos, 0.6, 0.9, 0.35, 0.0)
    elif pos < 30:
        add("52周分位", "%.1f%% 但均线空头" % pos, 0.6, 0.2, 0.7, 0.35)
    elif pos > 80:
        add("52周分位", "%.1f%%（高位）" % pos, 0.6, 0.0, 0.5, 0.8)
    else:
        add("52周分位", "%.1f%%" % pos, 0.6, 0.2, 0.6, 0.2)

    # 7. Data quality / timing (weight 0.5)
    if intraday or quality in ("poor", "limited", "stale", "missing"):
        add("数据时点", "盘中未收盘" if intraday else "数据质量 %s" % quality, 0.5, 0.0, 1.0, 0.3)
    else:
        add("数据时点", "收盘数据完整", 0.5, 0.3, 0.5, 0.2)

    raw = [sum(f[k] for f in factors) for k in ("buy", "hold", "sell")]
    if veto:
        raw[0] = 0.0
    buy, hold, sell = _largest_remainder(raw)
    if veto and hold < HOLD_MIN_WHEN_VETO:
        move = HOLD_MIN_WHEN_VETO - hold
        take = min(sell, move)
        sell -= take
        hold += take
    basis = "｜".join(f["reading"] for f in factors)
    return {
        "buy": buy, "hold": hold, "sell": sell,
        "basis": basis, "factors": factors,
        "veto": veto, "intraday": intraday,
        "method": "quantitative-factor-score-v1",
    }


def main():
    ap = argparse.ArgumentParser(description="Compute deterministic buy/hold/sell probabilities")
    ap.add_argument("--json-file", help="input evidence JSON")
    ap.add_argument("--report", help="report_data.json to read evidence from")
    ap.add_argument("--write", action="store_true", help="write action_probs back into --report")
    ap.add_argument("--out", help="write result JSON to this path")
    args = ap.parse_args()
    if args.report:
        d = json.load(open(args.report, encoding="utf-8"))
        inp = d.get("action_input") or from_report(d)
        res = compute(inp)
        if args.write:
            d["action_probs"] = res
            with open(args.report, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=2)
    elif args.json_file:
        res = compute(json.load(open(args.json_file, encoding="utf-8")))
    else:
        ap.error("one of --json-file or --report is required")
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=2)
    json.dump(res, sys.stdout, ensure_ascii=False, indent=2)
    print()


if __name__ == "__main__":
    main()
