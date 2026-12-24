"""B241 籌碼型做多 2 個：2021-10～2026-10 對半輪流驗。python chipgrid.py"""
import json
import os

import numpy as np
import pandas as pd

import pick41 as P
import run41 as Q

B, sig, F, M = Q.load("seen")
R, X, A = (np.asarray(m) for m in M)
N = np.load(os.path.join(Q.DD, "sig_chip.npz"))
dates, pool = B["dates"], B["pool"]
at = lambda d: int(np.searchsorted(dates, d))
BK = {"丙1": (at("20211001"), at("20240401") - 1), "丙2": (at("20240401"), at("20261020"))}
W = np.load(os.path.join(Q.DD, "W_seen.npy"), mmap_mode="r")
O, FF = B["O"], B["F"]
rows, C = [], {}
for k in ("S_TRUST5", "S_SHORT_UP"):
    for fs in Q.FS:
        m = N[k] & pool
        for f in fs:
            m = m & F[f]
        C[k, "＋".join(fs)] = m
        p, c = Q.csr(m)
        for b, (lo, hi) in BK.items():
            if p[hi + 1] - p[lo] < 60:
                continue
            es = np.arange(len(Q.EX))
            st = Q.stats(p, c, R, X, A, es, lo, hi)
            g, d = Q.accounts(p, c, R, X, O, FF, es, lo, hi, Q.years(dates, lo, hi), 8, 10)
            rows += [(k, "＋".join(fs), Q.EN[e], b, *st[e], np.median(g[e]), np.median(d[e])) for e in es]
G = pd.DataFrame(rows, columns=["k", "f", "e", "b", "n", "win", "y", "d", "cagr", "mdd"])


def acc(k, f, e, b, n=200):
    p, c = Q.csr(C[k, f])
    lo, hi = BK[b]
    g, d = Q.accounts(p, c, R, X, O, FF, np.array([Q.EN.index(e)]), lo, hi, Q.years(dates, lo, hi), n, 10)
    return round(float(np.median(g)) * 100, 1), round(float(np.median(d)) * 100, 1)


out = {}
for k in ("S_TRUST5", "S_SHORT_UP"):
    o = {}
    for b in BK:
        t = "丙2" if b == "丙1" else "丙1"
        g = G[(G.k == k) & (G.b == t) & (G.n >= 100) & (G.d > 0) & (G.mdd >= -.5)].sort_values("cagr", ascending=False).head(40)
        best = max(((acc(k, f, e, t, 100), f, e) for f, e in zip(g.f, g.e)), key=lambda x: x[0][0])
        o[b] = dict(f=best[1], e=best[2], acc=acc(k, best[1], best[2], b))
    cm = {b: acc(k, "離高點10%內", "停損15%、60天", b) for b in BK}
    st = {b: acc(k, "", "停損8%、停利25%", b) for b in BK}
    i = Q.EN.index("停損15%、60天")
    import explore as XP
    t, s = np.where(XP.pick(C[k, "離高點10%內"], R[i], X[i], BK["丙1"][0], BK["丙2"][1]) & np.isfinite(A[i]))
    r = P.report(pd.DataFrame(dict(b=np.where(t < BK["丙2"][0], "丙1", "丙2"), ym=[int(x[:6]) for x in dates[t]], y=R[i][t, s].astype(float), c=A[i][t, s].astype(float), w=W[i][t, s].astype(float), hold=X[i][t, s] - t)))
    out[k] = dict(oos=o, common=cm, site=st, common_stat=r)
    print(k, "\n 輪流驗", o, "\n 共用", cm, "\n 原本", st, "\n 共用每筆", {a: (round(v, 2) if isinstance(v, float) else v) for a, v in r.items()})
print("隨便買共用", {b: [round(float(np.median(z)) * 100, 1) for z in Q.accounts(*Q.csr(pool & F["離高點10%內"]), R, X, O, FF, np.array([Q.EN.index("停損15%、60天")]), *BK[b], Q.years(dates, *BK[b]), 200, 10)] for b in BK})
json.dump(out, open(os.path.join(Q.HERE, "results", "chip.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)
