"""B240 台指期：資料、轉折、進場訊號、逐筆模擬（規則見 PLAN-fut.md；這支只有零件，跑在 run_fut.py）"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from wave import engine as E, intraday as I  # noqa: E402

B232 = os.path.join(os.path.dirname(ROOT), "chip-b232", "research")
COST = .0002                                 # 來回 0.02%（現在 3.8 萬點約 7.6 點）
CFG = {15: E.INTRA15, 30: E.INTRA30, 60: E.INTRA}


def load5():
    a = pd.read_csv(os.path.join(B232, "b229", "data", "tx5_2020.csv.gz"))
    b = pd.read_csv(os.path.join(B232, "b227", "data", "tx5.csv.gz"))
    d = pd.concat([a[a.ts < b.ts.min()], b]).drop_duplicates("ts").sort_values("ts").reset_index(drop=True)
    t = pd.to_datetime(d.ts, unit="s") + pd.Timedelta(hours=8)
    m = (t.dt.hour * 60 + t.dt.minute).to_numpy()
    # 盤別：日盤 525～824、夜盤 900～隔天 299；盤的日期＝開盤那天
    day = (m >= 525) & (m < 825)
    night = (m >= 900) | (m < 300)
    d["t"], d["m"] = t, m
    d["sess"] = np.where(day, 0, np.where(night, 1, 2))
    d["sd"] = np.where(m < 300, (t - pd.Timedelta(days=1)).dt.strftime("%Y%m%d"), t.dt.strftime("%Y%m%d"))
    d = d[d.sess < 2].reset_index(drop=True)
    d["k"] = np.where(d.sess == 0, d.m - 525, np.where(d.m >= 900, d.m - 900, d.m + 540))    # 開盤後幾分鐘
    d["sid"] = (d.sd + d.sess.astype(str)).ne((d.sd + d.sess.astype(str)).shift()).cumsum() - 1
    d["yr"] = d.t.dt.year
    d["ym"] = d.t.dt.year * 100 + d.t.dt.month
    d["raw"] = d.o
    d["part"] = np.where(d.sess == 0, 0, np.where(d.k < 420, 1, 2))                           # 日盤／夜盤前半／夜盤後半
    # 結算日 13:30 起換成下個月合約：用比例把前面的價格接上（只影響數浪和前高，% 報酬不變）
    S = settle_days(d)
    j = np.where((d.sd.isin(S) & (d.sess == 0) & (d.k == 285)).to_numpy())[0]
    f = np.ones(len(d))
    r = d.o.to_numpy()[j] / d.c.to_numpy()[j - 1]
    for a, b in zip(j, r):
        f[:a] *= b
    d.attrs["roll"] = pd.Series(r - 1, index=d.sd.to_numpy()[j])
    for c in "ohlc":
        d[c] = d[c] * f
    return d


def settle_days(d):
    """結算日＝每月第三個星期三；那天沒有日盤就順延到下一個有日盤的日子"""
    days = sorted(d[d.sess == 0].sd.unique())
    out = []
    for ym in sorted({x[:6] for x in days}):
        f = pd.Timestamp(ym + "01")
        w = f + pd.Timedelta(days=(2 - f.dayofweek) % 7 + 14)
        n = [x for x in days if x >= w.strftime("%Y%m%d")]
        if n and (pd.Timestamp(n[0]) - w).days <= 12:
            out.append(n[0])
    return set(out)


def bars(d, tf):
    """tf 分 K：各盤從開盤起算。e＝這根的最後一根 5 分 K 的位置（收盤時才知道）"""
    g = d.sid.to_numpy() * 10000 + d.k.to_numpy() // tf
    s = np.r_[0, np.where(np.diff(g))[0] + 1]
    e = np.r_[s[1:] - 1, len(d) - 1]
    h, l = np.maximum.reduceat(d.h.to_numpy(), s), np.minimum.reduceat(d.l.to_numpy(), s)
    v = np.add.reduceat(d.v.to_numpy(float), s)
    b = dict(s=s, e=e, o=d.o.to_numpy()[s], h=h, l=l, c=d.c.to_numpy()[e], v=v, k=(d.k.to_numpy()[s] // tf), sid=d.sid.to_numpy()[s], sess=d.sess.to_numpy()[s])
    b["atr"] = E.atr(h, l, b["c"])
    b["piv"] = E.zigzag(h, l, I.theta(h, l, b["c"], CFG[tf]))
    b["ci"] = np.array([p["ci"] for p in b["piv"]])
    return b


def vol_ratio(b, n=20):
    """這根的量 ÷ 過去 n 天「同一盤、同一時刻」的平均（不含今天）"""
    s = pd.Series(b["v"])
    key = b["sess"] * 1000 + b["k"]
    m = s.groupby(key).transform(lambda x: x.shift(1).rolling(n, min_periods=10).mean())
    return (s / m).to_numpy()


def flip(d):
    """上下顛倒（空單用同一套多單寫法）"""
    x = d.copy()
    x["o"], x["c"] = -d.o, -d.c
    x["h"], x["l"] = -d.l, -d.h
    return x


def sim(D, i, stop, exits, forced):
    """多單：第 i 根 5 分 K 開盤買。exits＝dict(ladder=[(觸發價,'c'|'h',新停損)…], tgt=, half=(價,新停損), maxn=)。
    同一根都碰到算停損；新停損從下一根起。回傳 (每口點數, 出場位置, 出場原因)"""
    o, h, l, c = D
    ent = o[i]
    if ent <= stop:
        return None
    end = min(i + exits["maxn"], forced[i], len(o) - 1)
    lad = [x for x in exits.get("ladder", [])]
    tgt, half, got = exits.get("tgt", np.inf), exits.get("half"), None
    for j in range(i, end + 1):
        if l[j] <= stop:
            p = min(stop, o[j]) if j > i else stop
            return _mix(got, p - ent), j, "停損" if p < ent else "移動停利"
        if half and got is None and h[j] >= half[0]:
            got = max(half[0], o[j]) - ent if j > i else half[0] - ent
            stop = max(stop, half[1])
        if h[j] >= tgt:
            p = max(tgt, o[j]) if j > i else tgt
            return _mix(got, p - ent), j, "目標"
        for tr, kind, ns in lad:
            if (c[j] if kind == "c" else h[j]) >= tr and ns < c[j]:
                stop = max(stop, ns)
    return _mix(got, c[end] - ent), end, "時間到"


def _mix(got, x):
    return x if got is None else (got + x) / 2
