#!/usr/bin/env python3
"""Market gate score (0-100) for A-share timing discipline. Stdlib only.

Rules (mirrors references/technical-levels.md section 9):
  position 30: both SH & CSI300 above MA20 -> 30; one above MA20 -> 20;
               both above MA60 -> 10; else 0
  volume   25: amount >= 15000亿 -> 25; 10000-15000亿 -> 15; else 5
  breadth  25: limit_up > 80 and limit_down < 10 -> 25;
               limit_up >= 40 and limit_down <= 20 -> 15; else 5
  style    20: same -> 20; single -> 10; selloff -> 0
  verdict: >=65 attack, 35-64 range, <35 defense (veto). Any missing input -> veto.

Note: amount thresholds are full-day. For intraday snapshots the volume score will read
low; label the result as intraday and recompute after the close.

Usage:
  python3 market_score.py --sh-close 3600 --sh-ma20 3620 --sh-ma60 3580 \
      --hs300-close 3956 --hs300-ma20 3980 --hs300-ma60 3900 \
      --amount 13600 --limit-up 92 --limit-down 3 --style same
  python3 market_score.py --json-file market.json
  python3 market_score.py --json '{"sh_close":3600,...}'
"""
import argparse
import json
import sys

REQUIRED = ["sh_close", "sh_ma20", "sh_ma60", "hs300_close", "hs300_ma20", "hs300_ma60",
            "amount_yi", "limit_up", "limit_down", "style"]
STYLE_MAP = {"same": 20, "single": 10, "selloff": 0}
STYLE_CN = {"same": "成长与权重同涨", "single": "单边/分化（仅权重或仅小盘涨）", "selloff": "普跌"}


def score(d):
    missing = [k for k in REQUIRED if d.get(k) is None or d.get(k) == ""]
    if missing:
        return {
            "score": None, "verdict": "数据缺失", "veto": True,
            "veto_reason": "缺少基准数据: %s" % ", ".join(missing),
            "parts": {}, "missing": missing,
        }
    try:
        sh_c, sh20, sh60 = float(d["sh_close"]), float(d["sh_ma20"]), float(d["sh_ma60"])
        hs_c, hs20, hs60 = float(d["hs300_close"]), float(d["hs300_ma20"]), float(d["hs300_ma60"])
        amount = float(d["amount_yi"])
        lu, ld = int(d["limit_up"]), int(d["limit_down"])
    except (TypeError, ValueError):
        return {"score": None, "verdict": "数据缺失", "veto": True,
                "veto_reason": "输入无法解析为数字", "parts": {}, "missing": []}
    style = str(d["style"]).strip().lower()
    if style not in STYLE_MAP:
        return {"score": None, "verdict": "数据缺失", "veto": True,
                "veto_reason": "style 需为 same/single/selloff", "parts": {}, "missing": []}

    above20 = [sh_c > sh20, hs_c > hs20]
    above60 = [sh_c > sh60, hs_c > hs60]
    if all(above20):
        pos, pos_note = 30, "上证与沪深300 均在 MA20 上方"
    elif any(above20):
        pos, pos_note = 20, "仅一个指数在 MA20 上方"
    elif all(above60):
        pos, pos_note = 10, "均在 MA20 下方、MA60 上方"
    else:
        pos, pos_note = 0, "跌破 MA60"

    if amount >= 15000:
        vol, vol_note = 25, "成交额 >= 1.5 万亿"
    elif amount >= 10000:
        vol, vol_note = 15, "成交额 1.0-1.5 万亿"
    else:
        vol, vol_note = 5, "成交额 < 1.0 万亿"

    if lu > 80 and ld < 10:
        brd, brd_note = 25, "涨停 >80 且跌停 <10"
    elif lu >= 40 and ld <= 20:
        brd, brd_note = 15, "涨停 40-80 或跌停 10-20"
    else:
        brd, brd_note = 5, "涨停 <40 或跌停 >20"

    sty = STYLE_MAP[style]
    total = pos + vol + brd + sty
    if total >= 65:
        verdict = "进攻"
    elif total >= 35:
        verdict = "震荡"
    else:
        verdict = "防守"
    veto = total < 35
    return {
        "score": total,
        "verdict": verdict,
        "veto": veto,
        "veto_reason": "状态分 <35，触发做多否决；入场区改称观察区，不给仓位" if veto else "",
        "parts": {
            "position": {"score": pos, "max": 30, "note": pos_note},
            "volume": {"score": vol, "max": 25, "note": vol_note},
            "breadth": {"score": brd, "max": 25, "note": brd_note},
            "style": {"score": sty, "max": 20, "note": STYLE_CN[style]},
        },
        "inputs": {"sh_close": sh_c, "sh_ma20": sh20, "sh_ma60": sh60,
                   "hs300_close": hs_c, "hs300_ma20": hs20, "hs300_ma60": hs60,
                   "amount_yi": amount, "limit_up": lu, "limit_down": ld, "style": style},
        "missing": [],
    }


def main():
    ap = argparse.ArgumentParser(description="A-share market gate score")
    ap.add_argument("--json-file", default=None)
    ap.add_argument("--json", dest="json_text", default=None)
    ap.add_argument("--sh-close", type=float, default=None)
    ap.add_argument("--sh-ma20", type=float, default=None)
    ap.add_argument("--sh-ma60", type=float, default=None)
    ap.add_argument("--hs300-close", type=float, default=None)
    ap.add_argument("--hs300-ma20", type=float, default=None)
    ap.add_argument("--hs300-ma60", type=float, default=None)
    ap.add_argument("--amount", type=float, default=None, help="两市成交额，亿元")
    ap.add_argument("--limit-up", type=int, default=None)
    ap.add_argument("--limit-down", type=int, default=None)
    ap.add_argument("--style", choices=["same", "single", "selloff"], default=None)
    ap.add_argument("--strict", action="store_true", help="exit 2 when veto triggered")
    args = ap.parse_args()

    data = {}
    if args.json_file:
        with open(args.json_file, "r", encoding="utf-8") as f:
            data.update(json.load(f))
    if args.json_text:
        data.update(json.loads(args.json_text))
    cli = {
        "sh_close": args.sh_close, "sh_ma20": args.sh_ma20, "sh_ma60": args.sh_ma60,
        "hs300_close": args.hs300_close, "hs300_ma20": args.hs300_ma20, "hs300_ma60": args.hs300_ma60,
        "amount_yi": args.amount, "limit_up": args.limit_up, "limit_down": args.limit_down,
        "style": args.style,
    }
    for k, v in cli.items():
        if v is not None:
            data[k] = v

    out = score(data)
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    print()
    if args.strict and out.get("veto"):
        sys.exit(2)


if __name__ == "__main__":
    main()
