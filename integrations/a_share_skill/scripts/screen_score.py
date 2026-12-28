#!/usr/bin/env python3
"""Candidate screener: hard filters + percentile scoring (stdlib only).

Usage:
  python3 screen_score.py --csv candidates.csv
  python3 screen_score.py --csv candidates.csv --min-amount 1 --max-pe 60 --min-roe 0 --top 10
  python3 screen_score.py --csv candidates.csv --weights '{"mom20":0.2,"roe":0.2,"pe_ttm":0.1}'   # merges over defaults
  python3 screen_score.py --csv candidates.csv --json

CSV columns (case-insensitive, missing optional columns are allowed):
  code,name,close,chg_pct,amount,pe_ttm,pb,roe,profit_yoy,rev_yoy,div_yield,mom20,mom60,vol_ratio
  amount: 元 / 万元 / 亿元, auto-detected or forced via --amount-unit
  roe/profit_yoy/rev_yoy/div_yield/mom20/mom60: percent numbers (e.g. 12.5 means 12.5%)
  --no-loss drops rows with ROE<0 or profit_yoy<=-100 (turned to loss); missing>=4 metrics are dropped too
"""
import argparse
import csv
import json
import math
import statistics
import sys

DEFAULT_WEIGHTS = {
    "mom20": 0.15,
    "mom60": 0.10,
    "vol_ratio": 0.10,
    "pe_ttm": 0.10,
    "pb": 0.05,
    "roe": 0.15,
    "profit_yoy": 0.15,
    "rev_yoy": 0.10,
    "div_yield": 0.10,
}

# direction: +1 higher is better, -1 lower is better
DIRECTION = {
    "mom20": 1,
    "mom60": 1,
    "vol_ratio": 1,
    "pe_ttm": -1,
    "pb": -1,
    "roe": 1,
    "profit_yoy": 1,
    "rev_yoy": 1,
    "div_yield": 1,
}

FIELDS = ["close", "chg_pct", "amount", "pe_ttm", "pb", "roe", "profit_yoy", "rev_yoy", "div_yield", "mom20", "mom60", "vol_ratio"]


def to_float(v):
    if v is None:
        return None
    s = str(v).strip().replace(",", "").replace("%", "")
    if s in ("", "-", "--", "None", "null", "nan", "N/A"):
        return None
    try:
        x = float(s)
    except ValueError:
        return None
    if math.isnan(x) or math.isinf(x):
        return None
    return x


def load_rows(path):
    out = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise SystemExit("empty csv")
        mapping = {n.strip().lower(): n for n in reader.fieldnames}
        if "code" not in mapping or "name" not in mapping:
            raise SystemExit("csv needs code and name columns")
        for raw in reader:
            code = str(raw.get(mapping["code"], "")).strip()
            if not code:
                continue
            row = {"code": code, "name": str(raw.get(mapping["name"], "")).strip()}
            for k in FIELDS:
                row[k] = to_float(raw.get(mapping[k])) if k in mapping else None
            out.append(row)
    return out


def percentile_ranks(values):
    """Return dict index->rank in [0,1] over non-missing values (average ties)."""
    pairs = [(i, v) for i, v in enumerate(values) if v is not None]
    n = len(pairs)
    ranks = {}
    if n == 0:
        return ranks
    if n == 1:
        ranks[pairs[0][0]] = 0.5
        return ranks
    pairs.sort(key=lambda t: t[1])
    i = 0
    while i < n:
        j = i
        while j + 1 < n and pairs[j + 1][1] == pairs[i][1]:
            j += 1
        avg_rank = (i + j) / 2.0
        for k in range(i, j + 1):
            ranks[pairs[k][0]] = avg_rank / (n - 1)
        i = j + 1
    return ranks


def winsorize(row):
    """Clip extreme values so one metric cannot dominate."""
    r = dict(row)
    if r["pe_ttm"] is not None and r["pe_ttm"] <= 0:
        r["pe_ttm"] = None
    if r["pb"] is not None and r["pb"] <= 0:
        r["pb"] = None
    if r["mom20"] is not None:
        r["mom20"] = max(min(r["mom20"], 150.0), -60.0)
    if r["mom60"] is not None:
        r["mom60"] = max(min(r["mom60"], 300.0), -70.0)
    if r["vol_ratio"] is not None:
        r["vol_ratio"] = max(min(r["vol_ratio"], 3.0), 0.2)
    if r["profit_yoy"] is not None:
        r["profit_yoy"] = max(min(r["profit_yoy"], 200.0), -100.0)
    if r["rev_yoy"] is not None:
        r["rev_yoy"] = max(min(r["rev_yoy"], 200.0), -100.0)
    if r["roe"] is not None:
        r["roe"] = max(min(r["roe"], 60.0), -60.0)
    if r["div_yield"] is not None:
        r["div_yield"] = max(min(r["div_yield"], 15.0), 0.0)
    return r


def apply_filters(rows, args):
    kept, dropped = [], []
    for r in rows:
        reasons = []
        amt = r["amount"]
        if args.min_amount is not None:
            if amt is None:
                reasons.append("amount missing")
            elif amt < args.min_amount:
                reasons.append("amount %.2f亿 < %.2f亿" % (amt, args.min_amount))
        if args.max_pe is not None:
            if r["pe_ttm"] is None:
                reasons.append("PE missing/negative")
            elif r["pe_ttm"] > args.max_pe:
                reasons.append("PE %.1f > %.1f" % (r["pe_ttm"], args.max_pe))
        if args.max_pb is not None:
            if r["pb"] is None:
                reasons.append("PB missing")
            elif r["pb"] > args.max_pb:
                reasons.append("PB %.2f > %.2f" % (r["pb"], args.max_pb))
        if args.min_roe is not None:
            if r["roe"] is None:
                reasons.append("ROE missing")
            elif r["roe"] < args.min_roe:
                reasons.append("ROE %.1f < %.1f" % (r["roe"], args.min_roe))
        if args.min_div is not None:
            if r["div_yield"] is None or r["div_yield"] < args.min_div:
                reasons.append("dividend below %.2f" % args.min_div)
        if args.no_loss:
            if r["roe"] is None and r["profit_yoy"] is None:
                reasons.append("profit data missing")
            elif (r["roe"] is not None and r["roe"] < 0) or (r["profit_yoy"] is not None and r["profit_yoy"] <= -100):
                reasons.append("loss-making (ROE %s, profitYoy %s)" % (
                    "-" if r["roe"] is None else "%.1f" % r["roe"],
                    "-" if r["profit_yoy"] is None else "%.1f" % r["profit_yoy"]))
        if reasons:
            dropped.append({"code": r["code"], "name": r["name"], "reasons": reasons})
        else:
            kept.append(r)
    return kept, dropped


def score(rows, weights):
    metrics = [m for m, w in weights.items() if w and w > 0 and m in DIRECTION]
    ranks = {}
    for m in metrics:
        vals = [r.get(m) for r in rows]
        if DIRECTION[m] < 0:
            vals = [(-v if v is not None else None) for v in vals]
        ranks[m] = percentile_ranks(vals)
    total_w = sum(weights[m] for m in metrics) or 1.0
    scored = []
    for i, r in enumerate(rows):
        parts = {}
        missing = 0
        for m in metrics:
            if r.get(m) is None:
                missing += 1
                parts[m] = 0.5
            else:
                parts[m] = ranks[m].get(i, 0.5)
        raw = sum(parts[m] * weights[m] for m in metrics) / total_w
        s = round(raw * 100.0, 1)
        flags = []
        if r.get("mom20") is not None and r["mom20"] > 50:
            s = round(s * 0.92, 1)
            flags.append("overheat(mom20>50%)")
            parts["_overheat_penalty"] = 0.92
        if r.get("vol_ratio") is not None and r["vol_ratio"] > 3:
            flags.append("volume spike")
        if r.get("pe_ttm") is not None and r["pe_ttm"] > 80:
            flags.append("high PE")
        if r.get("roe") is not None and r["roe"] < 0:
            flags.append("negative ROE")
        if missing >= 4:
            flags.append("too many missing metrics")
        scored.append({
            "code": r["code"],
            "name": r["name"],
            "score": s,
            "parts": {k: round(v, 2) for k, v in parts.items()},
            "missing": missing,
            "flags": flags,
            "data": {k: r.get(k) for k in FIELDS},
        })
    scored.sort(key=lambda x: -x["score"])
    return scored


def fmt(v, nd=2):
    if v is None:
        return "-"
    return ("%." + str(nd) + "f") % v


def _w(s):
    return sum(2 if ord(ch) > 0x2E7F else 1 for ch in s)


def _pad(s, width, right=False):
    s = str(s)
    gap = max(width - _w(s), 0)
    return (" " * gap + s) if right else (s + " " * gap)


def print_table(scored, top):
    print("%-3s %-8s %s %6s %6s %7s %7s %6s %7s %8s %7s %6s  %s" % (
        "#", "code", _pad("name", 10), "score", "close", "mom20", "mom60", "PE", "ROE", "profitY", "divY", "volR", "flags"))
    for i, s in enumerate(scored[:top], 1):
        d = s["data"]
        print("%-3d %-8s %s %6.1f %6s %7s %7s %6s %7s %8s %7s %6s  %s" % (
            i, s["code"], _pad(s["name"][:8], 10), s["score"], fmt(d["close"]), fmt(d["mom20"], 1), fmt(d["mom60"], 1),
            fmt(d["pe_ttm"], 1), fmt(d["roe"], 1), fmt(d["profit_yoy"], 1), fmt(d["div_yield"], 2),
            fmt(d["vol_ratio"]), ",".join(s["flags"])))


def main():
    ap = argparse.ArgumentParser(description="A-share candidate screener")
    ap.add_argument("--csv", required=True)
    ap.add_argument("--weights", default=None, help="JSON string or path overriding default weights")
    ap.add_argument("--min-amount", type=float, default=None, help="min daily amount in 亿元")
    ap.add_argument("--amount-unit", choices=["auto", "yuan", "yi", "wan"], default="auto",
                    help="unit of amount column: yuan, yi(亿元), wan(万元), or auto")
    ap.add_argument("--max-pe", type=float, default=None)
    ap.add_argument("--max-pb", type=float, default=None)
    ap.add_argument("--min-roe", type=float, default=None)
    ap.add_argument("--min-div", type=float, default=None)
    ap.add_argument("--no-loss", action="store_true")
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    rows = load_rows(args.csv)
    if not rows:
        raise SystemExit("no valid rows")

    amts = [r["amount"] for r in rows if r["amount"] is not None]
    unit = args.amount_unit
    if unit == "auto":
        med = statistics.median(amts) if amts else 0
        if med > 1e7:
            unit = "yuan"
        elif med > 1e4:
            unit = "wan"
        else:
            unit = "yi"
    factor = {"yuan": 1e-8, "wan": 1e-4, "yi": 1.0}[unit]
    for r in rows:
        if r["amount"] is not None:
            r["amount"] = r["amount"] * factor

    weights = dict(DEFAULT_WEIGHTS)
    if args.weights:
        try:
            with open(args.weights, "r", encoding="utf-8") as f:
                custom = json.load(f)
        except (OSError, json.JSONDecodeError):
            custom = json.loads(args.weights)
        weights.update(custom)

    kept, dropped = apply_filters(rows, args)
    if not kept:
        print("all candidates filtered out; dropped:")
        for d in dropped:
            print("  %s %s: %s" % (d["code"], d["name"], "; ".join(d["reasons"])))
        raise SystemExit(1)

    scored_all = score(kept, weights)
    scored, dropped_missing = [], []
    for s in scored_all:
        if s["missing"] >= 4:
            dropped_missing.append({"code": s["code"], "name": s["name"],
                                    "reasons": ["missing %d metrics (>=4)" % s["missing"]]})
        else:
            scored.append(s)
    dropped.extend(dropped_missing)
    if not scored:
        print("no candidate left after missing-value gate; dropped:")
        for d in dropped:
            print("  %s %s: %s" % (d["code"], d["name"], "; ".join(d["reasons"])))
        raise SystemExit(1)

    if args.json:
        json.dump({"weights": weights, "scored": scored, "dropped": dropped}, sys.stdout, ensure_ascii=False, indent=2)
        print()
        return

    print("candidates: %d scored / %d dropped | weights: %s" % (len(scored), len(dropped), json.dumps(weights)))
    print_table(scored, args.top)
    if dropped:
        print("\ndropped:")
        for d in dropped[:20]:
            print("  %s %s: %s" % (d["code"], d["name"], "; ".join(d["reasons"])))


if __name__ == "__main__":
    main()
