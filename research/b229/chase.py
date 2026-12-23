"""「一追就反向」是不是真的（只描述）：進場後先順著走 0.5U，還是先反向 0.5U；30 分鐘內最多逆向多少。
突破追＝5 分 K 收盤第一次越過前一個高／低點；轉折後＝同一個轉折確認（1U）那一刻、第一次拉回轉向那一刻。→ results/chase.json"""
import json
import os
import sys

import numpy as np
from numba import njit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import turn as T  # noqa: E402

b = T.L.load()
cx = T.ctx(b)
sg = T.signals(cx)


@njit(cache=True)
def race(o, h, l, i, s, u, a):
    """先碰到 +aU 回 1、先碰到 −aU 回 0（同一根都碰到算反向）；30 分鐘最大逆向、順向（比例）"""
    n = len(o)
    w, mae, mfe = np.full(len(i), np.nan), np.zeros(len(i)), np.zeros(len(i))
    for k in range(len(i)):
        j = i[k] + 1
        if j + 300 >= n:
            continue
        e = o[j]
        for q in range(j, j + 300):
            up, dn = (h[q], l[q]) if s[k] > 0 else (l[q], h[q])
            if q < j + 6:
                mfe[k], mae[k] = max(mfe[k], s[k] * (up / e - 1)), max(mae[k], -s[k] * (dn / e - 1))
            if np.isnan(w[k]):
                if s[k] * (dn / e - 1) <= -a * u[k]:
                    w[k] = 0
                elif s[k] * (up / e - 1) >= a * u[k]:
                    w[k] = 1
            elif q >= j + 6:
                break
    return w, mae, mfe


def breakout(tf):
    p = cx["P"][tf]
    al = np.arange(len(b.c))
    k = np.searchsorted(p["at"], al, side="right") - 1
    ok = k >= 8
    d = -p["t"][np.maximum(k, 0)]
    lv = p["p"][np.maximum(k - 1, 0)]
    m = np.where(ok & (d * (b.c - lv) > 0))[0]
    _, f = np.unique(k[m], return_index=True)
    q = np.sort(m[f])
    return q, d[q], p["U"][q]


rng, out = np.random.default_rng(3), []
key = b.slot * 2 + b.sess
for tf in (15, 30):
    S = {"突破前高／跌破前低就追": breakout(tf), "轉折確認（1U）就進": tuple(sg[f"{tf}分早抓1U"][k] for k in ("i", "sd", "u")), "轉折後第一次拉回、轉向才進": tuple(sg[f"{tf}分等拉回0.5轉向"][k] for k in ("i", "sd", "u"))}
    s = sg[f"{tf}分早抓1U"]
    m = s["F"]["d60"] > 0
    S["轉折確認、跟 60 分同方向"] = tuple(s[k][m] for k in ("i", "sd", "u"))
    for nm, (i, sd, u) in S.items():
        m = b.date[i] >= "2021-07-01"
        i, sd, u = i[m].astype(np.int64), sd[m].astype(np.int64), u[m]
        w, mae, mfe = race(b.o, b.h, b.l, i, sd, u, .5)
        J = np.array([rng.choice(np.where(key == key[z])[0]) for z in rng.choice(i, 1500)])
        r, _, _ = race(b.o, b.h, b.l, J.astype(np.int64), rng.choice(sd, 1500), rng.choice(u, 1500), .5)
        o = {"tf": tf, "how": nm, "n": len(i), "first_win": float(np.nanmean(w)), "rand": float(np.nanmean(r)), "se": float(np.nanstd(w) / np.sqrt(len(w))), "mae30": float(np.median(mae) * T.L.P0), "mfe30": float(np.median(mfe) * T.L.P0), "half": float(np.median(u) * .5 * T.L.P0)}
        out.append(o)
        print(tf, "分", nm, f"{o['n']} 次：先順著走 {o['half']:.0f} 點 {o['first_win']:.1%}（±{1.96 * o['se']:.1%}），隨便進場 {o['rand']:.1%}；30 分鐘內最多逆向 {o['mae30']:.0f} 點、順向 {o['mfe30']:.0f} 點")
json.dump(out, open(os.path.join(HERE, "results", "chase.json"), "w"), ensure_ascii=False, indent=1)
