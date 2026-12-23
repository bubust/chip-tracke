"""B228 共用：資料、轉折（跟網站 engine.zigzag／intraday.theta 同規則，numba 加速）、假行情、逐根模擬"""
import json
import os
import sys

import numpy as np
import pandas as pd
from numba import njit

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "research", "b227"))
from wave import engine as E, intraday as I  # noqa: E402

I.set_params(json.load(open(os.path.join(ROOT, "wave", "stats.json"), encoding="utf-8")))
P0 = 37800.0
DEG = {15: "intra15", 30: "intra30", 60: "intra"}


class B:
    def __init__(s, **k):
        s.__dict__.update(k)

    def __len__(s):
        return len(s.c)


def load():
    """5 分 K（換月已調整）→ B：ts, o,h,l,c, hm（台灣分鐘）, td（交易日序號，夜盤算下一天）, slot（這一盤第幾根）, sess（1 日盤、0 夜盤）, date（交易日）"""
    import data as D27
    d, _ = D27.load5()
    t = pd.to_datetime(d.ts, unit="s", utc=True).dt.tz_convert("Asia/Taipei").dt.tz_localize(None)
    hm = (t.dt.hour * 60 + t.dt.minute).to_numpy()
    day = (hm >= 525) & (hm < 825)
    ngt = (hm >= 900) | (hm < 300)
    k = day | ngt
    d, t, hm, day = d[k].reset_index(drop=True), t[k].reset_index(drop=True), hm[k], day[k]
    cal = pd.DatetimeIndex(sorted(set(t[day].dt.normalize())))
    d0 = pd.DatetimeIndex(t.dt.normalize())
    td = np.where(hm >= 900, cal.searchsorted(d0, side="right"), cal.searchsorted(d0, side="left"))
    k = td < len(cal)
    d, t, hm, day, td = d[k].reset_index(drop=True), t[k].reset_index(drop=True), hm[k], day[k], td[k]
    slot = np.where(day, (hm - 525) // 5, ((hm - 900) % 1440) // 5)
    nyt = pd.to_datetime(d.ts, unit="s", utc=True).dt.tz_convert("America/New_York")
    return B(ts=d.ts.to_numpy(np.int64), o=d.o.to_numpy(float), h=d.h.to_numpy(float), l=d.l.to_numpy(float), c=d.c.to_numpy(float), v=d.v.to_numpy(float),
             hm=hm.astype(np.int64), td=td.astype(np.int64), sess=day.astype(np.int64), slot=slot.astype(np.int64), date=np.array([str(cal[j].date()) for j in td]),
             ny=(nyt.dt.hour * 60 + nyt.dt.minute).to_numpy(np.int64))


@njit(cache=True)
def flip(o, h, l, c, s):
    """每根 5 分 K 的方向隨機翻轉（s＝±1），波動大小、時段、跳空大小都不變"""
    n = len(c)
    O, H, L, C = np.empty(n), np.empty(n), np.empty(n), np.empty(n)
    pc, qc = o[0], o[0]
    for i in range(n):
        g, a, b, r = o[i] / pc, h[i] / o[i], l[i] / o[i], c[i] / o[i]
        O[i] = qc * (g if s[i] > 0 else 1 / g)
        if s[i] > 0:
            H[i], L[i], C[i] = O[i] * a, O[i] * b, O[i] * r
        else:
            H[i], L[i], C[i] = O[i] / b, O[i] / a, O[i] / r
        pc, qc = c[i], C[i]
    return O, H, L, C


def fake(b, seed):
    s = np.random.default_rng(seed).choice(np.array([-1, 1]), len(b.c))
    o, h, l, c = flip(b.o, b.h, b.l, b.c, s)
    x = B(**b.__dict__)
    x.o, x.h, x.l, x.c = o, h, l, c
    return x


def agg(b, tf):
    """5 分 K → tf 分 K（每一盤各自起算，跟網站一樣）。回 B：o,h,l,c, end（最後一根 5 分 K 的 index）"""
    k = tf // 5
    g = b.td * 2 + b.sess
    q = b.slot // k
    new = np.r_[True, (g[1:] != g[:-1]) | (q[1:] != q[:-1])]
    st = np.where(new)[0]
    en = np.r_[st[1:] - 1, len(b.c) - 1]
    return B(o=b.o[st], h=np.maximum.reduceat(b.h, st), l=np.minimum.reduceat(b.l, st), c=b.c[en], st=st, end=en)


def daily(b):
    st = np.where(np.r_[True, b.td[1:] != b.td[:-1]])[0]
    en = np.r_[st[1:] - 1, len(b.c) - 1]
    return B(o=b.o[st], h=np.maximum.reduceat(b.h, st), l=np.minimum.reduceat(b.l, st), c=b.c[en], st=st, end=en)


@njit(cache=True)
def _atrp(h, l, c, n, look):
    m = len(c)
    tr = np.empty(m)
    tr[0] = h[0] - l[0]
    for i in range(1, m):
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
    a = np.full(m, np.nan)
    s = 0.0
    for i in range(m):
        s += tr[i]
        if i >= n:
            s -= tr[i - n]
        if i >= n - 1:
            a[i] = s / n / c[i]
    out = np.full(m, np.nan)
    for i in range(n - 1, m):
        out[i] = np.median(a[max(n - 1, i - look + 1): i + 1])
    return out


def theta(x, deg):
    cfg = E.deg_cfg(deg)
    ap = _atrp(x.h, x.l, x.c, 14, 60)
    return np.maximum(cfg["floor"], cfg["m"] * np.where(np.isnan(ap), cfg["floor"] / cfg["m"], ap))


@njit(cache=True)
def zz(h, l, th):
    """跟 wave.engine.zigzag 同規則（起始方向一樣寬鬆處理）。回 (i, p, t(+1 高／−1 低), ci)"""
    n = len(h)
    I_, P_, T_, C_ = np.empty(n, np.int64), np.empty(n), np.empty(n, np.int64), np.empty(n, np.int64)
    m = 0
    d, hi, lo = 0, 0, 0
    for t in range(1, n):
        if d == 0:
            if h[t] > h[hi]:
                hi = t
            if l[t] < l[lo]:
                lo = t
            up = lo < t and h[t] >= l[lo] * (1 + th[t])
            dn = hi < t and l[t] <= h[hi] * (1 - th[t])
            if up and (not dn or lo < hi):
                I_[m], P_[m], T_[m], C_[m] = lo, l[lo], -1, t
                m += 1
                hi = lo + 1 + int(np.argmax(h[lo + 1: t + 1]))
                d = 1
            elif dn:
                I_[m], P_[m], T_[m], C_[m] = hi, h[hi], 1, t
                m += 1
                lo = hi + 1 + int(np.argmin(l[hi + 1: t + 1]))
                d = -1
            continue
        if d == 1:
            if h[t] > h[hi]:
                hi = t
                continue
            if l[t] <= h[hi] * (1 - th[t]):
                I_[m], P_[m], T_[m], C_[m] = hi, h[hi], 1, t
                m += 1
                lo = hi + 1 + int(np.argmin(l[hi + 1: t + 1]))
                d = -1
        else:
            if l[t] < l[lo]:
                lo = t
                continue
            if h[t] >= l[lo] * (1 + th[t]):
                I_[m], P_[m], T_[m], C_[m] = lo, l[lo], -1, t
                m += 1
                hi = lo + 1 + int(np.argmax(h[lo + 1: t + 1]))
                d = 1
    return I_[:m], P_[:m], T_[:m], C_[:m]


def check_zz():
    b = load()
    x = agg(b, 60)
    th = theta(x, "intra")
    a = zz(x.h, x.l, th)
    s = E.zigzag(x.h[:6000], x.l[:6000], I.theta(x.h[:6000], x.l[:6000], x.c[:6000], E.deg_cfg("intra")))
    k = min(len(s), len(a[0]))
    return k, all(s[j]["i"] == a[0][j] and s[j]["ci"] == a[3][j] and abs(s[j]["p"] - a[1][j]) < 1e-9 for j in range(k))
