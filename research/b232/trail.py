"""B232 移動停利的出場引擎（PLAN.md）：同樣的進場，只換出場。
每根 5 分 K：先用「上一根收完時訂好的停損」檢查這一根（開盤就跳過＝用開盤價，不然用停損價），這一根收完才用它的高低更新停損。
所以不偷看，也沒有同一根先後的問題；跟網站每 5 分鐘更新一次「停利放哪」一樣。"""
import os
import sys

import numpy as np
import pandas as pd
from numba import njit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "b231"))
import run as R  # noqa: E402

T, X, P0, C = R.T, R.X, R.P0, R.C
# a 賺過幾 U 才開始移；k 最好的價回吐幾 U；tight 賺過幾 U 之後改回吐 tk；f 至少留住最多賺到的幾成；be 移到成本＋be×U（-1＝不用）；step 每幾 U 一階；
# lad 1＝實務階梯 2＝統計階梯；buf 結構停損再放寬幾 U；rt 整段回撤比例、賺過 2U 改 rt2；cg 收盤比最高低幾 U 就出；half 賺到幾 U 先出一半；
# dl 抱滿幾根才開始移；h1 滿 1 小時收盤賺不到幾 U 就出；hg 滿 1 小時沒賺過幾 U 就出；late 13:00 後改回吐幾 U（賺過 .5U 才算）；lvl 1＝碰到關卡才用結構停損
KEYS = ("a", "k", "tight", "tk", "f", "be", "step", "lad", "buf", "rt", "rt2", "cg", "half", "dl", "h1", "hg", "late", "lvl")
ZERO = dict(a=0., k=0., tight=0., tk=0., f=0., be=-1., step=0., lad=0, buf=0., rt=0., rt2=0., cg=0., half=0., dl=0, h1=-99., hg=0., late=0., lvl=0)


@njit(cache=True)
def walk(o, h, l, c, end, j, s, u, ext, tgt, p, lo, hi, xl, xs, late):
    """一筆 → (賺賠比例, 出場根, 最多賺到幾 U)"""
    a, k, tight, tk, f, be, step, lad, buf, rt, rt2, cg, half, dl, h1, hg, lk, lvl = p
    e = o[j]
    st, best, g, got, w = e * (1 - s * u), e, 0., 0., 1.
    last = min(end, len(c) - 1)
    for q in range(j, last + 1):
        if q > j and s * (o[q] - st) <= 0:
            return got + w * s * (o[q] / e - 1), q, g
        if s * ((l[q] if s > 0 else h[q]) - st) <= 0:
            return got + w * s * (st / e - 1), q, g
        top = h[q] if s > 0 else l[q]
        if half > 0 and w == 1. and s * (top / e - 1) >= half * u:
            got, w = .5 * half * u, .5
        if s * (top - best) > 0:
            best = top
            g = s * (best / e - 1) / u
        now = s * (c[q] / e - 1) / u
        if q == last:
            return got + w * now * u, q, g
        if q == j + 11 and (now < h1 or g < hg):
            return got + w * now * u, q, g
        out = False
        r = -9.                                                        # 停損放在「進場價 ± r×U」
        if lk > 0 and late[q] and g >= .5:
            r = max(r, g - lk)
        if g >= a and q - j + 1 >= dl:
            if k > 0:
                r = max(r, g - (tk if tight > 0 and g >= tight else k))
            if f > 0:
                r = max(r, f * g)
            if be >= 0:
                r = max(r, be)
            if step > 0 and g >= step:
                r = max(r, (np.floor(g / step) - 1) * step)
            if lad == 1:
                z = np.floor(g / .5) * .5
                r = max(r, z - .5 if z >= 2 else (.8 if z >= 1.5 else (.3 if z >= 1 else (-.2 if z >= .5 else -9.))))
            if lad == 2:
                r = max(r, g - .6 if g >= 1.5 else (.4 if g >= 1 else (-.3 if g >= .5 else -9.)))
            if rt > 0:
                r = max(r, s * ((best - (rt2 if rt2 > 0 and g >= 2 else rt) * (best - ext)) / e - 1) / u)
            z = lo[q] if s > 0 else hi[q]
            if z == z and (lvl == 0 or s * (best - tgt) >= 0):
                r = max(r, s * (z / e - 1) / u - buf)
            if cg > 0 and g - now >= cg:
                out = True
            if xl[q] if s > 0 else xs[q]:
                out = True
        n = e * (1 + s * r * u)
        if r > -9 and s * (n - st) > 0:
            st = n
        if out or s * (c[q] - st) <= 0:                                # 收盤已經在停利的另一邊、或出場訊號：下一根開盤出
            return got + w * s * (o[q + 1] / e - 1), q + 1, g
    return got + w * s * (c[last] / e - 1), last, g


@njit(cache=True)
def sim(o, h, l, c, i, sd, u, ext, tgt, end, p, lo, hi, xl, xs, late, one):
    m, busy = len(i), -1
    x, ex, g = np.full(m, np.nan), np.full(m, -1), np.zeros(m)
    for z in range(m):
        j = i[z] + 1
        if j >= len(c) - 1 or end[z] < j or (one and i[z] < busy):
            continue
        x[z], ex[z], g[z] = walk(o, h, l, c, end[z], j, sd[z], u[z], ext[z], tgt[z], p, lo, hi, xl, xs, late)
        busy = ex[z]
    return x, ex, g


def levels(cx):
    """結構停損價（這根收完時就知道的；做多用第一個、做空用第二個）、訊號出場（這根收完就決定出）"""
    b, n = cx["b"], len(cx["b"].c)
    h, l, c, v = (pd.Series(z) for z in (b.h, b.l, b.c, b.v))
    L, S = {}, {}
    for k in (2, 3, 6, 12):
        L[f"前{k}根"] = (l.rolling(k).min().values, h.rolling(k).max().values)
    tr = np.maximum(h - l, np.maximum((h - c.shift()).abs(), (l - c.shift()).abs()))
    atr = tr.rolling(20).mean()
    for k in (2, 3, 4):
        L[f"{k}ATR"] = ((h.rolling(6).max() - k * atr).values, (l.rolling(6).min() + k * atr).values)
    for tf in (15, 30, 60):
        x = T.L.agg(b, tf)
        z = np.searchsorted(x.end, np.arange(n), side="right") - 1
        L[f"{tf}分前K"] = tuple(np.where(z >= 0, y[np.maximum(z, 0)], np.nan) for y in (x.l, x.h))
    lo, hi = l[l == l.rolling(5, center=True).min()], h[h == h.rolling(5, center=True).max()]
    L["5分前低"] = tuple(z.reindex(range(n)).shift(2).ffill().values for z in (lo, hi))      # 左右各 2 根，右邊 2 根走完才知道
    ses = pd.Series(np.cumsum(np.r_[True, cx["send"][1:] != cx["send"][:-1]]))
    vw = (((h + l + c) / 3 * v).groupby(ses).cumsum() / v.groupby(ses).cumsum().replace(0, np.nan)).values
    for nm, z in {**{f"{k}均": c.rolling(k).mean().values for k in (5, 10, 20, 60)}, "均價線": vw}.items():
        S["破" + nm] = (b.c < z, b.c > z)
    for tf in (5, 15, 30):
        i, s, _ = cx["sg"][tf]
        f = {d: np.zeros(n, np.bool_) for d in (1, -1)}
        for d in (1, -1):
            f[d][i[s == d]] = True
        S[f"{tf}分反轉"] = (f[-1], f[1])
    rng, e5 = (h - l).replace(0, np.nan), c.ewm(span=5, adjust=False).mean()
    S["長黑吞噬"] = ((c < l.shift()) & ((b.o - c) / rng > .6), (c > h.shift()) & ((c - b.o) / rng > .6))
    S["連2根破EMA5"] = ((c < e5) & (c.shift() < e5.shift()), (c > e5) & (c.shift() > e5.shift()))
    S = {k: tuple(np.ascontiguousarray(np.asarray(z, np.bool_)) for z in v) for k, v in S.items()}
    # 關卡：前一天（日盤）高低、上一盤高低
    g = pd.DataFrame({"h": b.h, "l": b.l, "s": ses, "d": b.sess}).groupby("s").agg(h=("h", "max"), l=("l", "min"), d=("d", "first"))
    pdh, pdl = (g[k].where(g.d == 1).ffill().shift().reindex(ses).values for k in ("h", "l"))
    psh, psl = (g[k].shift().reindex(ses).values for k in ("h", "l"))
    late = np.asarray(b.sess == 1) & (cx["mins"] >= 13 * 60)
    return dict(L=L, S=S, up=(pdh, psh), dn=(pdl, psl), late=late)


def prep(b):
    cx = R.prep(b)
    n = len(cx["b"].c)
    m = pd.to_datetime(np.asarray(cx["b"].ts, np.int64) + 8 * 3600, unit="s")
    cx["mins"] = np.asarray(m.hour * 60 + m.minute) + 5                # 這根收完的時間
    cx["LS"] = levels(cx)
    x = T.L.agg(cx["b"], 30)
    i, p, t, ci = T.L.zz(x.h, x.l, T.L.theta(x, T.L.DEG[30]))
    sz = pd.Series(np.abs(p[1:] / p[:-1] - 1)).rolling(40, min_periods=12).median().values
    k = np.searchsorted(x.end[ci], np.arange(n), side="right") - 1    # 已經確認的轉折數
    cx["typ"] = np.where(k >= 1, sz[np.clip(k - 1, 0, len(sz) - 1)], np.nan)
    return cx


def entries(cx, rel, d0, d1, every=False, big="60分", tf=30):
    """順／逆 60 分、30 分轉折、日盤；every＝全部訊號（給「一次一筆、自己的出場」用），不然用抱 1 小時一次一筆的清單"""
    b = cx["b"]
    i, s, ext = cx["sg"][tf]
    if every:
        m = (cx["big"][big][i] * s * rel > 0) & (b.date[i] >= d0) & (b.date[i] < d1) & (b.sess[i] == 1)
    else:
        m = np.isin(i, R.trades(cx, (big, tf, "抱1小時", "日盤", rel), d0, d1)["i"])
    i, s, ext = i[m], s[m], ext[m]
    e, LS = b.o[np.minimum(i + 1, len(b.c) - 1)], cx["LS"]
    c = np.stack([np.where(s > 0, u[i], d[i]) for u, d in zip(LS["up"], LS["dn"])] + [ext * (1 + s * cx["typ"][i])])
    c = np.where(s * (c - e) > 0, s * c, np.inf)                       # 只看進場價前方的關卡，最近的那個
    return dict(i=i, sd=s, ext=ext, u=cx["P"][tf]["U"][i], tgt=s * c.min(0), ym=np.array([z[:7] for z in b.date[i]]), yr=cx["yr"][i])


ENDS = ("1小時", "2小時", "日盤收盤", "60分也轉才抱到收盤", "抱到60分反轉")


def end_of(cx, v, nm):
    i, s, n = v["i"], v["sd"], len(cx["b"].c)
    h1, day = np.minimum(i + 12, n - 1), cx["send"][np.minimum(i + 1, n - 1)]
    if nm == ENDS[0]:
        return h1
    if nm == ENDS[1]:
        return np.minimum(i + 24, n - 1)
    if nm == ENDS[2]:
        return day
    if nm == ENDS[3]:                                                  # 第 12 根收完時 60 分已經是同方向
        return np.where(cx["leg60"][h1] * s > 0, np.maximum(day, h1), h1)
    a = {d: cx["nx"][d] for d in (1, -1)}                              # 60 分「反向」轉折下一次確認
    return np.maximum(np.where(s > 0, a[1][i], a[-1][i]), h1)


def go(cx, v, end, rule, one=False):
    """rule＝參數字典（lv 結構停損名稱、sig 訊號名稱）。回 (扣成本後賺賠, 出場根, 自己路上最多賺幾 U)"""
    b, n, LS = cx["b"], len(cx["b"].c), cx["LS"]
    na, no = np.full(n, np.nan), np.zeros(n, np.bool_)
    lo, hi = LS["L"][rule["lv"]] if rule.get("lv") else (na, na)
    xl, xs = LS["S"][rule["sig"]] if rule.get("sig") else (no, no)
    p = tuple(float({**ZERO, **rule}[k]) for k in KEYS)
    x, ex, g = sim(b.o, b.h, b.l, b.c, v["i"], v["sd"], v["u"], v["ext"], v["tgt"], end, p, lo, hi, xl, xs, LS["late"], one)
    return x - C, ex, g
