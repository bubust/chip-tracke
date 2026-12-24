"""B240 開考前的優化：在看過的 2021-10～2026-10，每個策略 × 出場 × 加條件全部試一遍，挑最穩的寫進考卷（PLAN-stock.md 第 11 節）。
每筆跟「同一天、波動差不多、隨機 20 檔」比。python explore.py"""
import itertools
import os
import sys
import time

import numpy as np
import pandas as pd
from numba import njit, prange

import run_stk as M
import stk as K
from run_fut import boot

EX = {**{k: M.EX[k] for k in ("甲", "乙", "丙", "丁")}, "戊": (.15, 9., 60), "己": (.10, .50, 120)}          # 戊＝停損15%、不停利、60 天；己＝停損10%、停利50%、120 天


@njit(parallel=True, cache=True)
def ctl(R, ok, sd, need, k, seed):
    """每個訊號格：同一天、波動 0.8～1.2 倍、隨機 k 檔的平均報酬和勝率"""
    T, S = R.shape
    A, W = np.full((T, S), np.nan), np.full((T, S), np.nan)
    for t in prange(T):
        if not need[t].any():
            continue
        np.random.seed(seed + t)
        c = np.where(ok[t] & np.isfinite(R[t]) & np.isfinite(sd[t]))[0]
        if len(c) < 2:
            continue
        c = c[np.argsort(sd[t][c])]
        v = sd[t][c]
        for s in np.where(need[t])[0]:
            a, b = np.searchsorted(v, .8 * sd[t, s]), np.searchsorted(v, 1.2 * sd[t, s], side="right")
            if b - a < 2:
                continue
            m = w = n = 0.
            for _ in range(k * 3):
                j = c[a + np.random.randint(b - a)]
                if j != s:
                    m += R[t, j]
                    w += R[t, j] > 0
                    n += 1
                    if n >= k:
                        break
            A[t, s], W[t, s] = m / n, w / n
    return A, W


@njit(cache=True)
def pick(sig, R, X, lo, hi):
    """同一檔一次只抱一筆"""
    T, S = sig.shape
    out = np.zeros((T, S), np.bool_)
    for s in range(S):
        end = -1
        for t in range(lo, hi + 1):
            if sig[t, s] and t >= end and np.isfinite(R[t, s]):
                out[t, s] = True
                end = X[t, s]
    return out


def prep(base):
    """價格、訊號、出場結果、對照、加條件全部算好存檔（base＝seen｜exam）"""
    f = os.path.join(K.HERE, "data", f"{base}_prep.npz")
    t0 = time.time()
    if os.path.exists(f):
        z = np.load(f)
        return {k: z[k] for k in z.files}
    P = K.load(K.files_seen() if base == "seen" else K.files_exam(), os.path.join(K.SEEN, "best", "data", "events.csv") if base == "seen" else os.path.join(K.HERE, "data", "ev", "events_old.csv"),
               os.path.join(K.HERE, "data", f"{base}.npz"))
    sig, pool, lup, ldn, tv = K.panel_par(P, os.path.join(K.HERE, "data", f"{base}.npz"))
    O, H, L, C = (P[k] * P["G"] for k in "OHLC")
    Z = {"dates": P["dates"], "sids": P["sids"], "pool": pool, "tv": tv}
    Z.update({f"sig_{k}": v for k, v in sig.items()})
    f_ = pd.DataFrame(C).ffill()
    ret = f_.pct_change(fill_method=None).to_numpy()
    sd = pd.DataFrame(ret).rolling(20, min_periods=15).std().to_numpy()
    Z["sd"] = sd
    allneed = np.zeros(pool.shape, bool)
    for k in M.STR:
        allneed |= sig[k]
    allneed &= pool
    rng = np.random.default_rng(5)
    base_ = pool & (rng.random(pool.shape) < 10 / np.maximum(pool.sum(axis=1), 1)[:, None])            # 「隨便買」：每天隨機 10 檔
    Z["sig_ANY"] = base_
    allneed |= base_
    for e, a in EX.items():
        R, X = M.ma10_exit(P, O, H, L, C, lup, ldn, pool) if e == "丁" else K.outcomes(O, H, L, C, lup, ldn, pool, *a)
        A, W = ctl(R, pool, sd, allneed, 20, 77)
        Z.update({f"R_{e}": R, f"X_{e}": X, f"A_{e}": A, f"W_{e}": W})
    ix = M.index(base, P["dates"])
    m60 = ix.rolling(60).mean()
    ma = lambda n: f_.rolling(n, min_periods=n).mean().to_numpy()
    m20, mm60, m120 = ma(20), ma(60), ma(120)
    with np.errstate(invalid="ignore"):
        r60, r120 = f_.pct_change(60, fill_method=None).to_numpy(), f_.pct_change(120, fill_method=None).to_numpy()
        rk = lambda x: pd.DataFrame(np.where(pool, x, np.nan)).rank(axis=1, pct=True).to_numpy()
        hi = pd.DataFrame(H).ffill().rolling(250, min_periods=120).max().to_numpy()
        v20 = pd.DataFrame(P["V"]).rolling(20, min_periods=10).mean().to_numpy()
        br = np.nansum(np.where(pool, C > mm60, 0), axis=1) / np.maximum(pool.sum(axis=1), 1)
        day = lambda x: np.repeat(np.asarray(x, bool)[:, None], pool.shape[1], axis=1)
        up60 = mm60 > pd.DataFrame(mm60).shift(5).to_numpy()
        Fz = {"大盤在季線上": day(ix > m60), "大盤在季線下": day(ix <= m60), "大盤季線往上": day(m60 > m60.shift(5)), "過半股票在季線上": day(br >= .5), "三成以下在季線上": day(br < .3),
              "近60天漲幅前20%": rk(r60) >= .8, "近120天漲幅前20%": rk(r120) >= .8, "近120天漲幅前10%": rk(r120) >= .9, "近120天漲幅後50%": rk(r120) < .5,
              "離一年高點10%內": C >= hi * .9, "成交金額前20%": rk(tv) >= .8, "成交金額前一半": rk(tv) >= .5, "成交金額後一半": rk(tv) < .5,
              "波動小的三分之一": rk(sd) <= 1 / 3, "波動大的三分之一": rk(sd) >= 2 / 3, "當天量2倍以上": P["V"] >= 2 * v20, "當天量不到1.5倍": P["V"] < 1.5 * v20,
              "離月線10%內": C <= m20 * 1.1, "季線往上": up60, "站上半年線": C > m120, "當天漲5%以上": ret >= .05, "當天漲不到3%": ret < .03}
    Z.update({f"F_{k}": v & pool for k, v in Fz.items()})
    np.savez(f, **Z)
    print("準備好", base, round(time.time() - t0), "秒")
    return Z


def stat(Z, sg, e, lo, hi, ym, yr, full=False):
    R, X, A, W = (Z[f"{k}_{e}"] for k in "RXAW")
    q = pick(sg & Z["pool"], R, X, lo, hi)
    t, s = np.where(q)
    y, a = R[t, s], A[t, s]
    g = np.isfinite(a)
    t, y, a, w = t[g], y[g], a[g], W[t[g], s[g]]
    if len(t) < 60:
        return None
    d = y - a
    yy = pd.Series(d).groupby(yr[t]).mean()
    mid = np.median(ym[lo:hi + 1])
    r = dict(n=len(t), win=(y > 0).mean() * 100, cwin=w.mean() * 100, y=y.mean() * 100, c=a.mean() * 100, d=d.mean() * 100, day=pd.Series(d).groupby(t).mean().mean() * 100,
             h1=d[ym[t] <= mid].mean() * 100, h2=d[ym[t] > mid].mean() * 100, pos=int((yy > 0).sum()), yrs=len(yy), dw=((y > 0).mean() - w.mean()) * 100)
    if full:
        m, a1, b1, p = boot(d, ym[t], n=2000 if full == 2 else 500)
        r.update(lo=a1 * 100, hi=b1 * 100, p=p)
    return r


if __name__ == "__main__":
    t0 = time.time()
    Z = prep("seen")
    dates = Z["dates"]
    lo, hi = np.searchsorted(dates, "20211001"), np.searchsorted(dates, "20261020")
    ym, yr = np.array([int(d[:6]) for d in dates]), np.array([int(d[:4]) for d in dates])
    F = [k[2:] for k in Z if k.startswith("F_")]
    combos = [()] + [(f,) for f in F] + [c for c in itertools.combinations(F, 2)]
    rows = []
    for a in [*M.STR, "ANY"]:
        base = Z[f"sig_{a}"] & Z["pool"]
        for c in combos:
            sg = base
            for f in c:
                sg = sg & Z[f"F_{f}"]
            if sg[lo:hi + 1].sum() < 300:
                continue
            for e in EX:
                r = stat(Z, sg, e, lo, hi, ym, yr)
                if r:
                    rows.append(dict(a=a, f="＋".join(c), k=len(c), e=e, **r))
        print(a, len(rows), round(time.time() - t0), flush=True)
    T = pd.DataFrame(rows)
    T.to_csv(os.path.join(K.HERE, "data", "explore.csv"), index=False)
