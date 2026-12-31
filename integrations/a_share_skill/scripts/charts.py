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


def _dedupe_levels(levels, price, max_items=6, merge_gap=0.03):
    """Merge near-identical price levels and keep the ones closest to current price."""
    items = []
    for lv in (levels or []):
        p = first_num(lv.get("price"))
        if p is None:
            continue
        side = lv.get("side") or ("up" if "压力" in str(lv.get("type", "")) else
                                  "down" if "支撑" in str(lv.get("type", "")) else "neutral")
        basis = str(lv.get("basis", "") or "")
        items.append({"price": p, "side": side, "type": str(lv.get("type", "")), "basis": basis})
    items.sort(key=lambda x: x["price"])
    merged = []
    for it in items:
        if merged and abs(it["price"] - merged[-1]["price"]) <= merge_gap and it["side"] == merged[-1]["side"]:
            m = merged[-1]
            # keep the more specific price label, merge bases
            if len(it["basis"]) > len(m["basis"]):
                m["price"], m["type"] = it["price"], it["type"]
            if it["basis"] and it["basis"] not in m["basis"]:
                m["basis"] = (m["basis"] + " / " + it["basis"]).strip(" /")
        else:
            merged.append(dict(it))
    if price is not None:
        merged.sort(key=lambda x: abs(x["price"] - float(price)))
        merged = merged[:max_items]
        merged.sort(key=lambda x: x["price"])
    return merged


def _layout_labels(items, min_gap=18.0, top=30.0, bottom=300.0):
    """Push labels apart vertically so they never overlap; return y positions."""
    ys = []
    for it in items:
        y = max(top, min(bottom, it["y"]))
        if ys and y - ys[-1] < min_gap:
            y = ys[-1] + min_gap
        ys.append(y)
    if ys and ys[-1] > bottom:
        shift = ys[-1] - bottom
        ys = [max(top, y - shift) for y in ys]
    return ys


def chart_candlestick(bars, levels, price, window=60):
    """Readable K-line: recent 60 days main panel + full-history context + price ladder gutter.

    Fixes the dense, overlapping price-band labels of the earlier full-history chart:
    main panel auto-scales to the recent window, price levels are deduplicated and
    labels are collision-avoided in a dedicated right gutter.
    """
    title = "价格走势与关键价位"
    if not bars:
        return _empty(title, "K线数据缺失")
    bars_all = list(bars)
    win = bars_all[-window:] if len(bars_all) > window else bars_all
    n = len(win)
    w, h = 900, 430
    left, right, top, bottom = 62, 192, 34, 92
    vol_h, ctx_h = 48, 38
    plot_w = w - left - right
    plot_h = h - top - bottom - vol_h - ctx_h - 20

    lows = [float(b.get("low", b.get("close", 0))) for b in win]
    highs = [float(b.get("high", b.get("close", 0))) for b in win]
    lv_items = _dedupe_levels(levels, price)
    vals = lows + highs + [x["price"] for x in lv_items] + ([float(price)] if price is not None else [])
    pmin, pmax = min(vals), max(vals)
    pad = (pmax - pmin) * 0.08 or 0.5
    pmin, pmax = pmin - pad, pmax + pad

    def y_of(p):
        return top + (pmax - p) / (pmax - pmin) * plot_h

    out = ['<svg class="chart" viewBox="0 0 %d %d" role="img" xmlns="http://www.w3.org/2000/svg">' % (w, h),
           '<title>%s</title><desc>近 %d 日红涨绿跌K线、MA5/MA20、关键价位与成交量，底部为全周期位置缩略</desc>' % (E(title), n)]
    out.append('<text x="%d" y="16" fill="var(--color-muted-foreground)" font-size="12">近 %d 日主图（%s 至 %s）· 右栏为关键价位</text>'
               % (left, n, E(str(win[0].get("date", ""))), E(str(win[-1].get("date", "")))))

    # grid + price axis
    for i in range(5):
        p = pmin + (pmax - pmin) * i / 4.0
        y = y_of(p)
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="var(--color-border)" stroke-width="0.7"/>'
                   % (left, y, w - right, y))
        out.append('<text x="%d" y="%.1f" text-anchor="end" fill="var(--color-muted-foreground)" font-size="11" class="num">%.2f</text>'
                   % (left - 8, y + 4, p))

    step = plot_w / n
    bw = min(13.0, max(4.0, step * 0.60))
    vols = [float(b.get("volume", 0) or 0) for b in win]
    vmax = max(vols) or 1.0
    vol_base = top + plot_h + vol_h + 6

    # candles + volume
    for i, b in enumerate(win):
        x = left + (i + 0.5) * step
        o = float(b.get("open", b.get("close", 0)))
        c = float(b.get("close", 0))
        hi = float(b.get("high", max(o, c)))
        lo = float(b.get("low", min(o, c)))
        col = "var(--up)" if c >= o else "var(--down)"
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.4"/>'
                   % (x, y_of(hi), x, y_of(lo), col))
        y1, y2 = y_of(max(o, c)), y_of(min(o, c))
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" rx="1"/>'
                   % (x - bw / 2, y1, bw, max(1.8, y2 - y1), col))
        vh = vols[i] / vmax * vol_h
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" fill-opacity="0.45"/>'
                   % (x - bw / 2, vol_base - vh, bw, max(1.0, vh), col))

    # MA5 / MA20 on recent window
    closes = [float(b.get("close", 0)) for b in win]
    for period, col in ((5, "var(--color-primary)"), (20, "var(--color-accent)")):
        if n >= period:
            ma = _ma(closes, period)
            pts = " ".join("%.1f,%.1f" % (left + (i + 0.5) * step, y_of(v))
                           for i, v in enumerate(ma) if v is not None)
            out.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="1.6" opacity="0.9"/>' % (pts, col))

    # sparse date labels aligned to main window
    for i in sorted({0, n // 4, n // 2, 3 * n // 4, n - 1}):
        x = left + (i + 0.5) * step
        out.append('<text x="%.1f" y="%.1f" text-anchor="middle" fill="var(--color-muted-foreground)" font-size="11">%s</text>'
                   % (x, vol_base + 16, E(str(win[i].get("date", ""))[-5:])))

    # current price line + collision-avoided right gutter labels
    label_items = []
    for lv in lv_items:
        c = {"up": "var(--up)", "down": "var(--down)", "neutral": "var(--color-accent)"}.get(lv["side"], "var(--color-accent)")
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="1.2" stroke-dasharray="5 4" fill="none"/>'
                   % (left, y_of(lv["price"]), w - right, y_of(lv["price"]), c))
        label_items.append({"y": y_of(lv["price"]), "text": "%s %.3f" % (lv["type"] or ("压力" if lv["side"] == "up" else "支撑"), lv["price"]),
                            "color": c, "anchor_y": y_of(lv["price"]), "weight": "600"})
    if price is not None:
        y = y_of(float(price))
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="var(--color-foreground)" stroke-width="1.8"/>'
                   % (left, y, w - right, y))
        label_items.append({"y": y, "text": "现价 %.2f" % float(price), "color": "var(--color-foreground)",
                            "anchor_y": y, "weight": "700"})
    label_items.sort(key=lambda x: x["y"])
    ys = _layout_labels(label_items, min_gap=18.0, top=top + 4, bottom=top + plot_h + vol_h - 4)
    for it, ly in zip(label_items, ys):
        ax = w - right
        out.append('<polyline points="%.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="none" stroke="%s" stroke-width="0.9" opacity="0.7"/>'
                   % (ax, it["anchor_y"], ax + 7, it["anchor_y"], ax + 14, ly, it["color"]))
        out.append('<text x="%.1f" y="%.1f" fill="%s" font-size="12" font-weight="%s" class="num">%s</text>'
                   % (ax + 18, ly + 4, it["color"], it["weight"], E(it["text"])))

    # full-history context strip (bottom): close line + highlighted recent window
    ctx_top = h - ctx_h - 10
    ctx_h_plot = ctx_h - 14
    all_closes = [float(b.get("close", 0)) for b in bars_all]
    cmin, cmax = min(all_closes), max(all_closes)
    span = (cmax - cmin) or 1.0
    def ctx_x(i):
        return left + i / max(1, len(bars_all) - 1) * plot_w
    def ctx_y(v):
        return ctx_top + (cmax - v) / span * ctx_h_plot
    out.append('<text x="%d" y="%d" fill="var(--color-muted-foreground)" font-size="11">全周期 %d 日位置（%s 起）</text>'
               % (left, ctx_top - 4, len(bars_all), E(str(bars_all[0].get("date", "")))))
    x0 = ctx_x(len(bars_all) - n)
    out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="var(--color-primary)" fill-opacity="0.10" '
               'stroke="var(--color-primary)" stroke-width="0.8" rx="2"/>'
               % (x0, ctx_top, plot_w - (x0 - left), ctx_h_plot + 6))
    pts = " ".join("%.1f,%.1f" % (ctx_x(i), ctx_y(v)) for i, v in enumerate(all_closes))
    out.append('<polyline points="%s" fill="none" stroke="var(--color-muted-foreground)" stroke-width="1.1" opacity="0.85"/>' % pts)
    out.append('<text x="%d" y="%d" fill="var(--color-muted-foreground)" font-size="11">红涨 / 绿跌 · 蓝线 MA5 · 橙线 MA20 · 高亮框为上方主图区间</text>'
               % (left, h - 4))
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


def chart_price_ladder(levels, price, trade):
    """Key price ladder: each level with basis and distance from current price."""
    title = "关键价位地图"
    items = _dedupe_levels(levels, price, max_items=8, merge_gap=0.025)
    if not items and price is None:
        return _empty(title, "价位数据缺失")
    # inject trade stop / target if present and not already listed
    trade = trade or {}
    extra = []
    for key, label in (("stop", "止损/失效位"), ("target", "目标位")):
        v = first_num(trade.get(key))
        if v is not None and all(abs(v - x["price"]) > 0.025 for x in items):
            extra.append({"price": v, "side": "down" if key == "stop" else "up", "type": label, "basis": "规则设定"})
    items = sorted(items + extra, key=lambda x: x["price"], reverse=True)
    w, row_h = 900, 38
    h = 56 + len(items) * row_h + 26
    out = ['<svg class="chart" viewBox="0 0 %d %d" role="img" xmlns="http://www.w3.org/2000/svg">' % (w, h),
           '<title>%s</title><desc>按价格从高到低排列的压力/现价/支撑价位与距现价百分比</desc>' % E(title)]
    out.append('<text x="20" y="18" fill="var(--color-muted-foreground)" font-size="12">按价格排列 · 距现价百分比与依据并列标注</text>')
    p0 = float(price) if price is not None else (items[0]["price"] if items else 1.0)
    for i, it in enumerate(items):
        y = 42 + i * row_h
        c = {"up": "var(--up)", "down": "var(--down)", "neutral": "var(--color-accent)"}.get(it["side"], "var(--color-accent)")
        dist = (it["price"] / p0 - 1) * 100 if p0 else 0.0
        out.append('<rect x="20" y="%d" width="860" height="32" rx="4" fill="var(--color-muted)" fill-opacity="0.55"/>' % y)
        out.append('<rect x="20" y="%d" width="4" height="32" rx="2" fill="%s"/>' % (y, c))
        out.append('<text x="34" y="%d" fill="%s" font-size="13" font-weight="600">%s</text>'
                   % (y + 21, c, E(it["type"] or ("压力" if it["side"] == "up" else "支撑"))))
        out.append('<text x="190" y="%d" fill="var(--color-foreground)" font-size="14" font-weight="600" class="num">%.3f</text>'
                   % (y + 21, it["price"]))
        out.append('<text x="290" y="%d" fill="%s" font-size="12" class="num">%+.2f%%</text>'
                   % (y + 21, c, dist))
        out.append('<text x="380" y="%d" fill="var(--color-muted-foreground)" font-size="12">%s</text>'
                   % (y + 21, E(it["basis"][:56] if it["basis"] else "—")))
    out.append('<text x="20" y="%d" fill="var(--color-muted-foreground)" font-size="11">现价 %.2f 元 · 红为压力/目标，绿为支撑/止损，蓝为现价参照</text>'
               % (h - 8, p0))
    out.append("</svg>")
    return "\n".join(out)


def chart_intraday_timeline(points, signal, prev_close=None):
    """Minute intraday price + VWAP avg + volume, with v2.8.1 signal markers."""
    title = "分时走势与盘中异动标注"
    pts = [p for p in (points or []) if p.get("price") is not None]
    if not pts:
        return _empty(title, "分钟分时数据缺失")
    w, h = 900, 320
    left, right, top, bottom = 62, 96, 34, 52
    vol_h = 48
    plot_w = w - left - right
    plot_h = h - top - bottom - vol_h - 18
    prices = [float(p["price"]) for p in pts]
    avgs = [float(p["avg"]) for p in pts if p.get("avg") is not None]
    pc = float(prev_close) if prev_close is not None else prices[0]
    all_v = prices + avgs + [pc]
    pmin, pmax = min(all_v), max(all_v)
    pad = (pmax - pmin) * 0.08 or 0.05
    pmin, pmax = pmin - pad, pmax + pad
    n = len(pts)
    step = plot_w / max(1, n - 1)

    def x_of(i):
        return left + (i if n > 1 else 0.5) * step
    def y_of(v):
        return top + (pmax - v) / (pmax - pmin) * plot_h

    out = ['<svg class="chart" viewBox="0 0 %d %d" role="img" xmlns="http://www.w3.org/2000/svg">' % (w, h),
           '<title>%s</title><desc>分钟分时价格、均价线、成交量与盘中类积/类突触发点</desc>' % E(title)]
    for i in range(5):
        p = pmin + (pmax - pmin) * i / 4.0
        y = y_of(p)
        col = "var(--color-muted-foreground)" if abs(p - pc) < (pmax - pmin) / 9 else "var(--color-border)"
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="0.7" stroke-dasharray="%s"/>'
                   % (left, y, w - right, y, col, "" if abs(p - pc) < (pmax - pmin) / 9 else "4 3"))
        out.append('<text x="%d" y="%.1f" text-anchor="end" fill="var(--color-muted-foreground)" font-size="11" class="num">%.2f</text>'
                   % (left - 8, y + 4, p))
    # previous close reference
    ypc = y_of(pc)
    out.append('<text x="%d" y="%.1f" fill="var(--color-muted-foreground)" font-size="11">昨收 %.2f</text>'
               % (w - right + 8, ypc + 4, pc))
    # volume bars
    vols = [float(p.get("volume", 0) or 0) for p in pts]
    vmax = max(vols) or 1.0
    vol_base = top + plot_h + vol_h + 4
    for i, p in enumerate(pts):
        x = x_of(i)
        col = "var(--up)" if float(p["price"]) >= (float(pts[i - 1]["price"]) if i else pc) else "var(--down)"
        vh = vols[i] / vmax * vol_h
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" fill-opacity="0.45"/>'
                   % (x - 1.6, vol_base - vh, 3.2, max(0.8, vh), col))
    # avg line + price line
    if avgs:
        avg_pts = " ".join("%.1f,%.1f" % (x_of(i), y_of(float(p["avg"])))
                           for i, p in enumerate(pts) if p.get("avg") is not None)
        out.append('<polyline points="%s" fill="none" stroke="var(--color-accent)" stroke-width="1.4" opacity="0.85"/>' % avg_pts)
    p_pts = " ".join("%.1f,%.1f" % (x_of(i), y_of(float(p["price"]))) for i, p in enumerate(pts))
    out.append('<polyline points="%s" fill="none" stroke="var(--color-primary)" stroke-width="1.8"/>' % p_pts)
    # signal markers (C-level, non-native)
    sig = signal or {}
    markers = []
    for key, lab, col in (("ji_like", "类积", "var(--down)"), ("tu_like", "类突", "var(--up)")):
        s = sig.get(key) or {}
        if s.get("triggered") and isinstance(s.get("latest"), dict):
            tm = str(s["latest"].get("time", ""))
            idx = next((i for i, p in enumerate(pts) if str(p.get("time")) == tm), None)
            if idx is not None and s["latest"].get("price") is not None:
                markers.append((idx, float(s["latest"]["price"]), lab, col, s["latest"]))
    marker_ys = []
    for idx, pv, lab, col, detail in markers:
        x, y = x_of(idx), y_of(pv)
        out.append('<circle cx="%.1f" cy="%.1f" r="5" fill="%s" stroke="var(--color-card)" stroke-width="1.5"/>' % (x, y, col))
        my = max(top + 10, min(top + plot_h - 10, y - 18 - len(marker_ys) * 16))
        out.append('<text x="%.1f" y="%.1f" text-anchor="middle" fill="%s" font-size="12" font-weight="700">%s %s</text>'
                   % (x, my, col, lab, str(detail.get("time", ""))))
        marker_ys.append(my)
    # x labels
    for i in sorted({0, n // 4, n // 2, 3 * n // 4, n - 1}):
        out.append('<text x="%.1f" y="%.1f" text-anchor="middle" fill="var(--color-muted-foreground)" font-size="11">%s</text>'
                   % (x_of(i), vol_base + 16, E(str(pts[i].get("time", "")))))
    out.append('<text x="%d" y="%d" fill="var(--color-muted-foreground)" font-size="11">蓝线分时 · 橙线均价 · 红点类突 / 绿点类积为自研近似口径，非同花顺原生信号，证据等级 C</text>'
               % (left, h - 4))
    out.append("</svg>")
    return "\n".join(out)


def chart_intraday_flow(points, signal):
    """Minute main capital cumulative net curve + per-minute delta bars."""
    title = "分钟主力资金净额"
    pts = [p for p in (points or []) if p.get("main_cum") is not None]
    if not pts:
        return _empty(title, "分钟资金数据缺失")
    w, h = 900, 250
    left, right, top, bottom = 62, 92, 34, 42
    plot_w = w - left - right
    plot_h = h - top - bottom
    cum = [float(p["main_cum"]) / 1e8 for p in pts]
    deltas = [float(p.get("main_delta") or 0) / 1e8 for p in pts]
    cmax = max(cum + [0.0])
    cmin = min(cum + [0.0])
    pad = (cmax - cmin) * 0.10 or 0.1
    cmin, cmax = cmin - pad, cmax + pad
    dmax = max(abs(d) for d in deltas) or 0.1
    zero = top + (cmax / (cmax - cmin)) * plot_h
    n = len(pts)
    step = plot_w / max(1, n - 1)
    def x_of(i):
        return left + (i if n > 1 else 0.5) * step
    def y_of(v):
        return top + (cmax - v) / (cmax - cmin) * plot_h

    out = ['<svg class="chart" viewBox="0 0 %d %d" role="img" xmlns="http://www.w3.org/2000/svg">' % (w, h),
           '<title>%s</title><desc>分钟主力累计净额曲线（亿元）与每分钟净增量柱（红进绿出）</desc>' % E(title)]
    for i in range(5):
        v = cmin + (cmax - cmin) * i / 4.0
        y = y_of(v)
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="var(--color-border)" stroke-width="0.7"/>'
                   % (left, y, w - right, y))
        out.append('<text x="%d" y="%.1f" text-anchor="end" fill="var(--color-muted-foreground)" font-size="11" class="num">%+.2f</text>'
                   % (left - 8, y + 4, v))
    for i, d in enumerate(deltas):
        x = x_of(i)
        bh = abs(d) / dmax * (plot_h * 0.28)
        col = "var(--up)" if d >= 0 else "var(--down)"
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" fill-opacity="0.35"/>'
                   % (x - 1.4, zero - bh if d >= 0 else zero, 2.8, max(0.6, bh), col))
    line = " ".join("%.1f,%.1f" % (x_of(i), y_of(v)) for i, v in enumerate(cum))
    out.append('<polyline points="%s" fill="none" stroke="var(--color-primary)" stroke-width="2"/>' % line)
    out.append('<circle cx="%.1f" cy="%.1f" r="4" fill="var(--color-primary)"/>' % (x_of(n - 1), y_of(cum[-1])))
    out.append('<text x="%d" y="%.1f" fill="var(--color-primary)" font-size="12" font-weight="700" class="num">累计 %+.2f 亿</text>'
               % (w - right + 8, y_of(cum[-1]) + 4, cum[-1]))
    sig = signal or {}
    for key, lab, col in (("ji_like", "类积", "var(--down)"), ("tu_like", "类突", "var(--up)")):
        s = sig.get(key) or {}
        if s.get("triggered") and isinstance(s.get("latest"), dict):
            tm = str(s["latest"].get("time", ""))
            idx = next((i for i, p in enumerate(pts) if str(p.get("time")) == tm), None)
            if idx is not None:
                x = x_of(idx)
                out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="%s" stroke-width="1" stroke-dasharray="3 3"/>'
                           % (x, top, x, top + plot_h, col))
                out.append('<text x="%.1f" y="%d" text-anchor="middle" fill="%s" font-size="11" font-weight="600">%s %s</text>'
                           % (x, top - 6, col, lab, tm))
    for i in sorted({0, n // 4, n // 2, 3 * n // 4, n - 1}):
        out.append('<text x="%.1f" y="%d" text-anchor="middle" fill="var(--color-muted-foreground)" font-size="11">%s</text>'
                   % (x_of(i), h - 12, E(str(pts[i].get("time", "")))))
    out.append('<text x="%d" y="%d" fill="var(--color-muted-foreground)" font-size="11">蓝线累计净额（亿元）· 浅色柱为分钟净增量（红进绿出）· 富途分档口径</text>'
               % (left, h - 1))
    out.append("</svg>")
    return "\n".join(out)
