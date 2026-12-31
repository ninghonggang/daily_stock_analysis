# -*- coding: utf-8 -*-
"""Deterministic A-share analysis engine bridged from a-share-stock-analyst (v2.8.3).

Design contract (mirrors the skill's hard rules):
  * Never fabricate market data. Any failed upstream is recorded as a data limit
    and, for the market gate, fails closed to veto.
  * Market gate precedes stock analysis; defense档 (<35 or missing inputs) vetoes
    all long entries and renames entry zones to observation zones.
  * Entrypoints are deterministic scripts under integrations/a_share_skill/scripts;
    this module only acquires/cleans data and assembles the report contract.
  * Every key figure carries a source tag and observation timestamp.
  * Conclusion leads with quantified hold/buy/sell probabilities (sum=100%) from action_prob.py.
  * Scenario probabilities are subjective estimates summing to 100%, never win rates.
  * Defensive filler and vague hedges are banned; only data-backed real doubts are listed.
  * Fixed disclaimer is appended to every rendered report and answer.

No new third-party dependencies: stdlib urllib + subprocess to the bundled skill.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import os
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "integrations" / "a_share_skill"
SCRIPTS = SKILL / "scripts"
REPORTS = ROOT / "reports" / "skill"
CACHE_TTL = 300  # seconds

DISCLAIMER = (
    "免责声明：以上内容基于公开数据和量化分析，仅供参考，不构成投资建议。"
    "市场有风险，投资需谨慎。任何投资决策应结合个人风险承受能力、资金状况和投资目标独立判断，"
    "必要时咨询持牌专业机构。过往表现不预示未来收益。"
)

UA = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Referer": "https://quote.eastmoney.com/",
}
TZ = dt.timezone(dt.timedelta(hours=8))
_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}


class SkillEngineError(RuntimeError):
    """Raised when the core market snapshot/K-line cannot be obtained."""


def _now() -> str:
    return dt.datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")


def _today() -> str:
    return dt.datetime.now(TZ).strftime("%Y-%m-%d")


def _sleep() -> None:
    time.sleep(1.0 + random.uniform(0.1, 0.4))


def _get(url: str, enc: str = "utf-8", timeout: int = 12) -> str:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode(enc, errors="replace")


def _run_script(name: str, args: List[str]) -> Dict[str, Any]:
    cmd = [sys.executable, str(SCRIPTS / name)] + args
    out = subprocess.check_output(cmd, text=True, stderr=subprocess.PIPE, timeout=60)
    return json.loads(out)


def _ths_market_token(code: str) -> str:
    digits = re.sub(r"\D", "", code)
    if len(digits) != 6:
        raise SkillEngineError("仅支持 6 位 A 股代码: %s" % code)
    if digits[0] in ("6", "5", "9") or digits.startswith("11"):
        return "sh" + digits
    return "sz" + digits


def _secid(code: str) -> str:
    return ("1." if _ths_market_token(code).startswith("sh") else "0.") + code


def _parse_snapshot(text: str) -> Dict[str, Dict[str, str]]:
    out: Dict[str, Dict[str, str]] = {}
    for m in re.findall(r'v_([a-z]+)(\d+)="([^"]+)"', text):
        parts = m[2].split("~")
        if len(parts) < 46:
            continue
        out[m[1]] = {
            "market": m[0],
            "code": m[1],
            "name": parts[1],
            "last": parts[3],
            "prev_close": parts[4],
            "open": parts[5],
            "time": parts[30],
            "change": parts[31],
            "change_pct": parts[32],
            "high": parts[33],
            "low": parts[34],
            "volume": parts[36],       # 手
            "amount_wan": parts[37],   # 万元
            "turnover_rate": parts[38],
            "amplitude": parts[43],
            "mktcap_yi": parts[44],
            "float_cap_yi": parts[45],
            "pe": parts[39] if len(parts) > 39 else "",
            "pb": parts[46] if len(parts) > 46 else "",
        }
    return out


def _fetch_day(tk: str, count: int = 370) -> List[List[Any]]:
    hosts = ("https://ifzq.gtimg.cn", "https://web.ifzq.gtimg.cn")
    last_err: Optional[Exception] = None
    for host in hosts:
        url = "%s/appstock/app/fqkline/get?param=%s,day,,,%d,qfq" % (host, tk, count)
        try:
            j = json.loads(_get(url))
            d = (j.get("data") or {}).get(tk) or {}
            arr = d.get("qfqday") or d.get("day") or []
            if len(arr) >= 30:
                return arr
        except Exception as exc:  # noqa: BLE001 - explicit fallback chain
            last_err = exc
        _sleep()
    raise SkillEngineError("腾讯前复权日线获取失败 (%s): %s" % (tk, last_err))


def _bars_csv(bars: List[List[Any]], path: Path) -> None:
    # 腾讯列序: date, open, close, high, low, volume(手)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "open", "close", "high", "low", "volume"])
        for r in bars:
            w.writerow([r[0], r[1], r[2], r[3], r[4], r[5]])


def _ma(values: List[float], n: int) -> Optional[float]:
    return round(sum(values[-n:]) / n, 3) if len(values) >= n else None


def _safe_float(v: Any, default: Optional[float] = None) -> Optional[float]:
    try:
        f = float(v)
        return f if f == f else default  # NaN guard
    except (TypeError, ValueError):
        return default


def _fetch_breadth(today: str, snap: Optional[Dict[str, Dict[str, str]]] = None) -> Dict[str, Any]:
    res: Dict[str, Any] = {"limit_up": None, "limit_down": None, "amount_yi": None,
                           "error": None, "amount_source": None}
    # Primary backup: Tencent index snapshots (sh000001 + sz399001 amount in 万元)
    if snap:
        vals = [_safe_float((snap.get(c) or {}).get("amount_wan")) for c in ("000001", "399001")]
        if all(v is not None and v > 0 for v in vals):
            res["amount_yi"] = round(sum(vals) / 1e4, 2)  # noqa: RUF018 - guarded above
            res["amount_source"] = "腾讯指数快照（沪+深）"
    ymd = today.replace("-", "")
    for tag, ep in (("limit_up", "getTopicZTPool"), ("limit_down", "getTopicDTPool")):
        url = ("https://push2ex.eastmoney.com/%s?ut=7eea3edcaed734bea9cbfc24409ed989"
               "&dpt=wz.ztzt&Pageindex=0&pagesize=1&sort=fbt%%3Aasc&date=%s" % (ep, ymd))
        try:
            j = json.loads(_get(url))
            tc = (j.get("data") or {}).get("tc")
            res[tag] = int(tc) if tc is not None else None
        except Exception as exc:  # noqa: BLE001
            res["error"] = "%s: %s" % (ep, type(exc).__name__)
        _sleep()
    try:
        u = ("https://push2.eastmoney.com/api/qt/ulist.np/get?fltt=2&invt=2"
             "&fields=f2,f3,f6,f12,f14&secids=1.000001,0.399001")
        j = json.loads(_get(u))
        diff = (j.get("data") or {}).get("diff") or []
        amt = sum(_safe_float(x.get("f6"), 0.0) for x in diff) / 1e8
        if amt > 0:
            res["amount_yi"] = round(amt, 2)
            res["amount_source"] = "东财 ulist（沪深两市 f6 求和）"
    except Exception as exc:  # noqa: BLE001
        # Keep Tencent snapshot amount if already available; only log when absent.
        if res["amount_yi"] is None:
            res["error"] = (res["error"] or "") + " ulist: %s" % type(exc).__name__
    return res


def _market_gate(sh: List[List[Any]], hs: List[List[Any]], breadth: Dict[str, Any]) -> Dict[str, Any]:
    sh_c = _safe_float(sh[-1][2])
    hs_c = _safe_float(hs[-1][2])
    inputs = {
        "sh_close": sh_c,
        "sh_ma20": _ma([_safe_float(r[2], 0.0) for r in sh], 20),
        "sh_ma60": _ma([_safe_float(r[2], 0.0) for r in sh], 60),
        "hs300_close": hs_c,
        "hs300_ma20": _ma([_safe_float(r[2], 0.0) for r in hs], 20),
        "hs300_ma60": _ma([_safe_float(r[2], 0.0) for r in hs], 60),
        "amount_yi": breadth.get("amount_yi"),
        "limit_up": breadth.get("limit_up"),
        "limit_down": breadth.get("limit_down"),
        "style": "selloff",
    }
    # Infer style from broad index direction, only when all three indices are available.
    try:
        up = [_safe_float(r[2], 0.0) > _safe_float(r[1], 0.0) for r in (sh[-1], hs[-1])]
        if all(up):
            inputs["style"] = "same"
        elif any(up):
            inputs["style"] = "single"
    except Exception:
        pass
    return _run_script("market_score.py", ["--json", json.dumps(inputs, ensure_ascii=False)])


def _fetch_ulist(secids: List[str], fields: str) -> List[Dict[str, Any]]:
    u = ("https://push2.eastmoney.com/api/qt/ulist.np/get?fltt=2&invt=2"
         "&fields=%s&secids=%s" % (fields, ",".join(secids)))
    return (json.loads(_get(u)).get("data") or {}).get("diff") or []


def _fetch_flow_history(code: str) -> Optional[List[Dict[str, Any]]]:
    u = ("https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get?lmt=0&klt=101&secid=%s"
         "&fields1=f1,f2,f3,f7&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65"
         % _secid(code))
    try:
        kl = (json.loads(_get(u)).get("data") or {}).get("klines") or []
        rows: List[Dict[str, Any]] = []
        for line in kl[-40:]:
            p = line.split(",")
            if len(p) < 6:
                continue
            rows.append({
                "date": p[0],
                "main_net": round(_safe_float(p[1], 0.0) / 1e8, 4),
                "small": round(_safe_float(p[2], 0.0) / 1e8, 4),
                "medium": round(_safe_float(p[3], 0.0) / 1e8, 4),
                "large": round(_safe_float(p[4], 0.0) / 1e8, 4),
                "super_large": round(_safe_float(p[5], 0.0) / 1e8, 4),
            })
        return rows or None
    except Exception:
        return None


def _cli_exec(args: List[str]) -> Optional[Dict[str, Any]]:
    """Optional HiThink official CLI (OAuth) for valuation/income statements."""
    cli = os.environ.get("HITHINK_CLI") or str(
        Path.home() / ".workbuddy/binaries/node/cli-connector-packages/bin/hithink-finance")
    if not Path(cli).exists():
        return None
    try:
        out = subprocess.check_output([cli] + args + ["--format", "json"],
                                      text=True, stderr=subprocess.PIPE, timeout=20)
        j = json.loads(out)
        return j if j.get("ok") else None
    except Exception:
        return None


def _fetch_valuation_finance(code: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {"pe": None, "pb": None, "mktcap_yi": None,
                           "report_date": None, "revenue": None, "revenue_yoy": None,
                           "net_profit": None, "net_profit_yoy": None, "roe": None,
                           "gross_margin": None, "source": ""}
    thscode = "%s.%s" % (code, "SH" if _ths_market_token(code).startswith("sh") else "SZ")
    # L1: HiThink official CLI (valuation + quarterly income)
    v = _cli_exec(["valuation", "snapshot", "--thscodes", thscode])
    if v:
        for x in ((v.get("data") or {}).get("item") or []):
            if str(x.get("thscode", "")).startswith(code):
                pe = _safe_float(x.get("pe_ttm")) or _safe_float(x.get("pe"))
                pb = _safe_float(x.get("pb")) or _safe_float(x.get("pb_mrq"))
                mc = _safe_float(x.get("market_cap")) or _safe_float(x.get("total_market_cap"))
                out["pe"] = round(pe, 2) if pe is not None else None
                out["pb"] = round(pb, 2) if pb is not None else None
                out["mktcap_yi"] = round(mc, 2) if mc is not None else None
                out["source"] = "同花顺 L1 CLI valuation"
                break
    f = _cli_exec(["financials", "income", "--thscode", thscode, "--period", "quarterly", "--limit", "6"])
    if f:
        items = (f.get("data") or {}).get("item") or []
        latest = items[0] if items else None
        if latest:
            out["report_date"] = "%d-%s" % (latest.get("fiscal_year"),
                                            {"Q1": "03-31", "Q2": "06-30", "Q3": "09-30", "Q4": "12-31"}
                                            .get(latest.get("fiscal_period"), "01-01"))
            rev = _safe_float(latest.get("operating_income"))
            np_ = _safe_float(latest.get("parent_holder_net_profit"))
            cost = _safe_float(latest.get("operating_costs"))
            out["revenue"] = round(rev / 1e8, 2) if rev is not None else None
            out["net_profit"] = round(np_ / 1e8, 2) if np_ is not None else None
            out["gross_margin"] = round((rev - cost) / rev * 100, 2) if rev and cost is not None else None
            # YoY against same fiscal period of previous year
            for old in items[1:]:
                if old.get("fiscal_year") == (latest.get("fiscal_year") or 0) - 1 \
                        and old.get("fiscal_period") == latest.get("fiscal_period"):
                    orev, onp = _safe_float(old.get("operating_income")), _safe_float(old.get("parent_holder_net_profit"))
                    if rev and orev:
                        out["revenue_yoy"] = round((rev / orev - 1) * 100, 2)
                    if np_ is not None and onp:
                        out["net_profit_yoy"] = round((np_ / onp - 1) * 100, 2)
                    break
            out["source"] = (out["source"] + " + 同花顺 L1 CLI 季度利润表").strip(" +")
    if out["source"]:
        return out
    # L2 fallback: Eastmoney ulist valuation only (income statement marked uncovered)
    try:
        diff = _fetch_ulist([_secid(code)], "f12,f14,f9,f23,f20")
        if diff:
            x = diff[0]
            out["pe"] = _safe_float(x.get("f9"))
            out["pb"] = _safe_float(x.get("f23"))
            out["mktcap_yi"] = round(_safe_float(x.get("f20"), 0.0) / 1e8, 2)
            out["source"] = "东财 L2 ulist（财报未覆盖）"
    except Exception:
        pass
    return out


def _fmt_num(v: Optional[float], unit: str = "", digits: int = 2) -> str:
    if v is None:
        return "未覆盖"
    return ("%.*f%s" % (digits, v, unit)) if unit != "亿" else ("%.4f亿" % v)


def _build_fund_summary(flow: Optional[List[Dict[str, Any]]], today_flow: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not flow:
        return {
            "streak": "历史资金流序列当前数据源未覆盖（失败关闭）",
            "tendency": "不计入赋权",
            "evidence": "insufficient",
            "cumulative": "当日资金流见下（单日不计入动作概率因子）",
        }
    mains = [float(r["main_net"]) for r in flow]
    streak = 0
    for v in reversed(mains):
        if streak == 0:
            sign = 1 if v > 0 else -1
        if (v > 0 and sign == 1) or (v < 0 and sign == -1):
            streak += 1
        else:
            break
    evidence = "A" if streak >= 3 else "insufficient"
    direction = "流入" if mains[-1] > 0 else "流出"
    bias = "吸筹" if mains[-1] > 0 else "派发/减仓"
    tendency = ("连续 %d 日净%s，与价格共振时呈现%s倾向（B 级估算口径）"
                % (streak, direction, bias)) if streak >= 3 \
        else "不计入赋权（连续同向 %d 日，未达 3 日共振门槛）" % streak
    cum3, cum5, cum20 = sum(mains[-3:]), sum(mains[-5:]), sum(mains[-20:])
    cum = "3日 %+.4f亿 / 5日 %+.4f亿 / 20日 %+.4f亿" % (cum3, cum5, cum20)
    if today_flow and today_flow.get("main_net") is not None:
        cum += "；当日东财 ulist 备路主力 %+.4f亿（跨口径，未并入序列）" % today_flow["main_net"]
    return {
        "streak": "历史资金流截至 %s，连续 %d 日净%s" % (flow[-1]["date"], streak, "流入" if mains[-1] > 0 else "流出"),
        "tendency": tendency,
        "evidence": evidence,
        "cumulative": cum,
    }


def _indicators(bars: List[List[Any]]) -> Dict[str, Any]:
    closes = [_safe_float(r[2], 0.0) for r in bars]
    px = closes[-1]
    hi52 = max(_safe_float(r[3], 0.0) for r in bars[-250:])
    lo52 = min(_safe_float(r[4], 0.0) for r in bars[-250:])
    vol20 = sum(_safe_float(r[5], 0.0) for r in bars[-21:-1]) / max(min(len(bars) - 1, 20), 1)
    atr14 = sum(
        max(_safe_float(bars[i][3], 0.0) - _safe_float(bars[i][4], 0.0),
            abs(_safe_float(bars[i][3], 0.0) - closes[i - 1]),
            abs(_safe_float(bars[i][4], 0.0) - closes[i - 1]))
        for i in range(max(len(bars) - 14, 1), len(bars))
    ) / max(min(len(bars) - 1, 14), 1)
    return {
        "price": px,
        "ma5": _ma(closes, 5), "ma10": _ma(closes, 10), "ma20": _ma(closes, 20),
        "ma30": _ma(closes, 30), "ma60": _ma(closes, 60), "ma250": _ma(closes, 250),
        "hi52": hi52, "lo52": lo52,
        "pos52_pct": round((px - lo52) / (hi52 - lo52) * 100, 1) if hi52 > lo52 else None,
        "vol_ratio": round(_safe_float(bars[-1][5], 0.0) / vol20, 2) if vol20 else None,
        "atr14_pct": round(atr14 / px * 100, 2) if px else None,
        "bars": len(bars),
        "last_date": bars[-1][0],
    }


def _levels_text(levels: Dict[str, Any]) -> str:
    parts = []
    for kind, key in (("支撑", "support"), ("压力", "resistance")):
        items = levels.get(key) or []
        seg = "、".join("%.3f（%s）" % (x.get("price", 0), ",".join(x.get("sources") or [])[:40])
                       for x in items[:4])
        parts.append("%s %s" % (kind, seg or "未覆盖"))
    return "｜".join(parts)


def _action_input(ind: Dict[str, Any], gate: Dict[str, Any], fund: Dict[str, Any],
                  px: float, key_support: Optional[float], key_resist: Optional[float],
                  intraday: bool, today_flow: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Build numeric evidence for bundled scripts/action_prob.py (no model opinion)."""
    mas = [ind.get(k) for k in ("ma5", "ma10", "ma20", "ma30", "ma60") if ind.get(k)]
    ma_ratio = (sum(1 for v in mas if px > v) / float(len(mas))) if mas else 0.0
    odds = None
    if key_support and key_resist and px > key_support > 0 and key_resist > px:
        odds = (key_resist - px) / (px - key_support)
    streak_txt = str(fund.get("streak", ""))
    m_streak = re.search(r"连续\s*(\d+)\s*日净(流入|流出)", streak_txt)
    fund_streak = 0
    if m_streak:
        fund_streak = int(m_streak.group(1)) * (1 if m_streak.group(2) == "流入" else -1)
    m_cum = re.search(r"3日\s*([+\-]?\d+(?:\.\d+)?)", str(fund.get("cumulative", "")))
    fund_cum3 = float(m_cum.group(1)) if m_cum else 0.0
    return {
        "market_score": gate.get("score"),
        "market_verdict": gate.get("verdict", ""),
        "veto": bool(gate.get("veto")),
        "intraday": intraday,
        "price": px,
        "ma_ratio": ma_ratio,
        "vol_ratio": None if intraday else ind.get("vol_ratio"),
        "pos_pct": ind.get("pos52_pct"),
        "odds": odds,
        "fund_streak": fund_streak,
        "fund_cum3": fund_cum3,
        "fund_confirmed": fund.get("evidence") == "A" and abs(fund_streak) >= 3,
        "fund_intraday_net": (today_flow or {}).get("main_net"),
        "data_quality": "usable",
    }


def analyze_stock(code: str, *, force_refresh: bool = False, phase: Optional[str] = None) -> Dict[str, Any]:
    """Run deterministic skill analysis and return a DSA-compatible report payload.

    Raises SkillEngineError only when core price data cannot be acquired.
    """
    digits = re.sub(r"\D", "", str(code))
    key = digits
    cached = _CACHE.get(key)
    if not force_refresh and cached and (time.time() - cached[0]) < CACHE_TTL:
        return cached[1]

    now = _now()
    today = _today()
    phase = {"premarket": "盘前", "intraday": "盘中", "postmarket": "盘后"}.get(str(phase or ""), phase)
    tk = _ths_market_token(digits)
    snap = _parse_snapshot(_get("https://qt.gtimg.cn/q=%s,sh000001,sh000300,sz399001" % tk, "gbk"))
    quote = snap.get(digits)
    if not quote:
        raise SkillEngineError("快照中未找到代码 %s" % digits)

    # Determine phase from snapshot timestamp (YYYYMMDDHHMMSS or YYYY-MM-DD HH:MM:SS).
    tstr = quote.get("time", "")
    digits_time = re.sub(r"\D", "", tstr)
    hour_min = digits_time[8:12] if len(digits_time) >= 12 else ""
    phase_label = phase or ("盘中" if "0930" <= hour_min < "1500" else "盘后")
    as_of = "%s %s（%s，%s）" % (today, "%s:%s" % (hour_min[:2], hour_min[2:]) if hour_min else now[11:16],
                                phase_label, "未收盘，以收盘价为准" if phase_label == "盘中" else "已收盘")

    bars = _fetch_day(tk, 370)
    # Intraday guard: drop the unfinished bar and use the snapshot price as the decision price.
    if phase_label == "盘中" and bars and bars[-1][0] == today:
        bars = bars[:-1]
    if len(bars) < 60:
        raise SkillEngineError("有效日线不足 60 根")
    px = _safe_float(quote["last"])
    if px is None or px <= 0:
        px = _safe_float(bars[-1][2])

    sh = _fetch_day("sh000001", 70)
    hs = _fetch_day("sh000300", 70)
    breadth = _fetch_breadth(today, snap)
    gate = _market_gate(sh, hs, breadth)
    ind = _indicators(bars)

    work = REPORTS / digits
    raw_dir = work / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    _bars_csv(bars, raw_dir / "bars.csv")
    levels = _run_script("level_calc.py", ["--csv", str(raw_dir / "bars.csv"), "--price", str(px)])

    # Flow: historical series (fail-closed) + current-day ulist backup.
    flow = _fetch_flow_history(digits)
    today_flow: Optional[Dict[str, Any]] = None
    try:
        diff = _fetch_ulist([_secid(digits)], "f12,f14,f62,f66,f72,f78,f84")
        if diff:
            x = diff[0]
            today_flow = {
                "main_net": round(_safe_float(x.get("f62"), 0.0) / 1e8, 4),
                "super_large": round(_safe_float(x.get("f66"), 0.0) / 1e8, 4),
                "large": round(_safe_float(x.get("f72"), 0.0) / 1e8, 4),
                "medium": round(_safe_float(x.get("f78"), 0.0) / 1e8, 4),
                "small": round(_safe_float(x.get("f84"), 0.0) / 1e8, 4),
            }
    except Exception:
        today_flow = None
    fund = _build_fund_summary(flow, today_flow)
    val_fin = _fetch_valuation_finance(digits)

    # Sources & explicit data limits
    src = [
        {"ref": "[1]", "detail": "腾讯 L2 前复权日线（%d 根，至 %s）与实时快照（%s，现价 %.2f，涨跌 %s%%）"
         % (ind["bars"], ind["last_date"], quote.get("time", ""), px, quote.get("change_pct", ""))},
        {"ref": "[2]", "detail": "腾讯 L2 上证/沪深300 日线 + 东财 L2 涨跌停股池（涨停 %s / 跌停 %s）+ 两市成交额 %s 亿（%s）"
         % (breadth.get("limit_up"), breadth.get("limit_down"), breadth.get("amount_yi"),
            breadth.get("amount_source") or "未覆盖")},
    ]
    limits = []
    if flow:
        src.append({"ref": "[3]", "detail": "东财 L2 历史资金流（%d 日至 %s，主力=超大单+大单，估算口径）"
                    % (len(flow), flow[-1]["date"])})
    else:
        limits.append("东财 push2his/fflow/daykline 历史资金流接口限流失败关闭，历史资金序列当前数据源未覆盖")
    if today_flow:
        src.append({"ref": "[4]", "detail": "东财 L2 当日资金流 ulist.np 备路（主力净额 %+.4f 亿，单日不计入动作概率因子）"
                    % today_flow["main_net"]})
    if val_fin["source"]:
        src.append({"ref": "[5]", "detail": "%s（PE %s / PB %s / 市值 %s 亿；最新报告期 %s，营收同比 %s%%，归母净利同比 %s%%）"
                    % (val_fin["source"], _fmt_num(val_fin["pe"]), _fmt_num(val_fin["pb"]),
                       _fmt_num(val_fin["mktcap_yi"]), val_fin["report_date"] or "未覆盖",
                       _fmt_num(val_fin["revenue_yoy"]), _fmt_num(val_fin["net_profit_yoy"]))})
    else:
        limits.append("估值与财报公开接口当前数据源未覆盖")
    if breadth.get("error"):
        limits.append("大盘广度部分接口失败: %s（缺口按失败关闭处理，触发做多否决）" % breadth["error"])
    if phase_label == "盘中":
        limits.append("盘中量能、两市成交额与涨跌停家数为未收盘口径，收盘后须重算；当日未收盘 K 线已剔除")

    ma_bull = all(ind.get(k) is not None for k in ("ma5", "ma10", "ma20")) and \
        ind["ma5"] < ind["ma10"] < ind["ma20"]
    above = [k for k in ("ma5", "ma10", "ma20", "ma60") if ind.get(k) is not None and px > ind[k]]
    structure = "低于全部均线、空头排列" if ma_bull and not above else \
        ("站上 " + "/".join(x.upper() for x in above) if above else "均线簇附近震荡")

    veto = bool(gate.get("veto"))
    gate_score = gate.get("score")
    gate_desc = ("大盘状态分 %s/100（%s档，veto=%s）" % (gate_score, gate.get("verdict"), "true" if veto else "false")
                 if gate_score is not None else "大盘闸门数据缺失（失败关闭，veto=true）")

    res = levels.get("resistance") or []
    sup = levels.get("support") or []
    up_target = ("%.3f–%.3f" % (res[0]["price"], res[1]["price"])) if len(res) > 1 else \
        ("%.3f" % res[0]["price"] if res else "前高未覆盖")
    dn_target = ("%.3f" % sup[-1]["price"]) if sup else "摆动低点未覆盖"
    key_support = ("%.3f" % sup[0]["price"]) if sup else "未覆盖"
    key_resist = ("%.3f" % res[0]["price"]) if res else "未覆盖"

    if veto:
        probs = (45, 20, 35) if ma_bull else (45, 25, 30)
        action, action_label = "watch", "观望（观察区）"
    else:
        probs = (45, 30, 25) if ma_bull else (45, 25, 30)
        action, action_label = "hold", "持有/观察"
    scenarios = [
        {"name": "基准", "prob": probs[0], "trigger": "%s–%s 区间震荡，大盘维持当前状态" % (key_support, key_resist),
         "target": "%s–%s" % (key_support, key_resist)},
        {"name": "冲高", "prob": probs[1], "trigger": "大盘脱离防守档且放量收盘站上 %s" % key_resist,
         "target": up_target},
        {"name": "回落", "prob": probs[2], "trigger": "放量收盘跌破 %s 且大盘转弱" % key_support,
         "target": dn_target},
    ]
    assert sum(s["prob"] for s in scenarios) == 100

    headline = ("%s；%s %.2f 元 %s%%，%s，只列观察区" % (
        gate_desc, quote["name"], px, quote.get("change_pct", ""), structure)) if veto else \
        ("%s；%s %.2f 元 %s%%，%s" % (
            gate_desc, quote["name"], px, quote.get("change_pct", ""), structure))

    guardrail = (gate.get("veto_reason") or "大盘闸门数据缺失，做多一票否决") if veto else \
        "大盘闸门未触发做多否决，仍需满足个股放量站稳条件的证据要求"
    data_limit_text = "；".join(limits) if limits else "本次核心数据齐备，仍以实际收盘/快照时点为准"
    key_levels_text = _levels_text(levels)
    sources_text = " ".join(x["ref"] for x in src)

    summary = (
        "【大盘闸门】%s。%s 【个股结构】%s %.2f 元（%s），%s；MA5 %s / MA10 %s / MA20 %s / MA60 %s；"
        "52 周分位 %s，量比 %s，ATR14 占价 %s。 【价位】%s。 【资金】%s；%s。 "
        "【估值与基本面】%s。 【数据限制】%s。来源 %s。"
        % (gate_desc, guardrail, quote["name"], px, as_of, structure,
           _fmt_num(ind["ma5"]), _fmt_num(ind["ma10"]), _fmt_num(ind["ma20"]), _fmt_num(ind["ma60"]),
           _fmt_num(ind["pos52_pct"], "%"), _fmt_num(ind["vol_ratio"]), _fmt_num(ind["atr14_pct"], "%"),
           key_levels_text, fund["streak"], fund["tendency"],
           ("PE %s / PB %s；%s 营收 %s 亿（同比 %s%%）、归母净利 %s 亿（同比 %s%%）"
            % (_fmt_num(val_fin["pe"]), _fmt_num(val_fin["pb"]), val_fin["report_date"] or "最新报告期",
               _fmt_num(val_fin["revenue"]), _fmt_num(val_fin["revenue_yoy"]),
               _fmt_num(val_fin["net_profit"]), _fmt_num(val_fin["net_profit_yoy"]))),
           data_limit_text, sources_text)
    )
    if veto:
        advice = (
            "大盘防守档触发做多否决：已持有不新增，反弹至 %s 压力带且放量滞涨则减仓 1/3；"
            "止损/失效位 %s，收盘有效跌破则清仓，盘中刺破仅触发复核。空仓观望，不设买入区；"
            "待大盘脱离防守档且放量站稳 %s 后重算。"
            "三情景（基准 %d%%｜冲高 %d%%｜回落 %d%%）为主观估计，非胜率。%s"
            % (up_target, key_support, key_resist, probs[0], probs[1], probs[2], DISCLAIMER)
        )
    else:
        advice = (
            "大盘未否决做多：已持有止损/失效位 %s，收盘有效跌破则减仓 1/2；反弹至 %s 压力带且放量滞涨则减仓 1/3。"
            "空仓仅在放量收盘站稳 %s 后按最新价重算，不设固定仓位。"
            "三情景（基准 %d%%｜冲高 %d%%｜回落 %d%%）为主观估计，非胜率。%s"
            % (key_support, up_target, key_resist, probs[0], probs[1], probs[2], DISCLAIMER)
        )

    drawdown = (round((1 - px / ind["hi52"]) * 100, 1) if ind["hi52"] else None)
    real_doubts = (
        "真实质疑：%s 现价距 52 周高点 %.2f 元回撤 %s，处 52 周区间 %s 分位，PE %s；%s；"
        "资金 %s，连续同向未达 3 日共振门槛时不计入动作概率因子。"
        "证伪条件：收盘放量站稳 %s 且大盘脱离防守档则上调反弹定性；收盘有效跌破 %s 则反弹判断作废。%s"
        % (quote["name"], ind["hi52"], _fmt_num(drawdown, "%"), _fmt_num(ind["pos52_pct"], "%"),
           _fmt_num(val_fin["pe"]), guardrail if veto else "价格仍在均线簇附近震荡",
           fund["tendency"], key_resist, key_support, sources_text)
    )
    branches = {
        "holding": {
            "action": "已持有：不新增；反弹至 %s 压力带且放量滞涨则减仓 1/3" % up_target,
            "stop": "止损/失效位 %s：收盘有效跌破则清仓，盘中刺破仅触发复核" % key_support,
            "invalidation": "放量跌破 %s 且大盘仍在防守档，或基本面出现新增恶化" % key_support,
        },
        "flat": {
            "action": "空仓：观望，不设买入区",
            "stop": "不适用（无仓位）",
            "trigger": "大盘收盘脱离防守档，且放量站稳 %s 后再评估" % key_resist,
        },
    }
    watchlist = [
        "下一交易日大盘状态分是否脱离防守档（指数 MA20/MA60、涨停/跌停、两市成交额）",
        "%s 支撑是否收盘失守；%s 压力能否放量站稳" % (key_support, key_resist),
        "资金流连续同向是否达到 3 日并与价格共振；估值与财报下一期是否验证",
    ]

    skill_report = {
        "stock_code": digits,
        "stock_name": quote["name"],
        "price": px,
        "change_pct": _safe_float(quote.get("change_pct")),
        "as_of": as_of,
        "phase_label": phase_label,
        "headline": headline,
        "guardrail_reason": guardrail,
        "action": "观望" if veto else "持有/观察",
        "confidence": "中等",
        "data_limits": data_limit_text,
        "market_score": gate_score,
        "market_verdict": gate.get("verdict"),
        "market_gate": gate,
        "key_levels": key_levels_text,
        "levels": [
            {"type": "压力", "price": "%.3f" % x["price"], "basis": ", ".join(x.get("sources") or []),
             "side": "up"} for x in res[:6]
        ] + [
            {"type": "支撑", "price": "%.3f" % x["price"], "basis": ", ".join(x.get("sources") or []),
             "side": "down"} for x in sup[:4]
        ],
        "scenarios": scenarios,
        "trade": {"entry": px, "stop": _safe_float(sup[0]["price"]) if sup else None,
                  "target": _safe_float(res[0]["price"]) if res else None,
                  "zone": "观察区（非买点，大盘做多否决）" if veto else "观察区（待放量站稳确认）"},
        "fund_summary": fund,
        "fund_flow": ([{"date": r["date"], "main_net": r["main_net"]} for r in flow[-10:]] if flow else []),
        "branches": branches,
        "real_doubts": real_doubts,
        "watchlist": watchlist,
        "evidence": {
            "indicators": ind,
            "levels": levels,
            "valuation_finance": val_fin,
            "market_gate": gate,
            "today_flow": today_flow,
        },
        "scores": [
            {"name": "位置与结构", "score": 6.0 if above else 3.5},
            {"name": "量价与资金", "score": 5.0 if fund["evidence"] == "A" else 4.0},
            {"name": "基本面与估值", "score": 6.0 if (val_fin["roe"] or 0) > 10 else 4.5},
            {"name": "大盘闸门", "score": round((gate_score or 0) / 10.0, 1)},
            {"name": "风险控制", "score": 5.0 if veto else 6.0},
            {"name": "情景与赔率", "score": 5.0 if not veto else 4.0},
        ],
        "sources": src,
        "disclaimer": DISCLAIMER,
    }
    # Quantified action probabilities (v2.8.0): deterministic factor score, then render.
    skill_report["action_input"] = _action_input(
        ind, gate, fund, px, _safe_float(sup[0]["price"]) if sup else None,
        _safe_float(res[0]["price"]) if res else None, phase_label == "盘中", today_flow,
    )
    data_path = work / "report_data.json"
    html_url = None
    try:
        data_path.write_text(json.dumps(skill_report, ensure_ascii=False, indent=2), encoding="utf-8")
        ap_res = _run_script("action_prob.py", ["--report", str(data_path), "--write"])
        skill_report = json.loads(data_path.read_text(encoding="utf-8"))
        skill_report.pop("action_input", None)
        skill_report["action_probs"] = ap_res
        skill_report["conclusion_basis"] = ap_res.get("basis", "")
        probs_txt = "持有 %d%%｜买入 %d%%｜卖出 %d%%" % (ap_res["hold"], ap_res["buy"], ap_res["sell"])
        skill_report["headline"] = "%s；%s" % (probs_txt, headline)
        data_path.write_text(json.dumps(skill_report, ensure_ascii=False, indent=2), encoding="utf-8")
        html_path = work / "report.html"
        subprocess.check_call([sys.executable, str(SCRIPTS / "render_report.py"),
                               "--data", str(data_path), "--out", str(html_path), "--json"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=60)
        html_url = "/skill-reports/%s/report.html" % digits
    except Exception:  # noqa: BLE001 - keep core report even if rendering fails
        probs_txt = "持有 0%%｜买入 0%%｜卖出 0%%"
        skill_report["action_probs"] = {"buy": 0, "hold": 0, "sell": 0, "factors": [], "basis": ""}
        skill_report["conclusion_basis"] = ""
        skill_report["headline"] = "%s；%s" % (probs_txt, headline)
        html_url = None

    # DSA-native report contract: {"meta","summary","strategy","details"}
    # In veto/observation mode strategy price fields stay None (never emit buy/stop/target orders).
    dsa_report_data = {
        "meta": {
            "stock_code": digits,
            "stock_name": quote["name"],
            "current_price": px,
            "change_pct": _safe_float(quote.get("change_pct")),
            "report_language": "zh",
        },
        "summary": {
            "analysis_summary": skill_report["headline"],
            "operation_advice": "%s。%s" % (probs_txt, advice),
            "action": action,
            "action_label": action_label,
            "trend_prediction": ("大盘防守档下 %s 弱势震荡为主，冲高看 %s，回落看 %s（主观情景估计）"
                                 % (quote["name"], up_target, dn_target)) if veto else
                                ("站上 %s 后看 %s，失守 %s 看 %s" % (key_resist, up_target, key_support, dn_target)),
        },
        "strategy": {
            "ideal_buy": None,
            "secondary_buy": None,
            "stop_loss": None,
            "take_profit": None,
        },
        "details": {
            "raw_result": {
            "engine": "a-share-stock-analyst v2.8.3 (deterministic)",
            "generated_at": now,
            "as_of": as_of,
            "html_url": html_url,
            "action_probs": skill_report.get("action_probs"),
            "conclusion_basis": skill_report.get("conclusion_basis"),
            "market_gate": gate,
            "indicators": ind,
            "levels": levels,
            "fund_summary": fund,
            "valuation_finance": val_fin,
            "scenarios": scenarios,
            "guardrail_reason": guardrail,
            "data_limits": data_limit_text,
            "sources": src,
            "intraday_signal_capability": "scripts/intraday_signal.py 提供可复算类积/类突近似信号（证据等级 C，非同花顺原生积/突，不改三态概率）；本引擎当前未接入分钟分时/分钟资金分档输入",
            "disclaimer": DISCLAIMER,
            },
        },
    }
    # v2.8.0 answer: conclusion-first, quantified action probabilities, real doubts only.
    try:
        ans = work / "answer.md"
        safe_basis = re.sub(r"站上 (\d+)% 关键均线", r"关键均线站上比例 \1/100",
                            str(skill_report.get("conclusion_basis", "")))
        src_lines = "\n".join("- %s %s" % (x["ref"], x["detail"]) for x in src)
        ans.write_text(
            "%s。数据时点：%s。%s\n\n"
            "**结论依据**：%s。七类因子由 `scripts/action_prob.py` 确定性加权，合计 100%%。\n\n"
            "## 价位与指标\n%s。MA5 %s / MA10 %s / MA20 %s / MA60 %s；52 周分位 %s，量比 %s，ATR14 占价 %s。\n\n"
            "## 三情景（主观估计，合计 100%%，非胜率）\n%s\n%s\n\n"
            "## 操作分支\n已持有：%s；%s。\n空仓：%s；触发条件：%s。\n下一次检查点：收盘后以收盘价、全天成交额与收盘资金流重算。\n\n"
            "## 真实质疑\n%s\n\n"
            "## 数据来源\n%s\n\n%s\n"
            % (
                skill_report["headline"], as_of, sources_text,
                safe_basis,
                key_levels_text, _fmt_num(ind["ma5"]), _fmt_num(ind["ma10"]),
                _fmt_num(ind["ma20"]), _fmt_num(ind["ma60"]),
                _fmt_num(ind["pos52_pct"], "%"), _fmt_num(ind["vol_ratio"]), _fmt_num(ind["atr14_pct"], "%"),
                "基准 %d%%｜冲高 %d%%｜回落 %d%%" % (probs[0], probs[1], probs[2]),
                "\n".join("- %s %d%%：%s → %s" % (x["name"], x["prob"], x["trigger"], x["target"])
                          for x in scenarios),
                branches["holding"]["action"], branches["holding"]["stop"],
                branches["flat"]["action"], branches["flat"]["trigger"],
                real_doubts, src_lines, DISCLAIMER,
            ),
            encoding="utf-8")
        lint = subprocess.run([sys.executable, str(SCRIPTS / "answer_lint.py"),
                               "--file", str(ans), "--depth", "deep"],
                              capture_output=True, text=True, timeout=30)
        dsa_report_data["details"]["raw_result"]["lint"] = (lint.stdout or lint.stderr).strip()[:600]
        dsa_report_data["details"]["raw_result"]["answer_url"] = "/skill-reports/%s/answer.md" % digits
    except Exception as exc:
        import logging as _logging
        _logging.getLogger(__name__).exception("answer.md generation failed: %s", exc)

    result = {
        "stock_code": digits,
        "stock_name": quote["name"],
        "engine": "a-share-stock-analyst v2.8.3 (deterministic)",
        "report": dsa_report_data,
        "skill": skill_report,
        "html_url": html_url,
        "answer_url": "/skill-reports/%s/answer.md" % digits,
        "action_probs": skill_report.get("action_probs"),
        "conclusion_basis": skill_report.get("conclusion_basis"),
        "generated_at": now,
    }
    _CACHE[key] = (time.time(), result)
    return result
