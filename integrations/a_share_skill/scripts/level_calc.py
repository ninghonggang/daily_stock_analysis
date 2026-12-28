#!/usr/bin/env python3
"""Key price-level calculator for A-share daily bars (stdlib only).

Usage:
  python3 level_calc.py --csv bars.csv [--price 12.72] [--lookback 60]
                        [--exclude-last] [--entry 12.50 --stop 12.38 --target 13.15]

CSV header (case-insensitive): date,open,high,low,close,volume[,amount,turnover]
Output: JSON to stdout.
"""
import argparse
import csv
import json
import math
import sys
from datetime import datetime


def to_float(v):
    if v is None:
        return None
    s = str(v).strip().replace(",", "")
    if s in ("", "-", "--", "None", "null", "nan"):
        return None
    try:
        x = float(s)
    except ValueError:
        return None
    if math.isnan(x) or math.isinf(x):
        return None
    return x


def load_bars(path):
    rows = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise SystemExit("empty csv")
        mapping = {name.strip().lower(): name for name in reader.fieldnames}
        need = ["date", "open", "high", "low", "close", "volume"]
        for k in need:
            if k not in mapping:
                raise SystemExit("missing column: %s" % k)
        for raw in reader:
            d = {}
            for k in need + ["amount", "turnover"]:
                if k in mapping:
                    d[k] = raw.get(mapping[k])
            date_s = str(d.get("date", "")).strip()
            if not date_s:
                continue
            try:
                dt = datetime.strptime(date_s[:10], "%Y-%m-%d")
            except ValueError:
                try:
                    dt = datetime.strptime(date_s[:8], "%Y%m%d")
                except ValueError:
                    continue
            bar = {"date": dt.strftime("%Y-%m-%d")}
            ok = True
            for k in ["open", "high", "low", "close", "volume"]:
                val = to_float(d.get(k))
                if val is None:
                    ok = False
                    break
                bar[k] = val
            if not ok:
                continue
            bar["amount"] = to_float(d.get("amount"))
            bar["turnover"] = to_float(d.get("turnover"))
            rows.append(bar)
    rows.sort(key=lambda b: b["date"])
    return rows


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def rnd(x, n=3):
    return None if x is None else round(x, n)


def pct(a, b, n=2):
    if a is None or b in (None, 0):
        return None
    return round((a / b - 1.0) * 100.0, n)


def calc(rows, price=None, lookback=60):
    if len(rows) < 5:
        raise SystemExit("need at least 5 bars")
    closes = [b["close"] for b in rows]
    highs = [b["high"] for b in rows]
    lows = [b["low"] for b in rows]
    vols = [b["volume"] for b in rows]
    last = rows[-1]
    px = price if price is not None else last["close"]

    out = {
        "bars": len(rows),
        "last_date": last["date"],
        "last_close": rnd(last["close"]),
        "prev_close": rnd(rows[-2]["close"]) if len(rows) >= 2 else None,
        "chg_pct": pct(last["close"], rows[-2]["close"]) if len(rows) >= 2 else None,
        "price_used": rnd(px),
        "price_source": "input" if price is not None else "last_close",
    }

    ma = {}
    for n in (5, 10, 20, 30, 60, 120, 250):
        if len(closes) >= n:
            ma["ma%d" % n] = rnd(mean(closes[-n:]))
        else:
            ma["ma%d" % n] = None
    out["ma"] = ma

    vol_avg = {}
    for n in (5, 10, 20, 60):
        if len(vols) >= n + 1:
            vol_avg["avg_vol%d_prior" % n] = rnd(mean(vols[-(n + 1):-1]), 0)
        elif len(vols) >= n:
            vol_avg["avg_vol%d_prior" % n] = rnd(mean(vols[-n:]), 0)
        else:
            vol_avg["avg_vol%d_prior" % n] = None
    last_vol = vols[-1]
    a20 = vol_avg.get("avg_vol20_prior")
    a5 = vol_avg.get("avg_vol5_prior")
    vol_avg["last_vol"] = rnd(last_vol, 0)
    vol_avg["last_vol_ratio_20"] = rnd(last_vol / a20, 2) if a20 else None
    vol_avg["vol_ratio_5_20"] = rnd(a5 / a20, 2) if (a5 and a20) else None

    amts = [b.get("amount") for b in rows]
    amt_vals = [a for a in amts if a is not None]
    if len(amt_vals) >= 21:
        amt_prior20 = mean([a for a in amts[-21:-1] if a is not None])
        vol_avg["last_amount"] = rnd(amts[-1], 0) if amts[-1] is not None else None
        vol_avg["avg_amount20_prior"] = rnd(amt_prior20, 0)
        vol_avg["last_amount_ratio_20"] = rnd(amts[-1] / amt_prior20, 2) if (amts[-1] is not None and amt_prior20) else None
    out["volume"] = vol_avg

    n = min(lookback, len(rows))
    seg = rows[-n:]
    hi_bar = max(seg, key=lambda b: b["high"])
    lo_bar = min(seg, key=lambda b: b["low"])
    hi, lo = hi_bar["high"], lo_bar["low"]
    out["swing"] = {
        "lookback": n,
        "high": rnd(hi),
        "high_date": hi_bar["date"],
        "low": rnd(lo),
        "low_date": lo_bar["date"],
        "range_pct": rnd((hi / lo - 1.0) * 100.0, 2) if lo else None,
        "from_high_pct": rnd((px / hi - 1.0) * 100.0, 2) if hi else None,
        "from_low_pct": rnd((px / lo - 1.0) * 100.0, 2) if lo else None,
    }

    fib = {}
    if hi > lo:
        for r in (0.382, 0.5, 0.618, 0.786):
            fib["retrace_down_%s" % str(r).replace("0.", "")] = rnd(lo + (hi - lo) * r)
        for r in (0.382, 0.5):
            fib["retrace_up_%s" % str(r).replace("0.", "")] = rnd(hi - (hi - lo) * r)
    out["fib"] = fib

    if len(rows) >= 15:
        trs = []
        for i in range(len(rows) - 14, len(rows)):
            b, p = rows[i], rows[i - 1]
            tr = max(b["high"] - b["low"], abs(b["high"] - p["close"]), abs(b["low"] - p["close"]))
            trs.append(tr)
        atr = mean(trs)
        out["atr14"] = rnd(atr)
        out["atr14_pct"] = rnd(atr / px * 100.0, 2) if px else None
    else:
        out["atr14"] = None
        out["atr14_pct"] = None

    recent = {}
    for k in (3, 5, 10, 20):
        if len(rows) >= k:
            recent["high_%d" % k] = rnd(max(highs[-k:]))
            recent["low_%d" % k] = rnd(min(lows[-k:]))
    out["recent"] = recent

    if len(rows) >= 60:
        seg52 = rows[-min(250, len(rows)):]
        h52 = max(b["high"] for b in seg52)
        l52 = min(b["low"] for b in seg52)
        out["position_52w"] = rnd((px - l52) / (h52 - l52) * 100.0, 1) if h52 > l52 else None
        out["high_52w"] = rnd(h52)
        out["low_52w"] = rnd(l52)
    else:
        out["position_52w"] = None

    cands = []

    def add(p, src):
        if p is None or p <= 0:
            return
        cands.append((float(p), src))

    add(hi, "swing_high_%dd" % n)
    add(lo, "swing_low_%dd" % n)
    for k, v in recent.items():
        if k.startswith("high"):
            add(v, "recent_" + k)
        else:
            add(v, "recent_" + k)
    for k, v in ma.items():
        if v is not None:
            add(v, k)
    for k, v in fib.items():
        add(v, k)
    add(last["close"], "last_close")
    if len(rows) >= 2:
        add(rows[-2]["close"], "prev_close")

    cands.sort(key=lambda t: t[0])
    clusters = []
    tol = 0.004
    for p, src in cands:
        if clusters and abs(p - clusters[-1]["price"]) / clusters[-1]["price"] <= tol:
            c = clusters[-1]
            c["price"] = (c["price"] * c["n"] + p) / (c["n"] + 1)
            c["n"] += 1
            if src not in c["sources"]:
                c["sources"].append(src)
        else:
            clusters.append({"price": p, "n": 1, "sources": [src]})

    res, sup = [], []
    for c in clusters:
        item = {"price": round(c["price"], 3), "sources": c["sources"]}
        if c["price"] > px * 1.002:
            res.append(item)
        elif c["price"] < px * 0.998:
            sup.append(item)
    res.sort(key=lambda x: x["price"])
    sup.sort(key=lambda x: -x["price"])
    out["resistance"] = res[:6]
    out["support"] = sup[:6]

    notes = []
    if ma.get("ma20") is not None:
        if px > ma["ma20"]:
            notes.append("price above MA20")
        else:
            notes.append("price below MA20")
    if all(ma.get(k) is not None for k in ("ma5", "ma10", "ma20")):
        if ma["ma5"] > ma["ma10"] > ma["ma20"]:
            notes.append("MA5>MA10>MA20 bullish alignment")
        elif ma["ma5"] < ma["ma10"] < ma["ma20"]:
            notes.append("MA5<MA10<MA20 bearish alignment")
    vr = vol_avg.get("last_vol_ratio_20")
    if vr is not None:
        if vr >= 1.5:
            notes.append("volume expansion (>=1.5x 20d avg)")
        elif vr <= 0.7:
            notes.append("volume contraction (<=0.7x 20d avg)")
    if out.get("atr14_pct") is not None and out["atr14_pct"] >= 4.0:
        notes.append("high volatility (ATR14 >= 4% of price)")
    if out.get("position_52w") is not None:
        if out["position_52w"] <= 20:
            notes.append("near 52w low zone")
        elif out["position_52w"] >= 80:
            notes.append("near 52w high zone")
    out["notes"] = notes
    return out


def main():
    ap = argparse.ArgumentParser(description="A-share key level calculator")
    ap.add_argument("--csv", required=True)
    ap.add_argument("--price", type=float, default=None)
    ap.add_argument("--lookback", type=int, default=60)
    ap.add_argument("--exclude-last", action="store_true",
                    help="drop the last bar (unfinished intraday bar) before computing MAs/volume")
    ap.add_argument("--entry", type=float, default=None)
    ap.add_argument("--stop", type=float, default=None)
    ap.add_argument("--target", type=float, default=None)
    args = ap.parse_args()

    rows = load_bars(args.csv)
    given = [x is not None for x in (args.entry, args.stop, args.target)]
    if any(given) and not all(given):
        raise SystemExit("--entry, --stop and --target must be given together")
    excluded = None
    if args.exclude_last and len(rows) > 1:
        excluded = rows[-1]
        rows = rows[:-1]
    out = calc(rows, args.price, args.lookback)
    if excluded is not None:
        out["excluded_last_bar"] = {"date": excluded["date"], "close": rnd(excluded["close"])}
    if args.entry is not None and args.stop is not None and args.target is not None:
        e, s, t = args.entry, args.stop, args.target
        risk = (e - s) / e * 100.0 if e else None
        reward = (t - e) / e * 100.0 if e else None
        out["trade"] = {
            "entry": e,
            "stop": s,
            "target": t,
            "risk_pct": rnd(risk, 2),
            "reward_pct": rnd(reward, 2),
            "rr": rnd((t - e) / (e - s), 2) if e != s else None,
        }
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    print()


if __name__ == "__main__":
    main()
