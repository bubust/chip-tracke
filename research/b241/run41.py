"""B241 做多：每個策略 154 種買進條件 × 16 種賣法，三段輪流驗（規則見 PLAN.md）。
python run41.py out seen｜out exam（先算每一格的買賣結果） → grid seen｜grid exam → pick"""
import itertools
import json
import os
import sys
import time

os.environ.setdefault("NUMBA_NUM_THREADS", "5")
import numpy as np
import pandas as pd
from numba import njit, prange

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "b240"))
import port as PT  # noqa: E402
import stk as K  # noqa: E402

DD = os.path.join(HERE, "data")
# (停損, 停利, 從最高收盤回落, 跌破幾日線, 最多幾天)
EX = {"停損8%、停利25%": (.08, .25, 9, 0, 250), "停損8%、60天": (.08, 1e9, 9, 0, 60), "停損15%、停利25%、60天": (.15, .25, 9, 0, 60), "停損15%、20天": (.15, 1e9, 9, 0, 20), "停損15%、60天": (.15, 1e9, 9, 0, 60),
      "停損15%、120天": (.15, 1e9, 9, 0, 120), "停損15%、250天": (.15, 1e9, 9, 0, 250), "不停損、60天": (9, 1e9, 9, 0, 60), "停損15%、回落10%走": (.15, 1e9, .10, 0, 250), "停損15%、回落15%走": (.15, 1e9, .15, 0, 250),
      "停損15%、回落20%走": (.15, 1e9, .20, 0, 250), "停損25%、回落25%走": (.25, 1e9, .25, 0, 250), "停損8%、跌破10日線走": (.08, 1e9, 9, 10, 250), "停損15%、跌破月線走": (.15, 1e9, 9, 20, 250),
      "停損15%、跌破季線走": (.15, 1e9, 9, 60, 250), "停損10%、停利50%、120天": (.10, .50, 9, 0, 120)}
EN = list(EX)
FL = {"離高點5%內": None, "離高點10%內": "離一年高點10%內", "離高點20%內": None, "大盤在季線上": "大盤在季線上", "大盤季線往上": "大盤季線往上", "過半股票在季線上": "過半股票在季線上", "近120天漲幅前20%": "近120天漲幅前20%",
      "近60天漲幅前20%": "近60天漲幅前20%", "成交金額前一半": "成交金額前一半", "成交金額前20%": "成交金額前20%", "波動小的三分之一": "波動小的三分之一", "波動大的三分之一": "波動大的三分之一", "個股季線往上": "季線往上", "站上半年線": "站上半年線",
      "離月線10%內": "離月線10%內", "當天量2倍以上": "當天量2倍以上", "當天漲不到3%": "當天漲不到3%"}
FS = [()] + [(f,) for f in FL] + list(itertools.combinations(FL, 2))
B240 = {"S2": "S2", "S10": "S10", "S_FBD": "S_FBD", "S_BIAS": "S_BIAS", "BIAS_OK": "BIAS_OK", "S_RSI_OS": "S_RSI_OS", "S_RSI_HOT": "S_RSI_HOT", "S_KDJ_LOW": "S_KDJ_LOW", "S_BREAKBOTTOM": "S_BREAKBOTTOM", "S_STRONG": "S_STRONG", "S_FIB": "S_FIB"}
B241 = ["S1_10", "S1_20", "S1_60", "S5", "S_THUNDER", "S_XIANREN", "S_RS_STRONG", "S_WMACD", "S_BB1", "S_GAP_BOTTOM", "S_LIMIT_OPEN", "S_NBREAK", "S_BEST"]
SG = ["ANY", *B241, *B240]
COMMON, SITE = (("離高點10%內",), "停損15%、60天"), ((), "停損8%、停利25%")


def blocks(base, dates):
    at = lambda d: int(np.searchsorted(dates, d))
    return [("甲", 250, at("20160101") - 1), ("乙", at("20160101"), len(dates) - 2)] if base == "exam" else [("丙", at("20211001"), at("20261020"))]


@njit(parallel=True, cache=True)
def ctl(R, ok, sd, need, k, seed):
    """同一天、波動 0.8～1.2 倍、隨機 k 檔的平均報酬和勝率"""
    T, S = R.shape
    A, W = np.full((T, S), np.nan, np.float32), np.full((T, S), np.nan, np.float32)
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


def out(base):
    t0 = time.time()
    Z, O, H, L, C, F, lup, ldn = PT.data(base)
    pool, sd = Z["pool"], Z["sd"]
    T, S = pool.shape
    M = {k: np.lib.format.open_memmap(os.path.join(DD, f"{k}_{base}.npy"), "w+", d, (len(EX), T, S)) for k, d in (("R", np.float32), ("X", np.int16), ("A", np.float32), ("W", np.float32))}
    ma = {n: np.column_stack([pd.Series(C[:, s]).dropna().rolling(n).mean().reindex(range(T)).to_numpy() for s in range(S)]) for n in (10, 20, 60)}
    for i, (stp, tgt, tr, mm, cap) in enumerate(EX.values()):
        R, X = PT.run(O, H, L, C, ma.get(mm, ma[10]), lup, ldn, pool, stp, tgt, tr, mm > 0, cap)
        A, W = ctl(R, pool, sd, pool, 20, 4100)
        M["R"][i], M["X"][i], M["A"][i], M["W"][i] = R, X, A, W
        print(base, EN[i], round(time.time() - t0), flush=True)
    h = pd.DataFrame(H).ffill().rolling(250, min_periods=120).max().to_numpy()
    with np.errstate(invalid="ignore"):
        fl = {k: (Z[f"F_{v}"] if v else (C >= h * (.95 if "5%" in k else .8)) & pool) for k, v in FL.items()}
    np.savez(os.path.join(DD, f"base_{base}.npz"), dates=Z["dates"], sids=Z["sids"], pool=pool, sd=sd, O=O.astype(np.float32), F=F.astype(np.float32), **{f"F_{k}": v for k, v in fl.items()},
             **{f"sig_{k}": Z[f"sig_{v}"] for k, v in B240.items()})


@njit(cache=True)
def one(ptr, col, R, X, O, F, lo, hi, slots, seed, eq):
    """一個帳戶（同 b240/port.py 的 port，候選改成每天的清單）"""
    np.random.seed(seed)
    cash = 1.
    hs, hv, hr, hx, hp = np.full(slots, -1), np.zeros(slots), np.zeros(slots), np.zeros(slots, np.int64), np.zeros(slots)
    eq[0] = 1.
    n = 0
    for t in range(lo + 1, hi + 2):
        prev = eq[t - lo - 1]
        a0, b0 = ptr[t - 1], ptr[t]
        free = 0
        for i in range(slots):
            free += hs[i] < 0
        if b0 > a0 and free:
            c = col[a0:b0].copy()
            q, m = 0, len(c)
            for i in range(slots):
                if hs[i] >= 0:
                    continue
                s = -1
                while q < m:
                    r = q + np.random.randint(m - q)
                    c[q], c[r] = c[r], c[q]
                    x = c[q]
                    q += 1
                    if np.isfinite(R[t - 1, x]) and not (hs == x).any():
                        s = x
                        break
                if s < 0:
                    break
                a = min(cash, prev / slots)
                if a <= 1e-9:
                    break
                cash -= a
                hs[i], hv[i], hr[i], hx[i], hp[i] = s, a, R[t - 1, s], X[t - 1, s], O[t, s]
                n += 1
        v = 0.
        for i in range(slots):
            if hs[i] < 0:
                continue
            if hx[i] <= t:
                cash += hv[i] * (1 + hr[i])
                hs[i] = -1
            else:
                v += hv[i] * F[t, hs[i]] / hp[i]
        eq[t - lo] = cash + v
    return n


@njit(parallel=True, cache=True)
def accounts(ptr, col, R, X, O, F, es, lo, hi, yrs, seeds, slots):
    """每種賣法 × 每個亂數：年報酬、最慘回落"""
    E = len(es)
    G, D = np.zeros((E, seeds)), np.zeros((E, seeds))
    for u in prange(E * seeds):
        e, k = u // seeds, u % seeds
        eq = np.ones(hi - lo + 2)
        one(ptr, col, R[es[e]], X[es[e]], O, F, lo, hi, slots, k, eq)
        pk, dd = 1., 0.
        for x in eq:
            pk = max(pk, x)
            dd = min(dd, x / pk - 1)
        G[e, k], D[e, k] = max(eq[-1], 1e-9) ** (1 / yrs) - 1, dd
    return G, D


@njit(parallel=True, cache=True)
def stats(ptr, col, R, X, A, es, lo, hi):
    """同一檔一次只抱一筆：筆數、勝率、每筆、贏隨機多少"""
    E = len(es)
    out = np.zeros((E, 4))
    for e in prange(E):
        end = np.full(R.shape[2], -1)
        n = w = y = d = 0.
        for t in range(lo, hi + 1):
            for i in range(ptr[t], ptr[t + 1]):
                s = col[i]
                r, a = R[es[e], t, s], A[es[e], t, s]
                if t < end[s] or not np.isfinite(r):
                    continue
                end[s] = X[es[e], t, s]
                if np.isfinite(a):
                    n += 1
                    w += r > 0
                    y += r
                    d += r - a
        if n:
            out[e] = n, w / n, y / n, d / n
    return out


def csr(m):
    t, s = np.where(m)
    return np.searchsorted(t, np.arange(m.shape[0] + 1)).astype(np.int64), s.astype(np.int32)


def load(base):
    B = np.load(os.path.join(DD, f"base_{base}.npz"))
    N = np.load(os.path.join(DD, f"sig_{base}.npz"))
    pool = B["pool"]
    sig = lambda k: pool if k == "ANY" else (N[k] if k in N.files else B[f"sig_{k}"]) & pool
    M = [np.load(os.path.join(DD, f"{k}_{base}.npy"), mmap_mode="r") for k in "RXA"]
    return B, sig, {f: B[f"F_{f}"] for f in FL}, M


def years(dates, lo, hi):
    return (pd.Timestamp(str(dates[hi])) - pd.Timestamp(str(dates[lo]))).days / 365.25


def grid(base, seeds=8):
    t0 = time.time()
    B, sig, F, (R, X, A) = load(base)
    R, X, A = (np.asarray(a) for a in (R, X, A))
    O, FF, dates = B["O"], B["F"], B["dates"]
    es, rows = np.arange(len(EX)), []
    for k in SG:
        m0 = sig(k)
        for fs in FS:
            m = m0
            for f in fs:
                m = m & F[f]
            ptr, col = csr(m)
            for b, lo, hi in blocks(base, dates):
                if ptr[hi + 1] - ptr[lo] < 100:
                    continue
                st = stats(ptr, col, R, X, A, es, lo, hi)
                g, d = accounts(ptr, col, R, X, O, FF, es, lo, hi, years(dates, lo, hi), seeds, 10)
                for e in es:
                    rows.append((k, "＋".join(fs), EN[e], b, *st[e], np.median(g[e]), np.median(d[e])))
        print(base, k, len(rows), round(time.time() - t0), flush=True)
    pd.DataFrame(rows, columns=["k", "f", "e", "b", "n", "win", "y", "d", "cagr", "mdd"]).to_pickle(os.path.join(DD, f"grid_{base}.pkl"))


if __name__ == "__main__":
    {"out": out, "grid": grid}[sys.argv[1]](sys.argv[2])
