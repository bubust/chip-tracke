"""B241 籌碼型 4 個策略（只有 2021-10～2026-10 有資料）。python chip41.py［exam］：算訊號＋跟網站函式比對"""
import os
import sys
import time

import numpy as np
import pandas as pd

import run41 as Q
import stk as K
from stk import lag, rmax, rmin, sma

import chip_course as CC  # noqa: E402

SRC = os.path.join(K.SEEN, "b82", "data")
KEYS = ["S_TRUST5", "S_SHORT_UP", "S_SHORT_EBB", "S_TRUST_DUMP"]


def table(P, kind, col, src=SRC):
    """日期×股票；表上沒有＝NaN（網站也是跳過那天）"""
    A = np.full(P["C"].shape, np.nan)
    for t, d in enumerate(P["dates"]):
        for m in ("tw", "tp"):
            f = os.path.join(src, kind, f"{d}.{m}.csv.gz")
            if os.path.exists(f):
                q = pd.read_csv(f, dtype={"stock_id": str}, usecols=["stock_id", col])
                q = q[q.stock_id.isin(P["set"])].drop_duplicates("stock_id")
                A[t, np.searchsorted(P["sids"], q.stock_id)] = pd.to_numeric(q[col])
    return A


def one(day, h, l, c, tr, sh):
    """day＝日曆天序號；tr＝投信買賣超；sh＝融券餘額。只看最近 30 個日曆天有資料的列"""
    n = len(c)
    S = {k: np.zeros(n, bool) for k in KEYS}
    with np.errstate(invalid="ignore"):
        m5, m10, m20, h60, l60 = sma(c, 5), sma(c, 10), sma(c, 20), rmax(h, 60), rmin(l, 60)
        strong = (m5 > m10) & (m10 > m20) & (c >= h60 * .85)
        flat = (np.abs(c / lag(c) - 1) <= .035) & (l >= m5 * .995) & (lag(l) >= lag(m5) * .995) & (c >= m5)
    ti, si = np.where(np.isfinite(tr))[0], np.where(np.isfinite(sh))[0]
    for t in range(59, n):
        if c[t] < 10:
            continue
        if strong[t] or c[t] >= h60[t] * .85:
            a, b = np.searchsorted(day[ti], day[t] - 30), np.searchsorted(ti, t, side="right")
            v = tr[ti[a:b]]
            if len(v) and (v[-1] > 0 or v[-1] < 0):
                q = 0
                sg = np.sign(v[-1])
                while q < len(v) and np.sign(v[-1 - q]) == sg:
                    q += 1
                if sg > 0 and q >= 3 and strong[t] and flat[t] and abs(c[t] - c[t - 1]) / min(c[t], c[t - 1]) <= .03:
                    S["S_TRUST5"][t] = True
                if sg < 0 and q >= 3 and v[:-q][v[:-q] > 0].sum() > 0 and c[t] / l60[t] - 1 >= .2 and c[t] >= h60[t] * .9:
                    S["S_TRUST_DUMP"][t] = True
            a, b = np.searchsorted(day[si], day[t] - 30), np.searchsorted(si, t, side="right")
            v = sh[si[a:b]]
            if len(v) >= 6:
                S["S_SHORT_UP"][t] = strong[t] and v[-1] - v[-6] >= 200 and v[-1] >= max(v[-6], 1) * 1.3
                pk = v[-10:].max()
                S["S_SHORT_EBB"][t] = v[-1] < v[-2] < v[-3] < v[-4] and pk >= 300 and v[-1] <= pk * .85 and c[t] >= h60[t] * .85
    return S


def build(base="seen"):
    z = np.load(os.path.join(K.HERE, "data", f"{base}.npz"))
    P = {k: z[k] for k in z.files}
    P["set"] = set(P["sids"])
    if base == "exam":                                                            # 2012-05～2021-07 只有投信買賣超、沒有融券（補充三）
        tr, sh = table(P, "inst", "trust", os.path.join(K.HERE, "data")), np.full(P["C"].shape, np.nan)
    else:
        tr, sh = table(P, "inst", "trust"), table(P, "margin", "short")
    day = (pd.to_datetime(pd.Series(P["dates"])) - pd.Timestamp("2000-01-01")).dt.days.to_numpy()
    Z = {k: np.zeros(P["C"].shape, bool) for k in KEYS}
    rng, chk = np.random.default_rng(9), []
    for s in range(len(P["sids"])):
        t = np.where(np.isfinite(P["C"][:, s]))[0]
        if len(t) < 121:
            continue
        h, l, c = (P[k][t, s] for k in "HLC")
        g = P["G"][t, s] / P["G"][t[-1], s]
        X = one(day[t], h * g, l * g, c * g, tr[t, s], sh[t, s])
        for k in KEYS:
            Z[k][t, s] = X[k]
        if (g == g[-1])[-300:].all() and rng.random() < .5 and len(t) > 400:                        # 最近 300 根沒有除權息的，拿來跟網站函式比
            for k in KEYS:
                y = np.where(X[k][-290:])[0] + len(t) - 290
                for i in [*rng.choice(y, min(2, len(y)), replace=False), *rng.integers(len(t) - 290, len(t), 2)]:
                    df = pd.DataFrame(dict(date=P["dates"][t[:i + 1]], open=P["O"][t[:i + 1], s], high=h[:i + 1], low=l[:i + 1], close=c[:i + 1], volume=P["V"][t[:i + 1], s])).tail(80).reset_index(drop=True)
                    a = sh if "SHORT" in k else tr
                    ser = [(d, a[j, s]) for j, d in zip(t[:i + 1], day[t[:i + 1]]) if d >= day[t[i]] - 30 and np.isfinite(a[j, s])]
                    fn = {"S_TRUST5": CC.screen_trust5, "S_TRUST_DUMP": CC.screen_trust_dump, "S_SHORT_UP": CC.screen_short_up, "S_SHORT_EBB": CC.screen_short_ebb}[k]
                    r = bool(fn({"x": ser}, lambda _: df, {}, {})) if ser else False
                    chk.append((k, P["sids"][s], P["dates"][t[i]], bool(X[k][i]), r))
    R = pd.DataFrame(chk, columns=["k", "sid", "date", "mine", "site"])
    R["diff"] = R.mine != R.site
    print(R.groupby("k").agg(n=("diff", "size"), 有訊號=("site", "sum"), 不同=("diff", "sum")).to_string())
    print(R[R["diff"]].head(10).to_string())
    np.savez_compressed(os.path.join(Q.DD, "sig_chip.npz" if base == "seen" else "sig_chip_exam.npz"), **Z)
    print({k: int(v.sum()) for k, v in Z.items()})


if __name__ == "__main__":
    t0 = time.time()
    build("exam" if "exam" in sys.argv else "seen")
    print(round(time.time() - t0), "秒")
