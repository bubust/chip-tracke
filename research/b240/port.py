"""B240 帳戶模擬＋更多出場方式。10 檔、每檔 10%，訊號太多時隨機挑，跑 30 次看中位數（不靠運氣好的那一次）。
python port.py seen｜exam"""
import os
import sys
import time

import numpy as np
import pandas as pd
from numba import njit, prange

import explore as X
import run_stk as M
import stk as K

# 名稱: (盤中停損, 停利, 收盤從最高收盤回落多少就走, 跌破幾日均線就走, 最多抱幾天)
EXITS = {"甲 −8%/+25%": (.08, .25, 9, 0, 250), "乙 −15%/+25%/60天": (.15, .25, 9, 0, 60), "戊 −15%/60天": (.15, 1e9, 9, 0, 60), "丙 60天": (9, 1e9, 9, 0, 60),
         "−15%/120天": (.15, 1e9, 9, 0, 120), "回落10%走": (.15, 1e9, .10, 0, 250), "回落15%走": (.15, 1e9, .15, 0, 250), "回落20%走": (.15, 1e9, .20, 0, 250),
         "跌破10日線": (.08, 1e9, 9, 10, 250), "跌破月線": (.15, 1e9, 9, 20, 250), "跌破季線": (.15, 1e9, 9, 60, 250)}


@njit(parallel=True, cache=True)
def run(O, H, L, C, MA, lup, ldn, need, stp, tgt, trail, usema, cap):
    T, S = C.shape
    R, Xt = np.full((T, S), np.nan), np.zeros((T, S), np.int32)
    for s in prange(S):
        for t in range(T - 1):
            e = t + 1
            if not need[t, s] or not np.isfinite(C[e, s]) or lup[e, s]:
                continue
            p, k, pend, out, last, x, pk = O[e, s], 0, False, np.nan, np.nan, e, 0.
            for j in range(e, T):
                if not np.isfinite(C[j, s]):
                    continue
                k += 1
                last, x = C[j, s], j
                if pend or k > cap:
                    pend = True
                    if not ldn[j, s]:
                        out = O[j, s]
                        break
                    continue
                hit = np.nan
                if L[j, s] <= p * (1 - stp):
                    hit = p * (1 - stp) if j == e or O[j, s] > p * (1 - stp) else O[j, s]
                    if ldn[j, s] and j > e:
                        pend = True
                        continue
                elif H[j, s] >= p * (1 + tgt):
                    hit = p * (1 + tgt) if j == e or O[j, s] < p * (1 + tgt) else O[j, s]
                if np.isfinite(hit):
                    out = hit
                    break
                pk = max(pk, C[j, s])
                if C[j, s] <= pk * (1 - trail) + 1e-9 * pk or (usema and C[j, s] < MA[j, s]):
                    pend = True
            if not np.isfinite(out):
                out = last
            R[t, s] = out * (1 - K.SELL) / (p * (1 + K.BUY)) - 1
            Xt[t, s] = x
    return R, Xt


@njit(cache=True)
def port(sig, R, X, O, F, lo, hi, slots, seed):
    """回傳每天的帳戶淨值；F＝還原收盤（停牌沿用前一天）"""
    np.random.seed(seed)
    S = sig.shape[1]
    cash, eq = 1., np.ones(hi - lo + 2)
    hs, hv, hr, hx, hp = np.full(slots, -1), np.zeros(slots), np.zeros(slots), np.zeros(slots, np.int64), np.zeros(slots)
    held = np.zeros(S, np.bool_)
    n = 0
    for t in range(lo + 1, hi + 2):
        prev = eq[t - lo - 1]
        c = np.where(sig[t - 1])[0]
        if len(c):
            np.random.shuffle(c)
            q = 0
            for i in range(slots):
                if hs[i] >= 0:
                    continue
                while q < len(c) and (held[c[q]] or not np.isfinite(R[t - 1, c[q]])):
                    q += 1
                if q >= len(c):
                    break
                s = c[q]
                q += 1
                a = min(cash, prev / slots)
                if a <= 1e-9:
                    break
                cash -= a
                hs[i], hv[i], hr[i], hx[i], hp[i] = s, a, R[t - 1, s], X[t - 1, s], O[t, s]
                held[s] = True
                n += 1
        v = 0.
        for i in range(slots):
            if hs[i] < 0:
                continue
            if hx[i] <= t:
                cash += hv[i] * (1 + hr[i])
                held[hs[i]] = False
                hs[i] = -1
            else:
                v += hv[i] * F[t, hs[i]] / hp[i]
        eq[t - lo] = cash + v
    return eq, n


def perf(eq, dates):
    y = (pd.Timestamp(str(dates[-1])) - pd.Timestamp(str(dates[0]))).days / 365.25
    return (eq[-1] ** (1 / y) - 1) * 100, float((eq / np.maximum.accumulate(eq) - 1).min() * 100)


def data(base):
    Z = X.prep(base)
    P = dict(np.load(os.path.join(K.HERE, "data", f"{base}.npz")))
    O, H, L, C = (P[k] * P["G"] for k in "OHLC")
    F = pd.DataFrame(C).ffill().to_numpy()
    f = os.path.join(K.HERE, "data", f"{base}_lock.npz")
    if not os.path.exists(f):
        lim = np.where(P["dates"] >= K.LIM_DAY, .10, .07)[:, None]
        raw = pd.DataFrame(P["C"]).ffill().shift(1).to_numpy() / P["J"]
        with np.errstate(invalid="ignore"):
            up, tk = K.tick_floor(raw * (1 + lim))
            dn, tk2 = K.tick_ceil(raw * (1 - lim))
            np.savez(f, lup=P["O"] >= up - tk * .1, ldn=P["H"] <= dn + tk2 * .1)
    q = np.load(f)
    return Z, O, H, L, C, F, q["lup"], q["ldn"]


SIGS = {"隨便買": ("ANY",), "離高點10%內（隨便買）": ("ANY", "離一年高點10%內"), "S1": ("S1",), "S1＋近高": ("S1", "離一年高點10%內"), "S2": ("S2",), "S2＋近高": ("S2", "離一年高點10%內"),
        "S10＋近高": ("S10", "離一年高點10%內"), "RSI鈍化＋近高": ("S_RSI_HOT", "離一年高點10%內"), "假跌破＋近高": ("S_FBD", "離一年高點10%內"), "負乖離": ("S_BIAS",),
        "強勢股": ("S_STRONG",), "負乖離＋止跌確認": ("BIAS_OK",)}               # 這兩個是考完才補的帳戶模擬（單筆考試有過，看照做會怎樣）

if __name__ == "__main__":
    t0 = time.time()
    base = sys.argv[1]
    Z, O, H, L, C, F, lup, ldn = data(base)
    dates = Z["dates"]
    lo, hi = (np.searchsorted(dates, "20211001"), np.searchsorted(dates, "20261020")) if base == "seen" else (250, len(dates) - 2)
    need = np.zeros(C.shape, bool)
    sg = {}
    for k, v in SIGS.items():
        q = Z[f"sig_{v[0]}"] & Z["pool"]
        for f in v[1:]:
            q = q & Z[f"F_{f}"]
        sg[k] = q
        need |= q
    fr = pd.DataFrame(C)
    ma = {n: np.column_stack([pd.Series(C[:, s]).dropna().rolling(n).mean().reindex(range(len(C))).to_numpy() for s in range(C.shape[1])]) for n in (10, 20, 60)}
    rows = []
    for e, (stp, tgt, tr, mm, cap) in EXITS.items():
        R, Xt = run(O, H, L, C, ma.get(mm, ma[10]), lup, ldn, need, stp, tgt, tr, mm > 0, cap)
        for k, q in sg.items():
            pf = [perf(port(q, R, Xt, O, F, lo, hi, 10, i)[0], (dates[lo], dates[hi])) for i in range(30)]
            t, s = np.where(X.pick(q, R, Xt, lo, hi))
            a = np.array(pf)
            rows.append(dict(sig=k, ex=e, n=len(t), win=(R[t, s] > 0).mean() * 100, y=R[t, s].mean() * 100, hold=(Xt[t, s] - t).mean(), cagr=np.median(a[:, 0]), c10=np.percentile(a[:, 0], 10), c90=np.percentile(a[:, 0], 90), mdd=np.median(a[:, 1])))
    ix = M.index(base, dates).to_numpy()[lo:hi + 1]
    print("加權（不含息）", [round(x, 1) for x in perf(ix / ix[0], (dates[lo], dates[hi]))], "秒", round(time.time() - t0))
    D = pd.DataFrame(rows)
    D.to_csv(os.path.join(K.HERE, "results", f"port_{base}.csv"), index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_rows", 300, "display.unicode.east_asian_width", True)
    for c, nm in (("cagr", "年化報酬 %（30 次中位數）"), ("mdd", "最大回落 %"), ("win", "勝率 %")):
        print("\n" + nm)
        print(D.pivot(index="ex", columns="sig", values=c).loc[list(EXITS), list(SIGS)].round(1))
    print("秒", round(time.time() - t0))
