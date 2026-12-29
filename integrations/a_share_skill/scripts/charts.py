#!/usr/bin/env python3
"""Inline SVG chart generators for the A-share visual report (stdlib only).

All charts use CSS semantic variables from templates/stock-report.html so they
adapt to light/dark themes, and encode every value with both color AND text/number
(never color alone). A-share convention: red = up/inflow, green = down/outflow.
"""
import html
import re

E = lambda v: html.escape(str(v if v is not None else ""), quote=True)
NUM = re.compile(r"(\d+(?:\.\d+)?)")


def first_num(value):
    if isinstance(value, (int, float)):
        return float(value)
    m = NUM.search(str(value or ""))
    return float(m.group(1)) if m else None


def _empty(title, reason="当前数据源未覆盖"):
    return ('<svg class="chart" viewBox="0 0 900 160" role="img" xmlns="http://www.w3.org/2000/svg">'
            '<title>%s</title><text x="450" y="88" text-anchor="middle" fill="var(--color-muted-foreground)" '
            'font-size="14">%s · %s</text></svg>' % (E(title), E(title), E(reason)))


def _ma(closes, n):
    out = []
    for i in range(len(closes)):
        if i + 1 < n:
            out.append(None)
        else:
            out.append(sum(closes[i + 1 - n:i + 1]) / n)
    return out


def chart_candlestick(bars, levels, price):
    """K-line candles + MA5/20 + support/resistance bands + current price + volume."""
    title = "价格走势与关键价位"
    if not bars:
        return _empty(title, "K线数据缺失")
    left, right, top, bottom = 58, 118, 30, 62
    vol_h = 42
    w, h = 900, 380
    plot_w = w - left - right
    plot_h = h - top - bottom - vol_h - 12

    lows = [float(b.get("low", b.get("close", 0))) for b in bars]
    highs = [float(b.get("high", b.get("close", 0))) for b in bars]
    lv_prices = [first_num(lv.get("price")) for lv in (levels or [])]
    lv_prices = [p for p in lv_prices if p is not None]
    vals = lows + highs + lv_prices + ([float(price)] if price is not None else [])
    pmin, pmax = min(vals), max(vals)
    pad = (pmax - pmin) * 0.06 or 1.0
    pmin, pmax = pmin - pad, pmax + pad

    def y_of(p):
        return top + (pmax - p) / (pmax - pmin) * plot_h

    out = ['<svg class="chart" viewBox="0 0 %d %d" role="img" xmlns="http://www.w3.org/2000/svg">' % (w, h),
           '<title>%s</title><desc>红涨绿跌K线、均线与压力支撑价位带</desc>' % E(title)]
    # horizontal grid + price axis
    for i in range(5):
        p = pmin + (pmax - pmin) * i / 4.0
        y = y_of(p)
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="var(--color-border)" stroke-width="0.5"/>'
                   % (left, y, w - right, y))
        out.append('<text x="%d" y="%.1f" text-anchor="end" fill="var(--color-muted-foreground)" font-size="11" class="num">%.2f</text>'
                   % (left - 8, y + 4, p))

    # price bands (support/resistance)
    seen = set()
    for lv in (levels or []):
        p = first_num(lv.get("price"))
        if p is None or round(p, 2) in seen:
            continue
        seen.add(round(p, 2))
        side = lv.get("side") or ("up" if "压力" in str(lv.get("type", "")) else
                                  "down" if "支撑" in str(lv.get("type", "")) else "neutral")
        c = {"up": "var(--up)", "down": "var(--down)", "neutral": "var(--color-accent)"}.get(side, "var(--color-accent)")
        y = y_of(p)
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="1.2" stroke-dasharray="5 4" fill="none"/>'
                   % (left, y, w - right, y, c))
        out.append('<text x="%d" y="%.1f" fill="%s" font-size="12" font-weight="600">%s</text>'
                   % (w - right + 8, y + 4, c, E(str(lv.get("type", "")) + " " + str(lv.get("price", "")))))

    n = len(bars)
    step = plot_w / n
    bw = min(14.0, max(3.0, step * 0.62))
    vols = [float(b.get("volume", 0) or 0) for b in bars]
    vmax = max(vols) or 1.0
    vol_base = h - bottom + 6

    # candles + volume
    for i, b in enumerate(bars):
        x = left + (i + 0.5) * step
        o = float(b.get("open", b.get("close", 0)))
        c = float(b.get("close", 0))
        hi = float(b.get("high", max(o, c)))
        lo = float(b.get("low", min(o, c)))
        col = "var(--up)" if c >= o else "var(--down)"
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.2"/>'
                   % (x, y_of(hi), x, y_of(lo), col))
        y1, y2 = y_of(max(o, c)), y_of(min(o, c))
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" rx="1"/>'
                   % (x - bw / 2, y1, bw, max(1.5, y2 - y1), col))
        vh = vols[i] / vmax * vol_h
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" fill-opacity="0.45"/>'
                   % (x - bw / 2, vol_base - vh, bw, max(1.0, vh), col))
        # sparse date labels
        if i == 0 or i == n - 1 or (n > 8 and i % max(1, n // 5) == 0):
            out.append('<text x="%.1f" y="%d" text-anchor="middle" fill="var(--color-muted-foreground)" font-size="11">%s</text>'
                       % (x, h - 14, E(str(b.get("date", ""))[-5:])))

    # MA5 / MA20 lines
    closes = [float(b.get("close", 0)) for b in bars]
    for period, col in ((5, "var(--color-primary)"), (20, "var(--color-accent)")):
        if n >= period:
            ma = _ma(closes, period)
            pts = " ".join("%.1f,%.1f" % (left + (i + 0.5) * step, y_of(v))
                           for i, v in enumerate(ma) if v is not None)
            out.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="1.5" opacity="0.9"/>' % (pts, col))

    # current price line
    if price is not None:
        y = y_of(float(price))
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="var(--color-foreground)" stroke-width="1.6"/>'
                   % (left, y, w - right, y))
        out.append('<text x="%d" y="%.1f" fill="var(--color-foreground)" font-size="12" font-weight="600" class="num">现价 %.2f</text>'
                   % (w - right + 8, y + 4, float(price)))

    out.append('<text x="%d" y="%d" fill="var(--color-muted-foreground)" font-size="11">红涨 / 绿跌 · 蓝线 MA5 · 橙线 MA20 · 下方为成交量</text>'
               % (left, h - 2))
    out.append("</svg>")
    return "\n".join(out)


def chart_scenarios(scenarios, price, trade):
    """Probability bars + price-axis odds ruler (upside/downside + R:R)."""
    title = "三情景概率与赔率"
    if not scenarios:
        return _empty(title, "情景数据缺失")
    w, h = 900, 316
    left, bar_w = 170, 490
    out = ['<svg class="chart" viewBox="0 0 %d %d" role="img" xmlns="http://www.w3.org/2000/svg">' % (w, h),
           '<title>%s</title><desc>三情景主观概率条与价格赔率尺</desc>' % E(title)]
    out.append('<text x="20" y="22" fill="var(--color-muted-foreground)" font-size="12">概率（主观估计，非胜率）</text>')
    for i, s in enumerate(scenarios):
        y = 42 + i * 40
        name = str(s.get("name", ""))
        prob = float(s.get("prob", 0) or 0)
        cls = "bull" if any(k in name for k in ("冲高", "乐观", "突破", "Bull")) else \
              "bear" if any(k in name for k in ("回落", "悲观", "破位", "Bear")) else "base"
        col = {"bull": "var(--up)", "bear": "var(--down)", "base": "var(--color-primary)"}[cls]
        out.append('<text x="%d" y="%d" text-anchor="end" fill="var(--color-foreground)" font-size="13" font-weight="600">%s</text>'
                   % (left - 14, y + 17, E(name)))
        out.append('<rect x="%d" y="%d" width="%d" height="22" rx="3" fill="var(--color-muted)"/>'
                   % (left, y, bar_w))
        out.append('<rect x="%d" y="%d" width="%.1f" height="22" rx="3" fill="%s" fill-opacity="0.85"/>'
                   % (left, y, bar_w * max(0, min(100, prob)) / 100.0, col))
        out.append('<text x="%d" y="%d" fill="%s" font-size="13" font-weight="600" class="num">%.0f%%</text>'
                   % (left + bar_w + 12, y + 17, col, prob))
        tgt = s.get("target", "")
        if tgt:
            out.append('<text x="%d" y="%d" fill="var(--color-muted-foreground)" font-size="11">%s</text>'
                       % (left + bar_w + 66, y + 17, E(str(tgt)[:18])))

    # Odds ruler
    ry = 234
    trade = trade or {}
    stop = first_num(trade.get("stop"))
    target = first_num(trade.get("target"))
    entry = first_num(trade.get("entry")) or first_num(price)
    out.append('<text x="20" y="176" fill="var(--color-muted-foreground)" font-size="12">赔率尺（止损 / 入场 / 目标）</text>')
    if entry and stop and target and target > stop:
        lo, hi = min(stop, entry, target), max(stop, entry, target)
        span = hi - lo or 1.0
        def x_of(p):
            return left + (p - lo) / span * bar_w
        out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="var(--color-border)" stroke-width="3"/>'
                   % (left, ry, left + bar_w, ry))
        # upside (red) & downside (green) segments
        xe, xs, xt = x_of(entry), x_of(stop), x_of(target)
        out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="var(--down)" stroke-width="5"/>'
                   % (xs, ry, xe, ry))
        out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="var(--up)" stroke-width="5"/>'
                   % (xe, ry, xt, ry))
        for xp, val, label, col in ((xs, stop, "止损", "var(--down)"),
                                    (xe, entry, "入场/现价", "var(--color-foreground)"),
                                    (xt, target, "目标", "var(--up)")):
            out.append('<circle cx="%.1f" cy="%d" r="5" fill="%s"/>' % (xp, ry, col))
            out.append('<text x="%.1f" y="%d" text-anchor="middle" fill="%s" font-size="12" font-weight="600" class="num">%.2f</text>'
                       % (xp, ry - 12, col, val))
            out.append('<text x="%.1f" y="%d" text-anchor="middle" fill="var(--color-muted-foreground)" font-size="11">%s</text>'
                       % (xp, ry + 24, E(label)))
        up = (target - entry) / entry * 100 if entry else 0
        dn = (entry - stop) / entry * 100 if entry else 0
        rr = up / dn if dn > 0 else 0
        out.append('<text x="%d" y="%d" fill="var(--color-foreground)" font-size="12" class="num">上行 +%.1f%% · 下行 −%.1f%% · 赔率 %.2fR</text>'
                   % (left, ry + 50, up, dn, rr))
    else:
        out.append('<text x="%d" y="%d" fill="var(--color-muted-foreground)" font-size="13">止损/目标数值缺失，赔率尺未绘制</text>'
                   % (left, ry))
    out.append("</svg>")
    return "\n".join(out)


def chart_fund_flow(flow, summary):
    """Daily main-net capital flow bars: red inflow / green outflow, zero axis."""
    title = "主力资金净额"
    if not flow:
        return _empty(title, "资金流数据缺失")
    w, h = 900, 250
    left, right, top, bottom = 58, 30, 34, 46
    plot_w = w - left - right
    plot_h = h - top - bottom
    vals = [float(f.get("main_net", 0) or 0) for f in flow]
    vmax = max(abs(v) for v in vals) or 1.0
    zero = top + plot_h / 2.0

    def y_of(v):
        return zero - (v / vmax) * (plot_h / 2.0)

    out = ['<svg class="chart" viewBox="0 0 %d %d" role="img" xmlns="http://www.w3.org/2000/svg">' % (w, h),
           '<title>%s</title><desc>每日主力净额柱状图，红为净流入、绿为净流出</desc>' % E(title)]
    out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="var(--color-muted-foreground)" stroke-width="1"/>'
               % (left, zero, w - right, zero))
    out.append('<text x="%d" y="%d" fill="var(--color-muted-foreground)" font-size="11">单位：亿元 · 红进 / 绿出</text>'
               % (left, 18))
    n = len(flow)
    step = plot_w / n
    bw = min(34.0, max(6.0, step * 0.62))
    for i, f in enumerate(flow):
        v = vals[i]
        x = left + (i + 0.5) * step
        col = "var(--up)" if v >= 0 else "var(--down)"
        y = y_of(v)
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" rx="2"/>'
                   % (x - bw / 2, min(y, zero), bw, max(1.5, abs(y - zero)), col))
        out.append('<text x="%.1f" y="%.1f" text-anchor="middle" fill="%s" font-size="11" class="num">%+.2f</text>'
                   % (x, y - 6 if v >= 0 else y + 14, col, v))
        out.append('<text x="%.1f" y="%d" text-anchor="middle" fill="var(--color-muted-foreground)" font-size="11">%s</text>'
                   % (x, h - 14, E(str(f.get("date", ""))[-5:])))
    summary = summary or {}
    note = " · ".join(str(summary[k]) for k in ("streak", "tendency", "evidence", "cumulative") if summary.get(k))
    if note:
        out.append('<text x="%d" y="%d" fill="var(--color-foreground)" font-size="12">%s</text>'
                   % (left, h - 2, E(note)))
    out.append("</svg>")
    return "\n".join(out)


def chart_scores(scores):
    """Six-dimension horizontal score bars (0-10), value + color dual encoding."""
    title = "六维强弱"
    if not scores:
        return _empty(title, "评分数据缺失")
    w = 900
    row_h = 42
    h = 44 + len(scores) * row_h
    left, bar_w = 150, 580
    out = ['<svg class="chart" viewBox="0 0 %d %d" role="img" xmlns="http://www.w3.org/2000/svg">' % (w, h),
           '<title>%s</title><desc>六维评分条（0-10分）</desc>' % E(title)]
    for i, item in enumerate(scores):
        y = 30 + i * row_h
        name = str(item.get("name", ""))
        try:
            s = float(item.get("score", 0))
        except (TypeError, ValueError):
            s = 0.0
        s = max(0.0, min(10.0, s))
        col = "var(--up)" if s >= 7 else ("var(--down)" if s <= 4 else "var(--color-primary)")
        out.append('<text x="%d" y="%d" text-anchor="end" fill="var(--color-foreground)" font-size="13">%s</text>'
                   % (left - 14, y + 15, E(name)))
        out.append('<rect x="%d" y="%d" width="%d" height="18" rx="3" fill="var(--color-muted)"/>'
                   % (left, y, bar_w))
        out.append('<rect x="%d" y="%d" width="%.1f" height="18" rx="3" fill="%s" fill-opacity="0.85"/>'
                   % (left, y, bar_w * s / 10.0, col))
        out.append('<text x="%d" y="%d" fill="%s" font-size="13" font-weight="600" class="num">%.1f</text>'
                   % (left + bar_w + 14, y + 15, col, s))
    out.append('<text x="%d" y="%d" fill="var(--color-muted-foreground)" font-size="11">0–10 主观评分 · ≥7 强 / ≤4 弱 · 颜色与数值双重标注</text>'
               % (left, h - 4))
    out.append("</svg>")
    return "\n".join(out)


def chart_action_probs(ap):
    """Action probability bar (buy/hold/sell) + factor evidence breakdown."""
    title = "动作概率与量化依据"
    if not ap:
        return _empty(title, "动作概率数据缺失")
    try:
        buy = max(0, int(ap.get("buy", 0)))
        hold = max(0, int(ap.get("hold", 0)))
        sell = max(0, int(ap.get("sell", 0)))
    except (TypeError, ValueError):
        return _empty(title, "动作概率格式错误")
    total = buy + hold + sell
    if total <= 0:
        return _empty(title, "动作概率为零")
    factors = ap.get("factors") or []
    w = 900
    row_h = 24
    h = 74 + len(factors) * row_h + 28
    left, bar_w = 130, 620
    out = ['<svg class="chart" viewBox="0 0 %d %d" role="img" xmlns="http://www.w3.org/2000/svg">' % (w, h),
           '<title>%s</title><desc>持有 %d%% / 买入 %d%% / 卖出 %d%%</desc>' % (E(title), hold, buy, sell)]
    segs = [("持有", hold, "var(--color-primary)"), ("买入", buy, "var(--up)"), ("卖出", sell, "var(--down)")]
    x = left
    for label, val, col in segs:
        bw = bar_w * val / float(total)
        if bw > 0:
            out.append('<rect x="%.1f" y="14" width="%.1f" height="34" fill="%s" fill-opacity="0.88"/>' % (x, bw, col))
        if bw >= 62:
            out.append('<text x="%.1f" y="36" text-anchor="middle" fill="#FFFFFF" font-size="13" font-weight="600" class="num">%s %d%%</text>'
                       % (x + bw / 2.0, label, val))
        x += bw
    out.append('<text x="%d" y="63" fill="var(--color-muted-foreground)" font-size="11">持有 %d%% ｜ 买入 %d%% ｜ 卖出 %d%%（合计 100%%）</text>'
               % (left, hold, buy, sell))
    for i, f in enumerate(factors):
        y = 86 + i * row_h
        out.append('<text x="%d" y="%d" text-anchor="end" fill="var(--color-foreground)" font-size="12">%s</text>'
                   % (left - 12, y, E(f.get("name", ""))))
        out.append('<text x="%d" y="%d" fill="var(--color-muted-foreground)" font-size="12">%s</text>'
                   % (left, y, E(f.get("reading", ""))))
        try:
            b, h_, sl = float(f.get("buy", 0)), float(f.get("hold", 0)), float(f.get("sell", 0))
        except (TypeError, ValueError):
            b = h_ = sl = 0.0
        out.append('<text x="%d" y="%d" text-anchor="end" fill="var(--up)" font-size="12" class="num">买%.1f</text>'
                   % (left + 430, y, b))
        out.append('<text x="%d" y="%d" text-anchor="end" fill="var(--color-primary)" font-size="12" class="num">持%.1f</text>'
                   % (left + 520, y, h_))
        out.append('<text x="%d" y="%d" text-anchor="end" fill="var(--down)" font-size="12" class="num">卖%.1f</text>'
                   % (left + 610, y, sl))
    out.append('<text x="%d" y="%d" fill="var(--color-muted-foreground)" font-size="11">因子加权得分（当日数据可复算）</text>'
               % (left, h - 6))
    out.append("</svg>")
    return "\n".join(out)
