"""B240：整段一起算的訊號 vs 網站原本的選股函式，隨機抽（股票, 日期）逐一比對（只用看過的 2021～2026 資料）。
抽法：每個策略抽 120 個「我說有」、120 個「我說沒有但接近」的，再加 200 個完全隨機。全部要一樣。"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

import stk as K

import scanner as SC  # noqa: E402
import scanner_course as CO  # noqa: E402
import course2 as C2  # noqa: E402

FN = {"S1": SC.screen_s1, "S2": SC.screen_s2, "S10": SC.screen_s10, "S_FBD": SC.screen_sfbd, "S_BIAS": CO.screen_bias, "S_BREAKBOTTOM": CO.screen_breakbottom, "S_KDJ_LOW": CO.screen_kdj_low,
      "S_RSI_OS": CO.screen_rsi_os, "S_RSI_HOT": CO.screen_rsi_hot, "S_STRONG": C2.screen_strong, "S_FIB": C2.screen_fib}
G = {}


def init():
    G["P"] = K.load(K.files_seen(), os.path.join(K.SEEN, "best", "data", "events.csv"), os.path.join(K.HERE, "data", "seen.npz"))


def one(a):
    s, seed = a
    P = G["P"]
    t = np.where(np.isfinite(P["C"][:, s]))[0]
    if len(t) < 300:
        return []
    o, h, l, c, v = (P[k][t, s] for k in "OHLCV")
    up = K.tick_floor(np.r_[np.nan, c[:-1]] * 1.1)[0]
    X = K.signals(o, h, l, c, v, c, up)
    df = pd.DataFrame(dict(date=P["dates"][t], open=o, high=h, low=l, close=c, volume=v))
    rng = np.random.default_rng(seed)
    out = []
    for k, f in FN.items():
        y = np.where(X[k][250:])[0] + 250
        z = [*rng.choice(y, min(2, len(y)), replace=False), *(np.clip(rng.choice(y, 1) + rng.choice([-2, -1, 1, 2]), 250, len(t) - 1) if len(y) else []), *rng.integers(250, len(t), 2)]
        for i in z:
            w = df.iloc[:i + 1].reset_index(drop=True)                      # 從頭到這天（跟整段算的起點一樣）
            r = bool(f({"x": w}, {}))
            m = bool(X[k][i])
            if k in ("S_STRONG", "S_FIB"):
                m = m and C2.pool_ok(w)
            out.append((k, P["sids"][s], P["dates"][t][i], m, r))
    return out


if __name__ == "__main__":
    init()
    P = G["P"]
    live = np.where((np.nanmean(P["V"], axis=0) > 500) & (np.isfinite(P["C"]).sum(axis=0) > 600))[0]
    pick = np.random.default_rng(3).choice(live, int(sys.argv[1]) if len(sys.argv) > 1 else 240, replace=False)
    with ProcessPoolExecutor(3, initializer=init) as ex:
        R = pd.DataFrame([r for x in ex.map(one, [(int(s), i) for i, s in enumerate(pick)], chunksize=8) for r in x], columns=["k", "sid", "date", "mine", "site"])
    R["same"] = R.mine == R.site
    print(R.groupby("k").agg(n=("same", "size"), 有訊號=("site", "sum"), 不同=("same", lambda x: int((~x).sum()))))
    print(R[~R.same].head(20).to_string())
