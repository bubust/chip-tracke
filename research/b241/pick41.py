"""B241 做多：輪流驗、挑最後做法、算成績（規則見 PLAN.md）。python pick41.py"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd

import run41 as Q
from run41 import COMMON, EN, SG, SITE

sys.path.insert(0, os.path.join(Q.HERE, "..", "b240"))
from run_fut import bh, boot  # noqa: E402

BL = ["甲", "乙", "丙"]


class Eval:
    """任何做法在任一段的帳戶成績（可指定跑幾次）、每筆交易"""
    def __init__(self):
        self.D, self.c = {}, {}
        for base in ("exam", "seen"):
            B, sig, F, M = Q.load(base)
            d = dict(sig=sig, F=F, R=np.asarray(M[0]), X=np.asarray(M[1]), A=np.asarray(M[2]), W=np.load(os.path.join(Q.DD, f"W_{base}.npy"), mmap_mode="r"), O=B["O"], FF=B["F"], dates=B["dates"], sids=B["sids"], n={})
            for b, lo, hi in Q.blocks(base, B["dates"]):
                self.D[b] = (d, lo, hi)

    def m(self, b, k, f):
        d = self.D[b][0]
        m = d["sig"](k)
        for x in f:
            m = m & d["F"][x]
        return m

    def acc(self, b, k, f, es, seeds):
        d, lo, hi = self.D[b]
        miss = [e for e in es if (b, k, f, e, seeds) not in self.c]
        if miss:
            p, c = Q.csr(self.m(b, k, f))
            g, r = Q.accounts(p, c, d["R"], d["X"], d["O"], d["FF"], np.array([EN.index(e) for e in miss]), lo, hi, Q.years(d["dates"], lo, hi), seeds, 10)
            for i, e in enumerate(miss):
                self.c[b, k, f, e, seeds] = (float(np.median(g[i])), float(np.median(r[i])), float(np.percentile(g[i], 10)), float(np.percentile(g[i], 90)))
        return [self.c[b, k, f, e, seeds] for e in es]

    def trades(self, b, k, f, e):
        import explore as XP
        d, lo, hi = self.D[b]
        i = EN.index(e)
        t, s = np.where(XP.pick(self.m(b, k, f), d["R"][i], d["X"][i], lo, hi) & np.isfinite(d["A"][i]))
        return pd.DataFrame(dict(b=b, ym=[int(x[:6]) for x in d["dates"][t]], y=d["R"][i][t, s].astype(float), c=d["A"][i][t, s].astype(float), w=d["W"][i][t, s].astype(float), hold=d["X"][i][t, s] - t))


def choose(G, k, tr, ev):
    """訓練段 tr 合格的前 40 名（8 次）→ 各跑 100 次 → 最好的"""
    g = G[(G.k == k) & G.b.isin(tr)]
    g = g[(g.n >= 100) & (g.d > 0) & (g.mdd >= -.5)]
    a = g.groupby(["f", "e"]).agg(c=("cagr", "mean"), nb=("b", "size")).query("nb == @tr.__len__()").sort_values("c", ascending=False).head(40)
    best = None
    for f, z in a.reset_index().groupby("f"):
        ff = tuple(f.split("＋")) if f else ()
        es = list(z.e)
        r = np.array([[x[:2] for x in ev.acc(b, k, ff, es, 100)] for b in tr])                     # 段 × 賣法 ×（年報酬, 最慘）
        for i, e in enumerate(es):
            if r[:, i, 1].min() >= -.5 and (best is None or r[:, i, 0].mean() > best[0]):
                best = (r[:, i, 0].mean(), ff, e)
    return best


def report(T):
    if len(T) < 30:                                                      # 例：抄底策略＋離高點 10% 內，本來就不會有
        return None
    d = (T.y - T.c).to_numpy()
    m, l, h, p = boot(d, T.ym.to_numpy())
    return dict(n=len(T), win=(T.y > 0).mean() * 100, cwin=T.w.mean() * 100, y=T.y.mean() * 100, c=T.c.mean() * 100, d=m * 100, lo=l * 100, hi=h * 100, p=p, hold=T.hold.mean(), byb={b: round(float((q.y - q.c).mean()) * 100, 2) for b, q in T.groupby("b")})


def main():
    t0 = time.time()
    G = pd.concat([pd.read_pickle(os.path.join(Q.DD, f"grid_{b}.pkl")) for b in ("exam", "seen")])
    ev, rows = Eval(), []
    A = lambda b, k, f, e: ev.acc(b, k, f, [e], 200)[0]
    for k in SG:
        r = dict(k=k)
        oos, T = {}, []
        for b in BL:
            z = choose(G, k, [x for x in BL if x != b], ev)
            if z is None:
                oos[b] = dict(f=None, e=None, cagr=0., mdd=0.)
                continue
            a = A(b, k, z[1], z[2])
            oos[b] = dict(f="＋".join(z[1]), e=z[2], train=z[0], cagr=a[0], mdd=a[1])
            T.append(ev.trades(b, k, z[1], z[2]))
        r["oos"] = oos
        r["oos_stat"] = report(pd.concat(T)) if T and sum(map(len, T)) >= 100 else None
        for nm, (f, e) in (("common", COMMON), ("site", SITE)):
            r[nm] = {b: dict(zip(("cagr", "mdd"), A(b, k, f, e))) for b in BL}
            r[nm + "_stat"] = report(pd.concat([ev.trades(b, k, f, e) for b in BL]))
        z = choose(G, k, BL, ev)
        if z:
            r["final"] = dict(f="＋".join(z[1]), e=z[2], **{b: dict(zip(("cagr", "mdd"), A(b, k, z[1], z[2]))) for b in BL})
            r["final_stat"] = report(pd.concat([ev.trades(b, k, z[1], z[2]) for b in BL]))
            r["final_any"] = {b: dict(zip(("cagr", "mdd"), A(b, "ANY", z[1], z[2]))) for b in BL}               # 隨便買、同樣條件同樣賣法
        rows.append(r)
        print(k, {b: (oos[b]["f"], oos[b]["e"], round(oos[b]["cagr"] * 100, 1)) for b in BL}, round(time.time() - t0), flush=True)
    ok = [r for r in rows if r["oos_stat"]]
    for r, q in zip(ok, bh(np.array([r["oos_stat"]["p"] for r in ok]))):
        r["oos_stat"]["q"] = float(q)
    json.dump(rows, open(os.path.join(Q.HERE, "results", "long.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()
