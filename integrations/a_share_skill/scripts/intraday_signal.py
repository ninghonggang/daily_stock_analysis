#!/usr/bin/env python3
"""可复算的盘中「类积/类突」异动检测器（v2.8.1，纯标准库）。

输入仅为 L1 富途 MCP 已落盘的原始 JSON：
  - quote_rt_data: 分钟分时 OHLCV（data.section_list[].point_list[]）
  - quote_capital_flow: 分钟资金分档累计净额（data.flow_list[]）

输出遵循 ToolResult 契约，证据等级 C；只作盘中复核提示，
不改变 action_prob.py 的三态动作概率。明确不是同花顺原生积/突信号。

CLI:
  python3 scripts/intraday_signal.py --rt rt.json --flow flow.json --code SZ.002065 [--out signal.json]
"""
import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agent_runtime import ToolResult  # noqa: E402

TZ = datetime.timezone(datetime.timedelta(hours=8))

# 公开、固定、可复算的判定参数（非同花顺官方阈值）
PARAMS = {
    "ji_window_start": "09:30",
    "ji_window_end": "10:30",
    "ji_flow_streak": 3,
    "ji_lookback_min": 30,
    "ji_max_price_gain_pct": 0.5,
    "ji_max_range_pct": 1.5,
    "tu_base_min": 15,
    "tu_base_max_range_pct": 1.0,
    "tu_vol_mult": 2.0,
    "tu_flow_streak": 3,
    "flow_field": "big_in_flow + super_in_flow (一阶差分得到分钟主力净增量)",
}

METHOD_NOTE = (
    "自研近似口径，非同花顺原生积/突信号；"
    "富途资金字段为累计净额（可双向变动），分钟增量由一阶差分得到；"
    "证据等级 C，不计入动作概率赋权。"
)


def _load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            obj = json.load(f)
    except Exception as exc:
        return None, "无法解析 %s: %s" % (path, exc)
    # 兼容宿主 tool-results 的 {"content": "<json string>"} 包装
    if isinstance(obj, dict) and "content" in obj and isinstance(obj["content"], str):
        try:
            obj = json.loads(obj["content"])
        except Exception as exc:
            return None, "无法解析 content 包装: %s" % exc
    return obj, ""


def _hhmm(ms):
    return datetime.datetime.fromtimestamp(ms / 1000.0, tz=TZ).strftime("%H:%M")


def _fnum(x):
    try:
        v = float(x)
        return v if v == v and abs(v) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _parse_rt(obj, code):
    if not isinstance(obj, dict) or obj.get("ret_code") != 0:
        return None, "quote_rt_data 返回非成功"
    sections = ((obj.get("data") or {}).get("section_list")) or []
    matched = [s for s in sections if isinstance(s, dict) and s.get("code") == code]
    if not matched:
        return None, "quote_rt_data 未找到代码 %s" % code
    # 富途盘中常把上午/下午拆成多个 section，须全部合并按时间去重，不得只取首段
    by_time = {}
    last_close = None
    name = ""
    for sec in matched:
        if not name:
            name = sec.get("sc_name") or sec.get("name") or ""
        if last_close is None:
            last_close = _fnum(sec.get("last_close"))
        for p in (sec.get("point_list") or []):
            if not isinstance(p, dict):
                continue
            t = p.get("time")
            price = _fnum(p.get("cur_price"))
            if not isinstance(t, int) or price is None:
                continue
            row = {
                "time": t,
                "hhmm": _hhmm(t),
                "price": price,
                "open": _fnum(p.get("open")),
                "high": _fnum(p.get("high")) if _fnum(p.get("high")) is not None else price,
                "low": _fnum(p.get("low")) if _fnum(p.get("low")) is not None else price,
                "volume": _fnum(p.get("volume")) or 0.0,
                "turnover": _fnum(p.get("turnover")) or 0.0,
            }
            by_time[t] = row
    rows = [by_time[k] for k in sorted(by_time)]
    if len(rows) < 20:
        return None, "有效分钟分时不足 20 根（%d）" % len(rows)
    return {"name": name, "last_close": last_close, "rows": rows}, ""


def _parse_flow(obj):
    if not isinstance(obj, dict) or obj.get("ret_code") != 0:
        return None, "quote_capital_flow 返回非成功"
    fl = ((obj.get("data") or {}).get("flow_list")) or []
    by_time = {}
    for r in fl:
        if not isinstance(r, dict):
            continue
        t = r.get("capital_flow_item_time")
        if not isinstance(t, int):
            continue
        big = _fnum(r.get("big_in_flow"))
        sup = _fnum(r.get("super_in_flow"))
        if big is None or sup is None:
            continue
        by_time[t] = {
            "time": t,
            "hhmm": _hhmm(t),
            "main_cum": big + sup,
            "in_cum": _fnum(r.get("in_flow")) or 0.0,
        }
    rows = [by_time[k] for k in sorted(by_time)]
    if len(rows) < 20:
        return None, "有效分钟资金流不足 20 根（%d）" % len(rows)
    return rows, ""


def _align(rt_rows, flow_rows):
    flow_map = {r["time"]: r for r in flow_rows}
    aligned = []
    prev_cum = None
    monotonic = True
    for i, r in enumerate(rt_rows):
        f = flow_map.get(r["time"])
        if f is None:
            # 以最近的前一根资金累计值对齐，不合成资金增量
            earlier = [x for x in flow_rows if x["time"] <= r["time"]]
            f = earlier[-1] if earlier else None
        cum = f["main_cum"] if f else None
        delta = None
        if cum is not None and prev_cum is not None:
            delta = cum - prev_cum
            if delta < -1e-6:
                monotonic = False
        if cum is not None:
            prev_cum = cum
        aligned.append(dict(r, main_cum=cum, main_delta=delta))
    return aligned, monotonic


def _positive_streak(rows, idx, n):
    if idx < n - 1:
        return 0
    for j in range(idx - n + 1, idx + 1):
        d = rows[j].get("main_delta")
        if d is None or d <= 0:
            return 0
    return n


def _detect_ji(rows):
    lo, hi = PARAMS["ji_window_start"], PARAMS["ji_window_end"]
    lb = PARAMS["ji_lookback_min"]
    streak_n = PARAMS["ji_flow_streak"]
    hits = []
    for i in range(lb - 1, len(rows)):
        cur = rows[i]
        if not (lo <= cur["hhmm"] < hi):
            continue
        win = rows[i - lb + 1:i + 1]
        prices = [x["price"] for x in win]
        base = prices[0]
        gain_pct = (cur["price"] - base) / base * 100.0 if base else 0.0
        range_pct = (max(prices) - min(prices)) / base * 100.0 if base else 0.0
        st = _positive_streak(rows, i, streak_n)
        cum_delta = sum(x["main_delta"] for x in win if x["main_delta"] is not None)
        if (st >= streak_n and cum_delta > 0
                and gain_pct <= PARAMS["ji_max_price_gain_pct"]
                and range_pct <= PARAMS["ji_max_range_pct"]):
            hits.append({
                "time": cur["hhmm"],
                "price": cur["price"],
                "gain_pct_30m": round(gain_pct, 3),
                "range_pct_30m": round(range_pct, 3),
                "flow_streak_min": st,
                "main_delta_30m_yi": round(cum_delta / 1e8, 4),
            })
    latest = hits[-1] if hits else None
    return {
        "triggered": bool(hits),
        "count": len(hits),
        "latest": latest,
        "reading": (
            "类积触发于 %s：30 分钟涨幅 %+.2f%%、振幅 %.2f%%，主力连续 %d 分钟净流入、累计 %+.4f 亿"
            % (latest["time"], latest["gain_pct_30m"], latest["range_pct_30m"],
               latest["flow_streak_min"], latest["main_delta_30m_yi"])
            if latest else "未触发类积（9:30-10:30 内无资金持续流入与价格背离组合）"
        ),
    }


def _detect_tu(rows):
    base_n = PARAMS["tu_base_min"]
    vol_mult = PARAMS["tu_vol_mult"]
    streak_n = PARAMS["tu_flow_streak"]
    hits = []
    for i in range(base_n, len(rows)):
        cur = rows[i]
        base = rows[i - base_n:i]
        base_prices = [x["price"] for x in base]
        base_hi = max(base_prices)
        base_lo = min(base_prices)
        amp = (base_hi - base_lo) / base_lo * 100.0 if base_lo else 0.0
        base_vols = [x["volume"] for x in base]
        avg_vol = sum(base_vols) / float(base_n)
        prior_high = max(x["high"] for x in rows[:i])
        vol_ratio = cur["volume"] / avg_vol if avg_vol > 0 else 0.0
        st = _positive_streak(rows, i, streak_n)
        cum3 = sum(x["main_delta"] for x in rows[i - 2:i + 1] if x["main_delta"] is not None)
        if (amp <= PARAMS["tu_base_max_range_pct"]
                and vol_ratio >= vol_mult
                and cur["high"] > prior_high
                and st >= streak_n and cum3 > 0):
            hits.append({
                "time": cur["hhmm"],
                "price": cur["price"],
                "break_high": round(prior_high, 3),
                "base_range_pct": round(amp, 3),
                "vol_ratio": round(vol_ratio, 2),
                "flow_streak_min": st,
                "main_delta_3m_yi": round(cum3 / 1e8, 4),
            })
    latest = hits[-1] if hits else None
    return {
        "triggered": bool(hits),
        "count": len(hits),
        "latest": latest,
        "reading": (
            "类突触发于 %s：突破前高 %.3f，盘整 %d 分钟振幅 %.2f%%，分钟量比 %.2f，主力连续 %d 分钟净流入"
            % (latest["time"], latest["break_high"], base_n, latest["base_range_pct"],
               latest["vol_ratio"], latest["flow_streak_min"])
            if latest else "未触发类突（无 ≥15 分钟盘整后放量破日内高点且主力连续净流入）"
        ),
    }


def compute(rt_obj, flow_obj, code):
    rt, err = _parse_rt(rt_obj, code)
    if err:
        return ToolResult.failure("INVALID_ARGUMENT", err, source="L1_MCP:quote_rt_data")
    flow_rows, err = _parse_flow(flow_obj)
    if err:
        return ToolResult.failure("INVALID_ARGUMENT", err, source="L1_MCP:quote_capital_flow")
    rows, _nonmono = _align(rt["rows"], flow_rows)
    monotonic = _nonmono  # 累计净额可双向变动，仅作审计标记
    ji = _detect_ji(rows)
    tu = _detect_tu(rows)
    signals = []
    if ji["triggered"]:
        signals.append({"kind": "ji_like", **ji["latest"]})
    if tu["triggered"]:
        signals.append({"kind": "tu_like", **tu["latest"]})
    last = rows[-1]
    closed = last["hhmm"] >= "15:00"
    phase_label = "收盘" if closed else "盘中（未收盘）"
    data = {
        "code": code,
        "name": rt["name"],
        "as_of": "%s %s %s" % (datetime.datetime.now(tz=TZ).strftime("%Y-%m-%d"), last["hhmm"], phase_label),
        "intraday": not closed,
        "params": PARAMS,
        "candle_count": len(rows),
        "flow_count": len(flow_rows),
        "flow_monotonic": monotonic,
        "last_price": last["price"],
        "last_hhmm": last["hhmm"],
        "ji_like": ji,
        "tu_like": tu,
        "signals": signals,
        "evidence_level": "C",
        "affects_action_probs": False,
        "method_note": METHOD_NOTE.replace("证据等级 C", ("已收盘，证据等级 C" if closed else "盘中未收盘，证据等级 C")),
        "data_limits": [],
    }
    return ToolResult(
        ok=True,
        data=data,
        source="L1_MCP:quote_rt_data+quote_capital_flow",
        source_tier="L1_MCP",
        period="当日分时（%s–%s）" % (rows[0]["hhmm"], last["hhmm"]),
        unit="价格:元; 资金:元; 量:股",
        message="; ".join([ji["reading"], tu["reading"]]),
    )


def main():
    ap = argparse.ArgumentParser(description="可复算的盘中类积/类突异动检测器")
    ap.add_argument("--rt", required=True, help="quote_rt_data 原始 JSON")
    ap.add_argument("--flow", required=True, help="quote_capital_flow 原始 JSON")
    ap.add_argument("--code", required=True, help="股票代码，如 SZ.002065")
    ap.add_argument("--out", help="输出 JSON 文件路径")
    args = ap.parse_args()

    rt, err = _load_json(args.rt)
    if err:
        res = ToolResult.failure("INVALID_ARGUMENT", err, source="L1_MCP:quote_rt_data")
    else:
        flow, err = _load_json(args.flow)
        if err:
            res = ToolResult.failure("INVALID_ARGUMENT", err, source="L1_MCP:quote_capital_flow")
        else:
            res = compute(rt, flow, args.code)
    out = res.to_dict()
    text = json.dumps(out, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    if not res.ok:
        print("FAIL [%s] %s" % (res.error_code, res.message))
        return 2
    d = out["data"]
    print("OK %s %s %s | bars=%d flow=%d monotonic=%s | %s | %s"
          % (d["code"], d["name"], d["as_of"], d["candle_count"], d["flow_count"],
             d["flow_monotonic"], d["ji_like"]["reading"], d["tu_like"]["reading"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
