#!/usr/bin/env python3
"""Fund-flow tier breakdown and main-capital tendency (stdlib only).

Parses either:
  --csv FILE      columns: date,main_net,small,medium,large,super_large[,close][,amount]
                  (same column order as Eastmoney fflow daykline fields2)
  --json-file FILE Eastmoney fflow/daykline/get JSON (data.klines, amounts in yuan)

All net amounts are normalized to 亿元 (100 million CNY) in the output.

Output JSON:
  tier breakdown, cumulative 3/5/10/20-day sums, consecutive same-direction
  streak, price-direction consistency, and a probability-worded tendency
  (吸筹倾向 / 派发倾向 / 分歧背离 / 中性 / 信号不足) with evidence level.

This is an ESTIMATE based on per-trade size tiers, NOT real account positions:
large orders can be split, algorithms slice orders, and wash trades create
both sides. Never assert "a specific main player is buying/selling".
"""
import argparse
import csv
import json
import sys

UNIT = {"yi": 1.0, "wan": 1e-4, "yuan": 1e-8}  # to 亿元
TIERS = ("main_net", "small", "medium", "large", "super_large")
WINDOWS = (3, 5, 10, 20)
CAVEATS = [
    "主力=超大单+大单，为按单笔金额分档的估算口径，非真实账户资金；大单可拆单、算法可拆细、对倒可双边制造大单。",
    "不同平台分档阈值不同，同一标的同日数字可差 30%+，须标注平台口径，多源冲突时并列。",
    "单日方向不可定性（可能为对倒或短线套利）；连续 >=3 日且与价格、量能共振才赋权。",
    "输出为'倾向'而非事实，不得断言'某主力在出货/建仓'；须与位置、量能、基本面、催化交叉印证。",
]


def _f(v):
    if v is None:
        return None
    s = str(v).strip()
    if s in ("", "-", "--", "None", "null"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def load_csv(path, unit):
    k = UNIT[unit]
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as fp:
        for r in csv.DictReader(fp):
            d = {"date": (r.get("date") or "").strip()}
            for t in TIERS:
                d[t] = _f(r.get(t))
                if d[t] is not None:
                    d[t] = round(d[t] * k, 4)
            d["close"] = _f(r.get("close"))
            d["amount"] = _f(r.get("amount"))
            if d["amount"] is not None:
                d["amount"] = round(d["amount"] * k, 4)
            rows.append(d)
    return rows, "csv"


def load_eastmoney(path):
    j = json.load(open(path, encoding="utf-8"))
    klines = ((j.get("data") or {}).get("klines") or [])
    rows = []
    for line in klines:
        p = line.split(",")
        if len(p) < 6:
            continue
        # fields2: f51 date, f52 main, f53 small, f54 medium, f55 large, f56 super_large (yuan)
        date = p[0].strip()
        if not date:
            continue
        vals = [_f(x) for x in p[1:6]]
        d = {"date": date}
        for t, v in zip(TIERS, vals):
            d[t] = round(v * UNIT["yuan"], 4) if v is not None else None
        # fields2 ... f62=close, f63=change_pct (only when full field list requested)
        d["close"] = _f(p[11]) if len(p) > 11 else None
        d["amount"] = None
        rows.append(d)
    return rows, "eastmoney_json"


def _sum(rows, key, n):
    vals = [r[key] for r in rows[-n:] if r.get(key) is not None]
    if len(vals) < n or not vals:
        return None
    return round(sum(vals), 4)


def _streak(rows, threshold=0.0):
    """Consecutive same-sign main_net days ending at the last row."""
    vals = [r["main_net"] for r in rows if r.get("main_net") is not None]
    if not vals:
        return {"days": 0, "direction": "flat", "dates": []}
    last = vals[-1]
    if abs(last) <= threshold:
        return {"days": 0, "direction": "flat", "dates": []}
    sign = 1 if last > 0 else -1
    days = 0
    for v in reversed(vals):
        if v is not None and ((v > threshold and sign > 0) or (v < -threshold and sign < 0)):
            days += 1
        else:
            break
    return {"days": days, "direction": "inflow" if sign > 0 else "outflow",
            "dates": [r["date"] for r in rows[-days:]]}


def _price_alignment(rows, n):
    """Compare main_net direction with close change over last n bars."""
    sub = [r for r in rows[-n:] if r.get("close") is not None and r.get("main_net") is not None]
    if len(sub) < 2:
        return None
    c0, c1 = sub[0]["close"], sub[-1]["close"]
    if not c0 or c1 is None:
        return None
    chg = round((c1 / c0 - 1) * 100, 2)
    net = round(sum(r["main_net"] for r in sub), 4)
    if abs(net) < 0.01 or abs(chg) < 0.1:
        align = "neutral"
    elif (net > 0 and chg > 0) or (net < 0 and chg < 0):
        align = "aligned"
    else:
        align = "divergent"
    return {"bars": len(sub), "main_net": net, "price_chg_pct": chg, "alignment": align}


def analyze(rows, min_streak=3, intraday=False, source="csv"):
    out = {
        "unit": "亿元",
        "source_format": source,
        "intraday": intraday,
        "bars": len(rows),
        "caveats": CAVEATS,
        "notes": [],
    }
    if not rows:
        out.update({"error": "empty input", "tendency": "信号不足", "evidence_level": "insufficient"})
        return out
    last = rows[-1]
    out["last_date"] = last["date"]
    for t in TIERS:
        out["last_" + t] = last.get(t)
    # consistency check: main_net should equal super_large + large
    if all(last.get(t) is not None for t in ("main_net", "super_large", "large")):
        calc = round(last["super_large"] + last["large"], 4)
        if abs(calc - last["main_net"]) > 0.02:
            out["notes"].append("main_net(%.4f) != super_large+large(%.4f)，以平台 main_net 为准并核实口径" % (last["main_net"], calc))
    out["cum"] = {}
    for n in WINDOWS:
        block = {t: _sum(rows, t, n) for t in TIERS}
        block["price_alignment"] = _price_alignment(rows, n) if n in (3, 5, 10) else None
        out["cum"]["d%d" % n] = block if any(v is not None for v in block.values()) else None
    st = _streak(rows)
    out["streak"] = st
    out["price_alignment_d3"] = _price_alignment(rows, 3)
    out["price_alignment_d5"] = _price_alignment(rows, 5)

    # tendency with evidence gating
    d3 = out["cum"]["d3"]
    d5 = out["cum"]["d5"]
    net3 = d3["main_net"] if d3 else None
    net5 = d5["main_net"] if d5 else None
    al3 = (out["price_alignment_d3"] or {}).get("alignment")
    al5 = (out["price_alignment_d5"] or {}).get("alignment")

    if st["days"] < min_streak or net3 is None:
        tendency, ev = "信号不足", "insufficient"
        reason = "连续同向不足 %d 日（当前 %d 日）或 3 日累计缺失，单日/两日不可定性" % (min_streak, st["days"])
    elif st["direction"] == "inflow" and net3 > 0:
        if al3 == "aligned" or al5 == "aligned":
            tendency, ev = "吸筹倾向", "B"
            reason = "主力连续 %d 日净流入且 3 日净额为正，与价格同向（共振）" % st["days"]
        elif al3 == "divergent" or al5 == "divergent":
            tendency, ev = "分歧背离", "C"
            reason = "主力连续净流入但价格背离，需警惕拉高或对倒，证据不足"
        else:
            tendency, ev = "吸筹倾向", "C"
            reason = "主力连续 %d 日净流入，但缺价格共振确认（无 close 列或变动过小）" % st["days"]
    elif st["direction"] == "outflow" and net3 < 0:
        if al3 == "aligned" or al5 == "aligned":
            tendency, ev = "派发倾向", "B"
            reason = "主力连续 %d 日净流出且 3 日净额为负，与价格同向（共振）" % st["days"]
        elif al3 == "divergent" or al5 == "divergent":
            tendency, ev = "分歧背离", "C"
            reason = "主力连续净流出但价格背离（可能是洗盘或承接），证据不足"
        else:
            tendency, ev = "派发倾向", "C"
            reason = "主力连续 %d 日净流出，但缺价格共振确认（无 close 列或变动过小）" % st["days"]
    else:
        tendency, ev = "中性", "C"
        reason = "近期主力方向不稳定或累计接近零"
    out["tendency"] = tendency
    out["evidence_level"] = ev
    out["reason"] = reason
    out["wording"] = "呈现%s（%s级证据，非事实断言，须与位置/量能/基本面/催化交叉印证）" % (tendency, ev)
    if intraday:
        out["notes"].append("含盘中未收盘数据，以收盘价为准；收盘后须重算")
    return out


def main():
    ap = argparse.ArgumentParser(description="Fund-flow tier breakdown and main-capital tendency")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--csv", help="CSV: date,main_net,small,medium,large,super_large[,close][,amount]")
    g.add_argument("--json-file", help="Eastmoney fflow/daykline/get JSON")
    ap.add_argument("--unit", choices=["yi", "wan", "yuan"], default="yi", help="CSV amount unit (default yi=亿元)")
    ap.add_argument("--min-streak", type=int, default=3, help="min consecutive days to assign tendency (default 3)")
    ap.add_argument("--intraday", action="store_true", help="mark data as intraday / not closed")
    args = ap.parse_args()
    try:
        if args.csv:
            rows, src = load_csv(args.csv, args.unit)
        else:
            rows, src = load_eastmoney(args.json_file)
        res = analyze(rows, args.min_streak, args.intraday, src)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    except Exception as e:
        print("fund_flow: error: %s" % e, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
