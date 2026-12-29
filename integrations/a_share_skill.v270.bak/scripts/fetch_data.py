#!/usr/bin/env python3
"""Multi-source data adapter for a-share-stock-analyst.

Normalizes raw market data from Futu MCP, Eastmoney, Tencent, or Tushare into
standard CSV/JSON files consumed by level_calc.py, fund_flow.py and render_report.py.

Usage:
  python3 fetch_data.py futu --quote quote.json --kline kline.json \
        --capital capital.json --valuation valuation.json --finance finance.json \
        --out-dir ./raw

  python3 fetch_data.py tencent --snap snap.txt --day day.json --fflow fflow.json \
        --out-dir ./raw

  python3 fetch_data.py tushare --daily daily.json --basic daily_basic.json \
        --out-dir ./raw

Outputs (in --out-dir):
  bars.csv        : date,open,high,low,close,volume[,amount]
  flow.csv        : date,main_net,small,medium,large,super_large[,close]
  snapshot.json   : last price, change_pct, name, code, as-of date, source chain
  valuation.json  : pe_ttm, pb, dividend_yield, percentile etc.
  finance.json    : latest financial summary
"""
import argparse
import csv
import json
import os
import re
import sys
from datetime import datetime


def _f(v):
    if v is None:
        return None
    s = str(v).strip().replace(",", "")
    if s in ("", "-", "--", "None", "null", "nan"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _date(v):
    if not v:
        return None
    if isinstance(v, int) and 19000101 <= v <= 29991231:
        s = str(v)
        return "%s-%s-%s" % (s[:4], s[4:6], s[6:])
    s = str(v).strip()[:10].replace("-", "")
    if re.fullmatch(r"\d{8}", s):
        return "%s-%s-%s" % (s[:4], s[4:6], s[6:])
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v).strip()[:10]):
        return str(v).strip()[:10]
    # millisecond / second epoch (Futu uses ms, e.g. 1798128000000)
    n = _f(v)
    if n is not None and n > 1e11:
        try:
            return datetime.fromtimestamp(n / 1000.0).strftime("%Y-%m-%d")
        except (ValueError, OSError):
            pass
    return None


def write_csv(path, headers, rows):
    with open(path, "w", newline="", encoding="utf-8") as fp:
        w = csv.writer(fp)
        w.writerow(headers)
        for r in rows:
            w.writerow([r.get(h, "") for h in headers])


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as fp:
        json.dump(obj, fp, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Futu MCP adapters
# ---------------------------------------------------------------------------

def load_json(path):
    with open(path, encoding="utf-8") as fp:
        return json.load(fp)


def futu_bars(kline_path):
    """Return list of {date, open, high, low, close, volume, amount} from Futu kline JSON.

    Live shape (quote_cur_kline, ktype=2):
      data.kline_list[] = {date:int 20261225, open_price, close_price, high_price,
                           low_price, volume, turnover, turnover_rate, pe,
                           last_close_price, change_rate, ...}
    Older/simplified shapes use time_key + open/high/low/close.
    """
    j = load_json(kline_path)
    data = j.get("data") or j
    klines = data.get("kline_list") or data.get("klines") or data.get("data") or []
    bars = []
    for k in klines:
        if isinstance(k, dict):
            d = k
        else:
            # sometimes returned as comma-separated string
            parts = k.split(",")
            if len(parts) < 6:
                continue
            keys = ["time_key", "open", "close", "high", "low", "volume",
                    "turnover", "pe", "turnover_rate"]
            d = {keys[i]: parts[i] for i in range(min(len(keys), len(parts)))}
        dt = _date(d.get("time_key") or d.get("date"))
        if not dt:
            continue
        o = _f(d.get("open_price")) if d.get("open_price") is not None else _f(d.get("open"))
        h = _f(d.get("high_price")) if d.get("high_price") is not None else _f(d.get("high"))
        l = _f(d.get("low_price")) if d.get("low_price") is not None else _f(d.get("low"))
        c = _f(d.get("close_price")) if d.get("close_price") is not None else _f(d.get("close"))
        if None in (o, h, l, c):
            continue
        vol = _f(d.get("volume"))
        amt = _f(d.get("turnover"))  # Futu turnover is amount in yuan
        bars.append({
            "date": dt, "open": o, "high": h, "low": l, "close": c,
            "volume": vol, "amount": amt,
        })
    bars.sort(key=lambda x: x["date"])
    return bars


def futu_flow(capital_path):
    """Normalize Futu capital flow history to flow.csv rows.

    Live shape (quote_capital_flow_history, period_type=DAY):
      data.flow_list[] = {capital_flow_item_time: ms epoch, main_in_flow,
                          super_in_flow, big_in_flow, mid_in_flow, sml_in_flow,
                          in_flow, acc_main_in_flow, main_deal_ratio}
    All *in_flow are yuan.  main_in_flow = super_in_flow + big_in_flow.
    """
    j = load_json(capital_path)
    data = j.get("data") or j
    items = data.get("flow_list") or data.get("capital_flow_items") or []
    rows = []
    for d in items:
        dt = _date(d.get("time_key") or d.get("date"))
        if not dt and d.get("capital_flow_item_time"):
            try:
                dt = datetime.fromtimestamp(int(d["capital_flow_item_time"]) / 1000.0).strftime("%Y-%m-%d")
            except (ValueError, OSError):
                dt = None
        if not dt:
            continue
        main = _f(d.get("main_in_flow"))
        big = _f(d.get("big_in_flow"))
        sup = _f(d.get("super_in_flow"))
        mid = _f(d.get("mid_in_flow"))
        sml = _f(d.get("sml_in_flow"))
        close = _f(d.get("close_price"))
        rows.append({
            "date": dt,
            "main_net": round(main * 1e-8, 4) if main is not None else None,
            "small": round(sml * 1e-8, 4) if sml is not None else None,
            "medium": round(mid * 1e-8, 4) if mid is not None else None,
            "large": round(big * 1e-8, 4) if big is not None else None,
            "super_large": round(sup * 1e-8, 4) if sup is not None else None,
            "close": close,
        })
    rows.sort(key=lambda x: x["date"])
    return rows


def futu_snapshot(quote_path):
    """Live shape: data.quote_list[] (one per code in code_list)."""
    j = load_json(quote_path)
    data = j.get("data") or j
    lst = data.get("quote_list")
    if isinstance(lst, list) and lst:
        data = lst[0]
    last = _f(data.get("last_price"))
    prev = _f(data.get("prev_close_price"))
    chg = None
    if last is not None and prev:
        chg = round((last / prev - 1) * 100, 2)
    return {
        "name": data.get("sc_name") or data.get("name"),
        "name_en": data.get("name"),
        "code": data.get("code") or data.get("stock_code"),
        "last_price": last,
        "prev_close": prev,
        "open": _f(data.get("open_price")),
        "high": _f(data.get("high_price")),
        "low": _f(data.get("low_price")),
        "change_pct": _f(data.get("change_rate")) if _f(data.get("change_rate")) is not None else chg,
        "volume": _f(data.get("volume")),
        "turnover": _f(data.get("turnover")),
        "turnover_rate": _f(data.get("turnover_rate")),
        "amplitude": _f(data.get("amplitude")),
        "data_date": _date(data.get("data_date")),
        "source": "futu",
    }


def futu_valuation(valuation_path):
    """Live shape (valuation_type=1 => PE):
      data.trend.{current_value, average_value, avg_minus_1_stddev, avg_plus_1_stddev, forward_value}
      data.plate_distribution.{plate_sc_name, plate_average_value, plate_ranking, plate_stock_item_count}
      data.market_distribution.{ranking, average_value, median_value}
    """
    j = load_json(valuation_path)
    data = j.get("data") or j
    tr = data.get("trend") or {}
    pd = data.get("plate_distribution") or {}
    md = data.get("market_distribution") or {}
    return {
        "metric": "PE" if data.get("valuation_type") in (1, None) else str(data.get("valuation_type")),
        "pe_ttm": _f(tr.get("current_value")),
        "pe_average": _f(tr.get("average_value")),
        "pe_forward": _f(tr.get("forward_value")),
        "pe_minus_1std": _f(tr.get("avg_minus_1_stddev")),
        "pe_plus_1std": _f(tr.get("avg_plus_1_stddev")),
        "plate_name": pd.get("plate_sc_name") or pd.get("plate_name"),
        "plate_average": _f(pd.get("plate_average_value")),
        "plate_ranking": pd.get("plate_ranking"),
        "plate_count": pd.get("plate_stock_item_count"),
        "market_ranking": md.get("ranking"),
        "market_average": _f(md.get("average_value")),
        "market_median": _f(md.get("median_value")),
        "last_update": data.get("last_update_time_str"),
        "source": "futu",
    }


def futu_finance(finance_path):
    """Live shape (statement_type=1, financial_type=11 => 累计季报):
      data.report_list[] = {period_text:"2026/Q9", fiscal_year, date_time,
                            item_list:[{display_name, data, yoy, qoq}]}
    Picks the first (latest) report and its headline income items.
    """
    j = load_json(finance_path)
    data = j.get("data") or j
    lst = data.get("report_list") or []
    if not lst:
        return {}
    r0 = lst[0]
    items = {it.get("display_name"): it for it in (r0.get("item_list") or [])}

    def pick(name):
        it = items.get(name)
        if not it:
            return None, None
        return _f(it.get("data")), _f(it.get("yoy"))

    rev, rev_yoy = pick("Total Operating Revenue")
    np_, np_yoy = pick("Net Profit of Parent Company Owners")
    eps, _ = pick("Basic EPS")

    def r4(v):
        return round(v, 4) if v is not None else None

    return {
        "report_period": r0.get("period_text"),
        "fiscal_year": r0.get("fiscal_year"),
        "report_type": "累计季报",
        "revenue": r4(rev),
        "revenue_yoy_pct": r4(rev_yoy),
        "net_profit_parent": r4(np_),
        "net_profit_parent_yoy_pct": r4(np_yoy),
        "eps": r4(eps),
        "source": "futu",
    }


# ---------------------------------------------------------------------------
# Tencent adapters
# ---------------------------------------------------------------------------

def tencent_day(day_path):
    """Tencent day line JSON.

    Real shape (web.ifzq.gtimg.cn/appstock/app/fqkline/get):
      {code: 0, data: {"sh601857": {"qfqday": [[date, open, close, high, low, vol], ...], ...}}}
    Row order is [date, open, CLOSE, high, low, volume] -- close comes before high/low.
    Also tolerates the flat shape {data: {"2026-12-24": [open,close,high,low,vol]}}.
    """
    j = load_json(day_path)
    data = j.get("data") or {}
    bars = []
    rows_out = []
    if isinstance(data, dict) and any(isinstance(v, dict) for v in data.values()):
        # nested: data -> code -> {qfqday|day|...}
        for node in data.values():
            if not isinstance(node, dict):
                continue
            rows = node.get("qfqday") or node.get("day") or node.get("kline") or []
            for r in rows:
                if isinstance(r, (list, tuple)) and len(r) >= 5:
                    rows_out.append(r)
    else:
        for dt_raw, arr in data.items():
            if isinstance(arr, (list, tuple)) and len(arr) >= 5:
                rows_out.append([dt_raw] + list(arr))
    for r in rows_out:
        dt = _date(r[0])
        if not dt:
            continue
        # Tencent order: open, close, high, low, volume
        o, c, h, l = [_f(x) for x in r[1:5]]
        v = _f(r[5]) if len(r) > 5 else None
        if None in (o, c, h, l):
            continue
        bars.append({"date": dt, "open": o, "high": h, "low": l, "close": c, "volume": v, "amount": None})
    bars.sort(key=lambda x: x["date"])
    return bars


def tencent_snap(snap_path, code=None):
    """Parse Tencent snapshot text, e.g. v_sz002065="1~东华软件~...".

    snap.txt may contain several v_<market><code>="..." blocks (one per stock / index).
    If `code` is given (e.g. "601857"), pick the matching block; else take the first.
    """
    text = open(snap_path, encoding="utf-8", errors="ignore").read()
    blocks = re.findall(r'v_([a-z]+)(\d+)="([^"]+)"', text)
    if not blocks:
        return {"source": "tencent", "error": "snapshot parse failed"}
    picked = None
    if code:
        c = str(code).strip().lower()
        for mk, cd, body in blocks:
            if cd == c:
                picked = (mk, cd, body)
                break
    if picked is None:
        picked = blocks[0]
    mk, cd, body = picked
    parts = body.split("~")
    # Tencent fields index (verified on v_sh601857):
    # 0=market flag, 1=name, 2=code, 3=last, 4=prev_close, 5=open, 6=volume(手),
    # 30=timestamp, 31=change, 32=change_pct, 33=high, 34=low
    def at(idx):
        return _f(parts[idx]) if idx < len(parts) else None
    return {
        "name": parts[1] if len(parts) > 1 else None,
        "code": parts[2] if len(parts) > 2 else None,
        "last_price": at(3),
        "prev_close": at(4),
        "change_pct": at(32),
        "high": at(33),
        "low": at(34),
        "source": "tencent",
    }


def tencent_flow(fflow_path):
    """Eastmoney fflow JSON via tencent step (same as fund_flow.py loader)."""
    j = load_json(fflow_path)
    klines = ((j.get("data") or {}).get("klines") or [])
    rows = []
    for line in klines:
        p = line.split(",")
        if len(p) < 6:
            continue
        date = p[0].strip()
        vals = [_f(x) for x in p[1:6]]
        d = {"date": date}
        for t, v in zip(("main_net", "small", "medium", "large", "super_large"), vals):
            d[t] = round(v * 1e-8, 4) if v is not None else None
        d["close"] = _f(p[11]) if len(p) > 11 else None
        rows.append(d)
    rows.sort(key=lambda x: x["date"])
    return rows


def eastmoney_ulist_flow(ulist_path):
    """Eastmoney push2 ulist.np snapshot -> one flow row (today only).

    URL: https://push2.eastmoney.com/api/qt/ulist.np/get?secids=1.601857&fields=f12,f14,f2,f3,f62,f184,f66,f69,f72,f75,f78,f81,f84,f87
    data.diff[] fields: f62 main net (元), f66 super large, f72 large, f78 medium, f84 small
    (f62 == f66 + f72, verified). Values in yuan -> convert to 亿 like fflow.
    This is the fallback when push2his fflow/daykline is rate-limited (empty reply).
    """
    j = load_json(ulist_path)
    diff = ((j.get("data") or {}).get("diff") or [])
    if isinstance(diff, dict):  # some endpoints return dict keyed by seq
        diff = list(diff.values())
    rows = []
    for r in diff:
        if not isinstance(r, dict):
            continue
        main = _f(r.get("f62")); sup = _f(r.get("f66")); lg = _f(r.get("f72"))
        mid = _f(r.get("f78")); sml = _f(r.get("f84"))
        if main is None:
            continue
        rows.append({
            "date": "",  # filled by caller with trade date; snapshot has no date field
            "main_net": round(main * 1e-8, 4),
            "small": round(sml * 1e-8, 4) if sml is not None else None,
            "medium": round(mid * 1e-8, 4) if mid is not None else None,
            "large": round(lg * 1e-8, 4) if lg is not None else None,
            "super_large": round(sup * 1e-8, 4) if sup is not None else None,
            "close": round(_f(r.get("f2")) / 100.0, 2) if r.get("f2") is not None else None,
        })
    return rows


# ---------------------------------------------------------------------------
# Tushare adapters
# ---------------------------------------------------------------------------

def tushare_daily(daily_path):
    j = load_json(daily_path)
    da = j.get("data") or {}
    fields = da.get("fields") or []
    items = da.get("items") or []
    bars = []
    idx = {k: i for i, k in enumerate(fields)}
    for it in items:
        dt = _date(it[idx.get("trade_date")]) if "trade_date" in idx else None
        if not dt:
            continue
        o = _f(it[idx.get("open")]) if "open" in idx else None
        h = _f(it[idx.get("high")]) if "high" in idx else None
        l = _f(it[idx.get("low")]) if "low" in idx else None
        c = _f(it[idx.get("close")]) if "close" in idx else None
        v = _f(it[idx.get("vol")]) if "vol" in idx else None
        amt = _f(it[idx.get("amount")]) if "amount" in idx else None
        if None in (o, h, l, c):
            continue
        bars.append({"date": dt, "open": o, "high": h, "low": l, "close": c, "volume": v, "amount": amt})
    bars.sort(key=lambda x: x["date"])
    return bars


def tushare_basic(basic_path):
    j = load_json(basic_path)
    da = j.get("data") or {}
    fields = da.get("fields") or []
    items = da.get("items") or []
    if not items:
        return {}
    idx = {k: i for i, k in enumerate(fields)}
    it = items[0]
    return {
        "pe_ttm": _f(it[idx.get("pe_ttm")]) if "pe_ttm" in idx else None,
        "pe": _f(it[idx.get("pe")]) if "pe" in idx else None,
        "pb": _f(it[idx.get("pb")]) if "pb" in idx else None,
        "dividend_yield": _f(it[idx.get("dv_ratio")]) if "dv_ratio" in idx else None,
        "turnover_rate": _f(it[idx.get("turnover_rate")]) if "turnover_rate" in idx else None,
        "source": "tushare",
    }


# ---------------------------------------------------------------------------
# Eastmoney datacenter adapters
# ---------------------------------------------------------------------------

def eastmoney_valueanalysis(path):
    """RPT_VALUEANALYSIS_DET JSON with PE_TTM, PB_MRQ, TRADE_DATE."""
    j = load_json(path)
    res = (j.get("result") or {}).get("data") or []
    if not res:
        return {}
    d = res[0]
    return {
        "pe_ttm": _f(d.get("PE_TTM")),
        "pb": _f(d.get("PB_MRQ")),
        "trade_date": _date(d.get("TRADE_DATE")),
        "source": "eastmoney",
    }


def eastmoney_finance(path):
    j = load_json(path)
    res = (j.get("result") or {}).get("data") or []
    if not res:
        return {}
    d = res[0]
    return {
        "report_period": d.get("REPORT_DATE"),
        "revenue": _f(d.get("TOTAL_OPERATE_INCOME")),
        "net_profit_parent": _f(d.get("NETPROFIT")),
        "source": "eastmoney",
    }


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_futu(args):
    bars = futu_bars(args.kline)
    flow = futu_flow(args.capital)
    snap = futu_snapshot(args.quote)
    val = futu_valuation(args.valuation) if args.valuation else {}
    fin = futu_finance(args.finance) if args.finance else {}
    write_outputs(args.out_dir, bars, flow, snap, val, fin)


def cmd_tencent(args):
    bars = tencent_day(args.day)
    if args.code:
        snap = tencent_snap(args.snap, args.code) if args.snap else {"source": "tencent"}
    else:
        snap = tencent_snap(args.snap) if args.snap else {"source": "tencent"}
    flow = []
    if args.fflow:
        flow = tencent_flow(args.fflow)
    elif args.ulist:
        flow = eastmoney_ulist_flow(args.ulist)
        # snapshot has no date: fill with the last bar's date (trade date)
        if bars:
            for row in flow:
                row["date"] = bars[-1]["date"]
    write_outputs(args.out_dir, bars, flow, snap, {}, {})


def cmd_tushare(args):
    bars = tushare_daily(args.daily)
    snap = {"source": "tushare"}
    val = tushare_basic(args.basic) if args.basic else {}
    write_outputs(args.out_dir, bars, [], snap, val, {})


def write_outputs(out_dir, bars, flow, snap, val, fin):
    os.makedirs(out_dir, exist_ok=True)
    write_csv(os.path.join(out_dir, "bars.csv"),
              ["date", "open", "high", "low", "close", "volume", "amount"],
              bars)
    if flow:
        write_csv(os.path.join(out_dir, "flow.csv"),
                  ["date", "main_net", "small", "medium", "large", "super_large", "close"],
                  flow)
    else:
        open(os.path.join(out_dir, "flow.csv"), "w").close()
    snap["bars_count"] = len(bars)
    snap["flow_count"] = len(flow)
    write_json(os.path.join(out_dir, "snapshot.json"), snap)
    write_json(os.path.join(out_dir, "valuation.json"), val)
    write_json(os.path.join(out_dir, "finance.json"), fin)
    print("wrote to", out_dir)
    print("  bars:", len(bars), "flow:", len(flow))


def main():
    ap = argparse.ArgumentParser(description="Multi-source data adapter")
    sub = ap.add_subparsers(dest="source", required=True)

    p = sub.add_parser("futu", help="Futu MCP raw JSON files")
    p.add_argument("--quote", required=True, help="quote_stock_quote JSON")
    p.add_argument("--kline", required=True, help="quote_cur_kline JSON")
    p.add_argument("--capital", required=True, help="quote_capital_flow_history JSON")
    p.add_argument("--valuation", help="quote_valuation_detail JSON")
    p.add_argument("--finance", help="quote_financials_statements JSON")
    p.add_argument("--out-dir", default="./raw", help="output directory")

    p = sub.add_parser("tencent", help="Tencent + Eastmoney raw files")
    p.add_argument("--snap", help="Tencent snapshot .txt (may contain several v_xxx blocks)")
    p.add_argument("--day", required=True, help="Tencent day line JSON")
    p.add_argument("--fflow", help="Eastmoney fflow/daykline JSON (history, rate-limited)")
    p.add_argument("--ulist", help="Eastmoney ulist.np snapshot JSON (today only, fallback when fflow is limited)")
    p.add_argument("--code", help="6-digit code; pick the matching v_<market><code> block in snap")
    p.add_argument("--out-dir", default="./raw", help="output directory")

    p = sub.add_parser("tushare", help="Tushare raw JSON files")
    p.add_argument("--daily", required=True, help="daily API JSON")
    p.add_argument("--basic", help="daily_basic API JSON")
    p.add_argument("--out-dir", default="./raw", help="output directory")

    args = ap.parse_args()
    if args.source == "futu":
        cmd_futu(args)
    elif args.source == "tencent":
        cmd_tencent(args)
    elif args.source == "tushare":
        cmd_tushare(args)


if __name__ == "__main__":
    main()
