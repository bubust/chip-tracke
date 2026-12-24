"""B240 考卷第三組：權證小哥公開寫過的規則（PLAN-stock.md 第 12 節）。python run_opt3.py seen｜exam [inst]
inst＝投信那條（要法人資料，2012-05 起）"""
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

E1, E2 = "戊 −15%/60天", "跌破月線"


def rules(Z, C):
    f = pd.DataFrame(C).ffill()
    m = f.rolling(20).mean()
    s = f.rolling(20).std(ddof=0)
    up, bw = m + 2 * s, 4 * s / m
    slope = m / m.shift(1) - 1
    wing = up / up.shift(1) - 1
    with np.errstate(invalid="ignore"):
        opened = (f > up) & (wing >= .01) & (slope > 0)
        return {"帶寬 ≤5% 後開布林": (opened & (bw.shift(1) <= .05)).to_numpy(), "帶寬 ≤10% 後開布林": (opened & (bw.shift(1) <= .10)).to_numpy(),
                "月線陡（≥1%）、股價靠近月線（0～3%）": ((slope >= .01) & (f >= m) & (f <= m * 1.03)).to_numpy()}


def main(base, inst):
    Z, O, H, L, C, F, lup, ldn = PT.data(base)
    dates, pool, sd = Z["dates"], Z["pool"], Z["sd"]
    lo, hi = (np.searchsorted(dates, "20211001"), np.searchsorted(dates, "20261020")) if base == "seen" else (0, len(dates) - 2)
    ym, yr = np.array([int(d[:6]) for d in dates]), np.array([int(d[:4]) for d in dates])
    cut = 202403 if base == "seen" else 201512
    if inst:
        P = dict(np.load(os.path.join(K.HERE, "data", f"{base}.npz")))
        d = os.path.join(K.HERE, "data", "inst") if base == "exam" else os.path.join(K.SEEN, "b82", "data", "inst")
        net, t2, have = M.trust(P, d)
        with np.errstate(invalid="ignore", divide="ignore"):
            sg = {"投信連買 2 天＋佔成交量 ≥10%": (t2 >= 2) & (net / 1000 / P["V"] >= .10)}
        lo = max(lo, int(np.where(have)[0][0]) + 2)
        cut = 202403 if base == "seen" else 201612
    else:
        sg = rules(Z, C)
    need = np.zeros(pool.shape, bool)
    for q in sg.values():
        need |= q & pool
    ma20 = np.column_stack([pd.Series(C[:, s]).dropna().rolling(20).mean().reindex(range(len(C))).to_numpy() for s in range(C.shape[1])])
    rows = []
    for e in (E1, E2):
        stp, tgt, tr, mm, cap = PT.EXITS[e]
        R, Xt = PT.run(O, H, L, C, ma20, lup, ldn, pool, stp, tgt, tr, mm > 0, cap)
        A, W = X.ctl(R, pool, sd, need, 20, 2413)
        for nm, q in sg.items():
            t, s = np.where(X.pick(q & pool, R, Xt, lo, hi) & np.isfinite(A))
            if len(t) < 30:
                print(nm, "只有", len(t), "筆")
                continue
            y, d = R[t, s], R[t, s] - A[t, s]
            m, l, h, p = boot(d, ym[t])
            yy = pd.Series(d).groupby(yr[t]).mean()
            rows.append(dict(name=nm, exit=e, n=len(t), win=(y > 0).mean() * 100, cwin=W[t, s].mean() * 100, y=y.mean() * 100, c=A[t, s].mean() * 100, d=m * 100, lo=l * 100, hi=h * 100, p=p, h1=d[ym[t] <= cut].mean() * 100, h2=d[ym[t] > cut].mean() * 100,
                             day=pd.Series(d).groupby(t).mean().mean() * 100, pos=f"{(yy > 0).sum()}/{len(yy)}", hold=(Xt[t, s] - t).mean()))
    D = pd.DataFrame(rows)
    D["q"] = bh(D.p.to_numpy())
    D["ok"] = (D.lo > 0) & (D.q < .05) & (D.y > 0) & (D.h1 > 0) & (D.h2 > 0) & (D.day > 0) & (D.n >= 300)
    json.dump(D.to_dict("records"), open(os.path.join(K.HERE, "results", f"opt3_{base}{'_inst' if inst else ''}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)
    pd.set_option("display.width", 250, "display.max_columns", 40, "display.unicode.east_asian_width", True)
    print(D.drop(columns=["p"]).round(2).to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1], "inst" in sys.argv)
