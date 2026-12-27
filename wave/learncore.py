"""B261 學習程式的「眼睛」：把連續 5 分 K 變成每個進場點看得到的特徵。研究和網站用同一支（純函式，只用 numpy）。
C＝連續 5 分 K：ts（秒，UTC）、o h l c、A（那個時段的一天份，比例，進場前就知道）、pc（那個時段的昨收）、sid（第幾個時段）、k（時段裡第幾根）、night（0 白天 08:45 起 60 根／1 晚上 15:00 起 168 根）
t＝剛收完的那根（進場＝下一根開盤）；特徵只用到第 t 根為止。"""
from __future__ import annotations

import numpy as np

NOW, COST = 38306.0, .0002
EXITS = ((.25, .5), (.25, .25), (.5, .5), (.35, 1.))                           # (停利, 停損) 幾天份；停利夾 200～500 點、停損夾 100～1,000 點
KD, KN = tuple(range(1, 49, 3)), tuple(range(1, 133, 6))                       # 進場那根：白天 08:50～12:35 每 15 分鐘；晚上 15:05～01:35 每 30 分鐘
LAST = (58, 167)                                                               # 白天做到 13:40、晚上做到 05:00
NEED = 2000                                                                    # 網站算特徵至少要往前幾根


def tpsl(a, e: int):
    p, q = EXITS[e]
    return np.clip(p * a, 200 / NOW, 500 / NOW), np.clip(q * a, 100 / NOW, 1000 / NOW)


def ema(x, n):
    y, a, k = np.empty(len(x)), float(x[0]), 2 / (n + 1)
    for i, v in enumerate(x.tolist()):
        a += (v - a) * k
        y[i] = a
    return y


def roll(x, n, hi: bool):
    """含自己的前 n 根最高／最低（前面不夠就有幾根算幾根）"""
    w = np.lib.stride_tricks.sliding_window_view(np.r_[np.full(n - 1, -np.inf if hi else np.inf), x], n)
    out = np.empty(len(x))
    for a in range(0, len(x), 20000):
        out[a:a + 20000] = w[a:a + 20000].max(1) if hi else w[a:a + 20000].min(1)
    return out


def zz(H, L, C, th):
    """轉折：收盤從極值回頭超過 th（比例）才確認；跟 futlog3.legs、研究 base56.zz 同一套。回每根收完後 d（正在漲 1／跌 −1）、P[0..4] 往回數的轉折價"""
    H, L, C, th = (np.asarray(v, float).tolist() for v in (H, L, C, th))
    n = len(C)
    D, P = np.zeros(n, np.int8), np.full((n, 5), np.nan)
    nan = float("nan")
    d, x, y, p = 1, H[0], L[0], (nan,) * 5
    for t in range(n):
        h, l, c, k = H[t], L[t], C[t], th[t]
        ok = k == k and k > 0
        if d == 1:
            if h >= x:
                x, y = h, c
            elif l < y:
                y = l
            if ok and c <= x * (1 - k):
                p = (x, *p[:4])
                d, x, y = -1, min(y, l), c
        else:
            if l <= x:
                x, y = l, c
            elif h > y:
                y = h
            if ok and c >= x * (1 + k):
                p = (x, *p[:4])
                d, x, y = 1, max(y, h), c
        D[t] = d
        P[t] = p
    return D, P


def features(C: dict, t, ctx: dict) -> dict:
    """→ {特徵名: 每個 t 一個數字}。ctx＝每個 t 一個值的國外資料（vix、vixd、spx5、spxd、spx5d、soxd、ndxd），早上就知道的那種"""
    t = np.asarray(t, np.int64)
    o, h, l, c, A = (np.asarray(C[k], float) for k in ("o", "h", "l", "c", "A"))
    k, a, px = np.asarray(C["k"])[t], A[t], c[t]
    n0 = t - k                                                                 # 這個時段第一根
    F = {"幾點": k + 1., "晚上": np.asarray(C["night"])[t].astype(float), "一天份": a * NOW}
    op = o[n0]
    sid = np.asarray(C["sid"])
    new = np.r_[True, sid[1:] != sid[:-1]]
    st = np.where(new)[0]
    g = np.cumsum(new) - 1
    ab = _cummax(h, st, g)
    be = -_cummax(-l, st, g)
    hi, lo = ab[t], be[t]
    F.update({"從開盤": (px / op - 1) / a, "離今高": (hi / px - 1) / a, "離今低": (px / lo - 1) / a, "今天振幅": (hi / lo - 1) / a, "離昨收": (px / np.asarray(C["pc"], float)[t] - 1) / a})
    pr = np.maximum(g[t] - 1, 0)                                              # 前一個時段
    pe = np.r_[st[1:], len(c)] - 1
    F["前一段漲跌"] = np.where(g[t] > 0, (c[pe[pr]] / o[st[pr]] - 1) / a, np.nan)
    F["離前段高"] = np.where(g[t] > 0, (ab[pe[pr]] / px - 1) / a, np.nan)
    F["離前段低"] = np.where(g[t] > 0, (px / be[pe[pr]] - 1) / a, np.nan)
    gg = ab[pe[pr]] - be[pe[pr]] + 1e-9
    F["前段下影"] = np.where(g[t] > 0, (np.minimum(o[st[pr]], c[pe[pr]]) - be[pe[pr]]) / gg, np.nan)
    F["前段上影"] = np.where(g[t] > 0, (ab[pe[pr]] - np.maximum(o[st[pr]], c[pe[pr]])) / gg, np.nan)
    back = lambda m: c[np.maximum(t - m, 0)]                                  # noqa: E731
    for m in (3, 6, 12, 24, 48, 96, 228, 684):
        F[f"前{m}根"] = (px / back(m) - 1) / a
    for m in (24, 228, 1140):
        F[f"離{m}高"] = (roll(h, m, True)[t] / px - 1) / a
        F[f"離{m}低"] = (px / roll(l, m, False)[t] - 1) / a
    e = {m: ema(c, m) for m in (12, 20, 26, 60, 240)}
    for m in (20, 60, 240):
        F[f"離{m}均"] = (px / e[m][t] - 1) / a
    mc = e[12] - e[26]
    bar = mc - ema(mc, 9)
    F["MACD"], F["MACD柱"], F["MACD柱變化"] = mc[t] / px / a, bar[t] / px / a, (bar[t] - bar[np.maximum(t - 1, 0)]) / px / a
    dc = np.diff(c, prepend=c[0])
    up, dn = ema(np.maximum(dc, 0), 27), ema(np.maximum(-dc, 0), 27)
    F["RSI"] = (up / (up + dn + 1e-12))[t]
    tr = (h - l) / c
    s1, s2 = ema(tr, 14), ema(tr, 288)
    F["短波動"], F["短比長波動"] = s1[t] / a, (s1 / s2)[t]
    path = np.cumsum(np.abs(dc))
    F["走得順不順"] = np.abs(px - back(24)) / (path[t] - path[np.maximum(t - 24, 0)] + 1e-9)
    b = h[t] - l[t] + 1e-9
    F["上根下影"], F["上根收盤位置"], F["上根大小"] = (np.minimum(o[t], c[t]) - l[t]) / b, (c[t] - l[t]) / b, b / px / a
    for q, nm in ((.1, "小"), (.2, "中"), (.4, "大")):                            # 看大做小：三種大小的轉折
        d, P = zz(h, l, c, q * A)
        d, P = d[t].astype(float), P[t]
        F[nm + "級方向"] = d
        F[nm + "級離轉折"] = (px / P[:, 0] - 1) / a
        F[nm + "級低點抬高"] = np.where(d > 0, P[:, 0] / P[:, 2] - 1, P[:, 1] / P[:, 3] - 1) / a
        F[nm + "級高點抬高"] = np.where(d > 0, P[:, 1] / P[:, 3] - 1, P[:, 0] / P[:, 2] - 1) / a
        F[nm + "級上一段"] = (P[:, 0] / P[:, 1] - 1) / a
    for x in ("vix", "vixd", "spx5", "spxd", "spx5d", "soxd", "ndxd"):
        F[x] = np.asarray(ctx[x], float)
    F["星期"] = np.asarray(ctx["dow"], float)
    return F


def _cummax(x, st, g):
    """每個時段從頭開始的累積最高"""
    out = np.empty(len(x))
    for a, b in zip(st, np.r_[st[1:], len(x)]):
        out[a:b] = np.maximum.accumulate(x[a:b])
    return out


def outcome(o, h, l, c, end: int, side: int, a: float, e: int):
    """第 0 根開盤進 → (扣成本報酬, 第幾根出, 0 時間到／1 停損／2 停利)；同一根都碰到算停損；end＝最後一根的位置"""
    tp, sl = tpsl(a, e)
    p = o[0]
    for i in range(end + 1):
        up, dn = h[i] / p - 1, 1 - l[i] / p
        f, b = (up, dn) if side > 0 else (dn, up)
        if b >= sl:
            return -sl - COST, i, 1
        if f >= tp:
            return tp - COST, i, 2
    return side * (c[end] / p - 1) - COST, end, 0
