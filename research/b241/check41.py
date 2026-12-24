"""B241：整段一起算的訊號 vs 網站原本的函式，隨機抽（股票, 日期）逐一比對（2021～2026，實際價格）。python check41.py 檔數"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

import sig41 as G
import stk as K

import best_strategy as BS  # noqa: E402
import course2 as C2  # noqa: E402
import rs_scan as RS  # noqa: E402
import scanner as SC  # noqa: E402
import scanner_course as CO  # noqa: E402

FN = {**{f"S1_{d}": (lambda p, n, d=d: SC.screen_s1(p, n, {"no_break_low_days": d})) for d in (10, 20, 60)}, "S1_SHORT": SC.screen_s1_short, "S5": SC.screen_s5, "S_THUNDER": SC.screen_sthunder_merged, "S_XIANREN": SC.screen_xianren,
      "S_WMACD": CO.screen_wmacd, "S_BB1": CO.screen_bb1, "S_GAP_BOTTOM": CO.screen_gap_bottom, "S_LIMIT_OPEN": None, "S_NBREAK": CO.screen_nbreak, "S_BEST": None, "S_DBREAK": C2.screen_dbreak,
      "S_W60_BREAK": CO.screen_w60_break, "S_MA_ALLDOWN": CO.screen_ma_alldown, "S_DANGER": CO.screen_danger, "S_KDJ_HIGH": CO.screen_kdj_high, "S_KDJ_DIV": CO.screen_kdj_div,
      "S_RS_STRONG": RS.screen_rs_strong, "S_RS_WEAK": RS.screen_rs_weak}
CUT = {"S_GAP_BOTTOM", "S_DANGER"}
D = {}


def init():
    z = np.load(os.path.join(K.HERE, "data", "seen.npz"))
    D["P"] = {k: z[k] for k in ("dates", "sids", *"OHLCV")}
    D["L"] = G.rs_legs(D["P"]["dates"])
    RS.set_index(pd.read_csv(G.TWII))


def one(a):
    s, seed = a
    P = D["P"]
    t = np.where(np.isfinite(P["C"][:, s]))[0]
    if len(t) < 350:
        return []
    o, h, l, c, v = (P[k][t, s] for k in "OHLCV")
    base = np.r_[np.nan, c[:-1]]
    up = K.tick_floor(base * 1.1)[0]
    X = G.signals(P["dates"][t], o, h, l, c, v, c, up, base, o, l)
    r, cr = G.rs_one(P["dates"][t], h, l, c, D["L"], t.astype(np.int64))
    v20 = K.sma(v, 20)
    X["S_RS_STRONG"], X["S_RS_WEAK"] = ((r == q) & (cr >= .5) & (c >= 10) & (v20 >= 500) for q in (1, -1))
    df = pd.DataFrame(dict(date=P["dates"][t], open=o, high=h, low=l, close=c, volume=v))
    rng, out = np.random.default_rng(seed), []
    A = BS._arrays(df)
    for k, f in FN.items():
        y = np.where(X[k][300:])[0] + 300
        z = [*rng.choice(y, min(2, len(y)), replace=False), *(np.clip(rng.choice(y, 1) + rng.choice([-2, -1, 1, 2]), 300, len(t) - 1) if len(y) else []), *rng.integers(300, len(t), 2)]
        for i in z:
            w = df.iloc[:i + 1].reset_index(drop=True)
            if k in CUT:
                w = w.tail(G.WIN).reset_index(drop=True)
            m = bool(X[k][i])
            if k == "S_LIMIT_OPEN":
                q = bool(C2.sig_limit_open(*C2.ohlcv(w), **C2.LIVE_PARAMS[k])[0][-1]) and c[i] >= 10
            elif k == "S_BEST":
                q = BS.signal_at(A, i)
                m = m and BS.liquid(A, i) and not BS.gap_guard(A, i)
            else:
                q = bool(f({"1x": w}, {}))
            if k == "S_DBREAK":
                m = m and C2.pool_ok(w)
            out.append((k, P["sids"][s], P["dates"][t][i], m, q))
    return out


if __name__ == "__main__":
    z = np.load(os.path.join(K.HERE, "data", "seen.npz"))
    live = np.where((np.nanmean(z["V"], axis=0) > 500) & (np.isfinite(z["C"]).sum(axis=0) > 600))[0]
    pk = np.random.default_rng(41).choice(live, int(sys.argv[1]) if len(sys.argv) > 1 else 200, replace=False)
    with ProcessPoolExecutor(5, initializer=init) as ex:
        R = pd.DataFrame([r for x in ex.map(one, [(int(s), i) for i, s in enumerate(pk)], chunksize=5) for r in x], columns=["k", "sid", "date", "mine", "site"])
    R["same"] = R.mine == R.site
    print(R.groupby("k").agg(n=("same", "size"), 有訊號=("site", "sum"), 不同=("same", lambda x: int((~x).sum()))).to_string())
    print(R[~R.same].head(25).to_string())
