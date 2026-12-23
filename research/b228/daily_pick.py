"""日 K 級：練習 1999～2012 選、複選 2013～2019 留；對照＝同一段、同樣大方向（MA200 同一邊）的日子隨便挑一天，同一種出場"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import daily as D  # noqa: E402

x = D.load()
yr = np.array([int(d[:4]) for d in x.index])
SG, ma = D.sigs(x)
c = x.c.to_numpy(float)
side200 = np.where(c > ma[200], 1, -1)


def stat(v):
    return dict(n=len(v), ret=v.mean() * 100, win=(v > 0).mean(), t=v.mean() / v.std() * np.sqrt(len(v)), worst=v.min() * 100)


def score(nm, mode, hold, stop, y0, y1, K=20, seed=1):
    idx, sd = SG[nm]
    r = D.run(x, idx[(yr[idx] >= y0) & (yr[idx] <= y1)], sd, hold, mode, stop)
    if len(r) < 10:
        return None
    s = stat(r[:, 1])
    rng = np.random.default_rng(seed)
    al = np.where((yr >= y0) & (yr <= y1) & (np.arange(len(c)) > 210) & (np.arange(len(c)) < len(c) - 1))[0]
    pl = []
    for i in r[:, 0].astype(int):
        pool = al[side200[al] == side200[i]]
        for j in rng.choice(pool, K):
            q = D.run(x, np.array([j]), sd, hold, mode, stop)
            pl.append(q[0, 1])
    pl = np.array(pl)
    s.update(pret=pl.mean() * 100, pwin=(pl > 0).mean(), edge=s["ret"] - pl.mean() * 100)
    w, l = r[r[:, 1] > 0, 1], r[r[:, 1] <= 0, 1]
    s["be"] = -l.mean() / (w.mean() - l.mean()) if len(w) and len(l) else np.nan
    return s


if __name__ == "__main__":
    H = [("N", h) for h in (1, 2, 3, 5, 10, 20)] + [(m, h) for m in "UM" for h in (5, 10, 20)]
    rows = []
    for nm, (idx, sd) in SG.items():
        a = np.full((len(H), 3), np.nan)
        for i, (m, h) in enumerate(H):
            for j, st in enumerate((0, .02, .04)):
                r = D.run(x, idx[(yr[idx] >= 1999) & (yr[idx] <= 2012)], sd, h, m, st)
                if len(r) >= 60:
                    a[i, j] = stat(r[:, 1])["t"]
        if np.isfinite(a).sum() < 18:
            continue
        i, j = np.unravel_index(np.nanargmax(a), a.shape)
        rows.append((float(np.nanmean(a)), float((a[np.isfinite(a)] > 0).mean()), nm, H[i], (0, .02, .04)[j]))
    rows.sort(reverse=True)
    f = lambda s: "—" if not s else f"n{s['n']} 平均{s['ret']:.2f}% 勝率{s['win']:.0%}(打平{s['be']:.0%}) t{s['t']:.1f} 最慘{s['worst']:.1f}% 對照{s['pret']:.2f}% {s['pwin']:.0%}"   # noqa: E731
    for r in rows[:10]:
        print(f"全部出場平均t {r[0]:.2f} 正的 {r[1]:.0%}", r[2], r[3], "停損", r[4], "｜練習", f(score(r[2], *r[3], r[4], 1999, 2012)), "｜複選", f(score(r[2], *r[3], r[4], 2013, 2019)))
