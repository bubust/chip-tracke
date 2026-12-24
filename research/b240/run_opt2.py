"""B240 考卷第二組：開考前在 2021～2026 挑出來的優化版（PLAN-stock.md 第 11 節）。python run_opt2.py seen｜exam"""
import json
import os
import sys

import numpy as np
import pandas as pd

import explore as X
import port as PT
import run_stk as M
import stk as K
from run_fut import bh, boot

NEAR = "離一年高點10%內"
E1, E2 = "戊 −15%/60天", "回落20%走"
TESTS = [("離高點10%內，隨便買", "ANY", True, E1), ("離高點10%內，隨便買", "ANY", True, E2), ("S1", "S1", False, E1), ("S1＋近高", "S1", True, E1), ("S1＋近高", "S1", True, E2), ("S2＋近高", "S2", True, E1), ("S2＋近高", "S2", True, E2),
         ("S10＋近高", "S10", True, E1), ("S10＋近高", "S10", True, E2), ("RSI鈍化＋近高", "S_RSI_HOT", True, E1), ("RSI鈍化＋近高", "S_RSI_HOT", True, E2), ("假跌破＋近高", "S_FBD", True, E1)]


def main(base):
    Z, O, H, L, C, F, lup, ldn = PT.data(base)
    dates, pool, near, sd = Z["dates"], Z["pool"], Z[f"F_{NEAR}"], Z["sd"]
    lo, hi = (np.searchsorted(dates, "20211001"), np.searchsorted(dates, "20261020")) if base == "seen" else (0, len(dates) - 2)
    ym, yr = np.array([int(d[:6]) for d in dates]), np.array([int(d[:4]) for d in dates])
    cut = 202403 if base == "seen" else 201512
    need = np.zeros(pool.shape, bool)
    for _, a, _, _ in TESTS:
        need |= Z[f"sig_{a}"] & pool
    G = {}
    for e in (E1, E2):
        stp, tgt, tr, mm, cap = PT.EXITS[e]
        R, Xt = PT.run(O, H, L, C, C, lup, ldn, pool, stp, tgt, tr, False, cap)
        G[e] = (R, Xt, *X.ctl(R, pool, sd, need, 20, 2411), X.ctl(R, pool & near, sd, need, 20, 2412)[0])
    rows = []
    for nm, a, nr, e in TESTS:
        R, Xt, A, W, A2 = G[e]
        q = Z[f"sig_{a}"] & pool
        q = X.pick(q & near if nr else q, R, Xt, lo, hi)
        t, s = np.where(q & np.isfinite(A))
        y, c = R[t, s], A[t, s]
        d = y - c
        m, l, h, p = boot(d, ym[t])
        yy = pd.Series(d).groupby(yr[t]).mean()
        g = np.isfinite(A2[t, s])
        m2 = boot((y - A2[t, s])[g], ym[t][g])
        rows.append(dict(name=nm, exit=e, n=len(t), win=(y > 0).mean() * 100, cwin=W[t, s].mean() * 100, y=y.mean() * 100, c=c.mean() * 100, d=m * 100, lo=l * 100, hi=h * 100, p=p, h1=d[ym[t] <= cut].mean() * 100, h2=d[ym[t] > cut].mean() * 100,
                         day=pd.Series(d).groupby(t).mean().mean() * 100, pos=f"{(yy > 0).sum()}/{len(yy)}", hold=(Xt[t, s] - t).mean(), vs_near=m2[0] * 100, vs_lo=m2[1] * 100, vs_hi=m2[2] * 100,
                         years={int(k): round(v * 100, 2) for k, v in yy.items()}))
    D = pd.DataFrame(rows)
    D["q"] = bh(D.p.to_numpy())
    D["ok"] = (D.lo > 0) & (D.q < .05) & (D.y > 0) & (D.h1 > 0) & (D.h2 > 0) & (D.day > 0) & (D.n >= 300)
    json.dump(D.to_dict("records"), open(os.path.join(K.HERE, "results", f"opt2_{base}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)
    pd.set_option("display.width", 250, "display.max_columns", 40, "display.unicode.east_asian_width", True)
    print(D.drop(columns=["years", "p"]).round(2).to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1])
