"""B240 選股考卷：資料、還原價、訊號、買賣模擬（規則見 PLAN-stock.md；跑在 run_stk.py）。用全域 python（要 numba）。
訊號＝把網站選股函式改寫成整段一起算的版本，check_stk.py 用看過的 2021～2026 資料跟網站原本的函式逐日比對。"""
import glob
import os
import re
import sys

import numpy as np
import pandas as pd
from numba import njit, prange

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
import course2  # noqa: E402
import scanner  # noqa: E402

BUY, SELL = .002425, .005425
SEEN = os.path.join(os.path.dirname(ROOT), "chip-tracker-b81", "research")
LIM_DAY = "20150601"                                       # 這天起漲跌停 10%，之前 7%


def load(files, ev_csv, cache=None):
    """日期×股票的價格表＋事件還原倍數。files＝每天一檔（date,stock_id,open,high,low,close,volume）"""
    if cache and os.path.exists(cache):
        z = np.load(cache)
        return {k: z[k] for k in z.files}
    fr = [pd.read_csv(f, dtype={"stock_id": str, "date": str}, usecols=["date", "stock_id", "open", "high", "low", "close", "volume"]) for f in files]
    d = pd.concat(fr, ignore_index=True)
    d = d[d.stock_id.str.match(r"^[1-9]\d{3}$") & ~d.stock_id.str.startswith("91")]           # 普通股；91 開頭＝存託憑證
    for k in ("open", "high", "low", "close", "volume"):
        d[k] = pd.to_numeric(d[k], errors="coerce")
    d = d[(d.close > 0) & (d.open > 0) & (d.high > 0) & (d.low > 0)].drop_duplicates(["date", "stock_id"])
    dates, sids = np.array(sorted(d.date.unique())), np.array(sorted(d.stock_id.unique()))
    i, j = np.searchsorted(dates, d.date.to_numpy()), np.searchsorted(sids, d.stock_id.to_numpy())
    P = {"dates": dates.astype("U8"), "sids": sids.astype("U4")}
    for k, n in (("open", "O"), ("high", "H"), ("low", "L"), ("close", "C"), ("volume", "V")):
        a = np.full((len(dates), len(sids)), np.nan)
        a[i, j] = d[k].to_numpy(float)
        P[n] = a
    e = pd.read_csv(ev_csv, dtype={"date": str, "stock_id": str})
    e = e[(e.prev_close > 0) & (e.ref > 0) & e.stock_id.isin(set(sids))]
    J = np.ones((len(dates), len(sids)))                   # 那天開盤前的除權息倍數 prev/ref
    ei, ej = np.searchsorted(dates, e.date.to_numpy()), np.searchsorted(sids, e.stock_id.to_numpy())
    ok = ei < len(dates)
    np.multiply.at(J, (ei[ok], ej[ok]), (e.prev_close / e.ref).to_numpy()[ok])
    lim = np.where(dates >= LIM_DAY, .10, .07)
    U = np.zeros(J.shape, bool)                            # 事件表找不到原因、又超過漲跌停的跳空
    for s in range(len(sids)):
        t = np.where(np.isfinite(P["C"][:, s]))[0]
        if len(t) < 2:
            continue
        # 事件日沒交易的，倍數移到之後第一個有交易的日子
        k = np.searchsorted(t, np.where(J[:, s] != 1)[0])
        jj = J[J[:, s] != 1, s]
        g = np.ones(len(t))
        for a, b in zip(k, jj):
            if 0 < a < len(t):
                g[a] *= b
        pc = np.r_[np.nan, P["C"][t[:-1], s]] / g
        o, c = P["O"][t, s], P["C"][t, s]
        with np.errstate(invalid="ignore"):
            u = (np.abs(o / pc - 1) > lim[t] + .006) | (np.abs(c / pc - 1) > lim[t] + .006)
        u[0] = False
        g[u] *= pc[u] / o[u]                               # 當成換股／減資：開盤當作平盤
        J[:, s] = 1
        J[t, s] = g
        U[t, s] = u
    P["J"], P["U"] = J, U
    P["G"] = np.cumprod(J, axis=0)
    if cache:
        np.savez(cache, **P)
    return P


def tick_floor(x):
    tk = np.select([x < 10, x < 50, x < 100, x < 500, x < 1000], [.01, .05, .1, .5, 1.], 5.)
    return np.floor(x / tk + 1e-6) * tk, tk


def tick_ceil(x):
    tk = np.select([x < 10, x < 50, x < 100, x < 500, x < 1000], [.01, .05, .1, .5, 1.], 5.)
    return np.ceil(x / tk - 1e-6) * tk, tk


def ema(x, n):
    return pd.Series(x).ewm(span=n, adjust=False).mean().to_numpy()


def macd(c, a, b, s):
    d = ema(c, a) - ema(c, b)
    e = ema(d, s)
    return d, e, d - e


def rmin(x, n):
    return pd.Series(x).rolling(n).min().to_numpy()


def rmax(x, n):
    return pd.Series(x).rolling(n).max().to_numpy()


def sma(x, n):
    return pd.Series(x).rolling(n).mean().to_numpy()


def lag(x, k=1):
    y = np.full(len(x), np.nan)
    y[k:] = x[:-k]
    return y


def rsi6(c):
    d = pd.Series(c).diff()
    u = d.clip(lower=0).ewm(alpha=1 / 6, adjust=False).mean()
    n = (-d.clip(upper=0)).ewm(alpha=1 / 6, adjust=False).mean()
    return (100 - 100 / (1 + u / n.replace(0, np.nan))).fillna(100.).to_numpy()


def signals(o, h, l, c, v, raw, up):
    """一檔股票整段的訊號。o,h,l,c＝拿來算型態的價格（還原或原始），raw＝實際收盤，up＝當天漲停價。回傳 {名稱: bool 陣列}"""
    n, S = len(c), {}
    T = np.arange(n)
    pr = raw >= 10
    with np.errstate(invalid="ignore", divide="ignore"):
        m5, m10, m20, m60 = sma(c, 5), sma(c, 10), sma(c, 20), sma(c, 60)
        S["S10"] = (raw >= up - tick_floor(up)[1] * .1) & (T > 0)
        # 負乖離
        b = (c / m60 - 1) * 100
        r3 = pd.Series(b).rolling(3, min_periods=1).min().to_numpy()
        S["S_BIAS"] = (r3 <= -20) & pr & (T >= 64)
        body, rng, low = np.abs(c - o), h - l, np.minimum(c, o) - l
        pin = (rng > 0) & (low >= np.maximum(body * 2, rng * .5))
        l1, l2 = lag(l), lag(l, 2)
        p1, p2 = np.r_[False, pin[:-1]], np.r_[False, False, pin[:-2]][:n]
        conf = pin | (p1 & (l >= l1)) | (p2 & (l >= l2) & (l1 >= l2)) | (l > lag(h)) | (lag(l) > lag(h, 2))
        S["BIAS_OK"] = S["S_BIAS"] & conf
        # 破底翻
        c1, c2, o1, h1 = lag(c), lag(c, 2), lag(o), lag(h)
        hi = lag(rmax(h, 61))
        S["S_BREAKBOTTOM"] = (o1 > c1) & ((o1 - c1) / c2 >= .03) & (c1 <= l1 + (h1 - l1) * .15) & (c1 <= lag(rmin(c, 20), 2)) \
            & ((hi - c1) / hi >= .2) & (l >= l1) & pr & (T >= 64)
        # RSI6
        r = rsi6(c)
        cr = (lag(r) < 20) & (r >= 20)
        S["S_RSI_OS"] = cr & (lag(pd.Series(cr.astype(float)).rolling(19, min_periods=1).sum().to_numpy()) == 0) & pr & (T >= 29)
        hot = r >= 80
        st = np.zeros(n, int)
        for i in range(n):
            st[i] = st[i - 1] + 1 if hot[i] and i else int(hot[i])
        q = (st >= 3) & pr & (T >= 69) & (rmax(c, 3) / rmin(c, 3) - 1 <= .04) & (c >= m5) & (c <= m5 * 1.03)
        for i in np.where(q)[0]:
            e = i - st[i] + 1
            a = max(0, e - 60)
            run = 0
            for x in hot[a:e]:
                run = run + 1 if x else 0
                if run >= 3:
                    q[i] = False
                    break
        S["S_RSI_HOT"] = q
        # KDJ
        hn, ln = pd.Series(h).rolling(9, min_periods=1).max().to_numpy(), pd.Series(l).rolling(9, min_periods=1).min().to_numpy()
        rsv = np.where(hn > ln, (c - ln) / np.where(hn > ln, hn - ln, 1) * 100, 50.)
        k = pd.Series(np.r_[50., rsv]).ewm(alpha=1 / 3, adjust=False).mean().to_numpy()
        d = pd.Series(np.r_[50., k[1:]]).ewm(alpha=1 / 3, adjust=False).mean().to_numpy()[1:]
        k = k[1:]
        j = 3 * k - 2 * d
        k1, d1, j1 = lag(k), lag(d), lag(j)
        h60 = rmax(h, 60)
        S["S_KDJ_LOW"] = (j > k) & (j > d) & ((j1 <= k1) | (j1 <= d1)) & (k1 < 20) & (d1 < 20) & (lag(rmin(j, 3)) < 0) \
            & ((h60 - rmin(l, 10)) / h60 >= .2) & pr & (T >= 69)
        # W 底
        ph = np.zeros(n, bool)
        lm, rm = lag(rmax(h, 3)), np.r_[rmax(h, 3)[3:], np.full(3, np.nan)][:n]
        ph[:] = (h > lm) & (h >= rm)
        hi_i = np.where(ph)[0]
        q = (m10 > m20) & (m20 > m60) & (raw > 10) & (v >= 300) & (T >= 60) & (c > np.maximum(lag(h), lag(h, 2)))
        for t in np.where(q)[0]:
            a = np.searchsorted(hi_i, t - 3, side="right") - 1
            q[t] = False
            if a < 0 or hi_i[a] < t - 20:
                continue
            ih = hi_i[a]
            b0 = max(0, ih - 60)
            if ih - b0 < 2:
                continue
            L1, H1, bh = l[b0:ih].min(), h[ih], h[ih + 1:t].max()
            q[t] = L1 > 0 and H1 >= L1 * 1.1 and l[ih + 1:t + 1].min() > L1 and bh <= H1 and c[t] > bh
        S["S2"] = q
        # 雙 MACD
        a1, a2, a3 = macd(c, 12, 26, 9)
        b1, b2, b3 = macd(c, 108, 216, 18)
        o1_, o2_ = lag(a3), lag(a3, 2)
        q = (T >= 234) & (raw > 10) & (c > o) & (a1 > 0) & (a2 > 0) & (a3 < 0) & ((o1_ < o2_) | (o1_ <= lag(rmin(a3, 12)) + 1e-9)) \
            & (np.abs(a3) < np.abs(o1_)) & (b1 > 0) & (b2 > 0) & (b3 > 0)
        for t in np.where(q)[0]:
            a = max(0, t - 499)
            q[t] = scanner.held_prev_low(c[a:t + 1]) and not scanner.broke_prior_low(h[a:t + 1], l[a:t + 1], float(c[t]), 60)
        S["S1"] = q
        # 假跌破
        S["S_FBD"] = (T >= 64) & (raw > 10) & (v >= 300) & (m10 > m60) & (a3 < 0) & (a3 > lag(a3, 3)) & (c > o) & (c > m10) & (c1 < lag(m10)) \
            & ~(lag(v) > sma(v, 20) * 2.5) & (c > c1)
        S["S_STRONG"] = course2.sig_strong(o, h, l, c, v, **course2.LIVE_PARAMS["S_STRONG"])[0] & pr
        S["S_FIB"] = course2.sig_fib(o, h, l, c, v, **course2.LIVE_PARAMS["S_FIB"])[0] & pr
        # 加條件
        S["near20"] = c <= m20 * 1.10
        S["up5"] = (raw / (lag(c) * raw / c) >= 1.05) & (sma(v, 20) < sma(v, 60)) & pr
    return S


NAMES = ["S2", "S10", "S_BIAS", "S_BREAKBOTTOM", "S_KDJ_LOW", "S_RSI_OS", "S_RSI_HOT", "S_STRONG", "S_FIB", "S1", "S_FBD", "BIAS_OK", "near20", "up5"]


def panel_signals(P, adj=True, cols=None):
    """整個市場的訊號（日期×股票）＋股票池、漲跌停鎖死。adj＝用還原價算型態"""
    T_, S_ = P["C"].shape
    out = {k: np.zeros((T_, S_), bool) for k in NAMES}
    pool = np.zeros((T_, S_), bool)
    lim = np.where(P["dates"] >= LIM_DAY, .10, .07)
    lup, ldn = np.zeros((T_, S_), bool), np.zeros((T_, S_), bool)           # 開盤鎖漲停（買不到）／整天鎖跌停（賣不掉）
    tv = np.full((T_, S_), np.nan)
    for s in (range(S_) if cols is None else cols):
        t = np.where(np.isfinite(P["C"][:, s]))[0]
        if len(t) < 121:
            continue
        o, h, l, c, v = (P[k][t, s] for k in "OHLCV")
        base = np.r_[np.nan, c[:-1]] / P["J"][t, s]
        with np.errstate(invalid="ignore"):
            up, tk = tick_floor(base * (1 + lim[t]))
            dn, tk2 = tick_ceil(base * (1 - lim[t]))
            lup[t, s] = o >= up - tk * .1
            ldn[t, s] = (h <= dn + tk2 * .1)
        g = P["G"][t, s] / P["G"][t[-1], s] if adj else np.ones(len(t))
        X = signals(o * g, h * g, l * g, c * g, v, c, up)
        for k in NAMES:
            out[k][t, s] = X[k]
        v20 = sma(v, 20)
        if adj:
            bad = P["U"][t, s]
        else:
            pc = np.r_[np.nan, c[:-1]]
            with np.errstate(invalid="ignore"):
                bad = (np.abs(c / pc - 1) > .105) | (np.abs(o / pc - 1) > .105)
        g60 = pd.Series(bad.astype(float)).rolling(60, min_periods=1).max().to_numpy() > 0
        with np.errstate(invalid="ignore"):
            pool[t, s] = (c >= 10) & (v20 >= 500) & (np.arange(len(t)) >= 119) & ~g60
        tv[t, s] = c * v
    return out, pool, lup, ldn, tv


def _part(a):
    npz, cols, adj = a
    z = np.load(npz)
    P = {k: z[k] for k in z.files}
    sig, *rest = panel_signals(P, adj, cols)
    return cols, {k: v[:, cols] for k, v in sig.items()}, [r[:, cols] for r in rest]


def panel_par(P, npz, adj=True, n=3):
    """同 panel_signals，拆成 n 份同時算"""
    from concurrent.futures import ProcessPoolExecutor
    T_, S_ = P["C"].shape
    out = {k: np.zeros((T_, S_), bool) for k in NAMES}
    rest = [np.zeros((T_, S_), bool) for _ in range(3)] + [np.full((T_, S_), np.nan)]
    with ProcessPoolExecutor(n) as ex:
        for cols, sg, r in ex.map(_part, [(npz, np.arange(i, S_, n), adj) for i in range(n)]):
            for k in NAMES:
                out[k][:, cols] = sg[k]
            for a, b in zip(rest, r):
                a[:, cols] = b
    return (out, *rest)


@njit(parallel=True, cache=True)
def outcomes(O, H, L, C, lup, ldn, need, stp, tgt, cap):
    """每一格（t,s）：隔天開盤買 → 報酬（扣成本）、出場那天。O,H,L,C＝還原價；NaN＝沒交易。
    同一天都碰到算停損；整天鎖跌停賣不掉 → 下一個能賣的開盤；下市或考卷結束＝最後收盤。買不到＝NaN"""
    T, S = C.shape
    R = np.full((T, S), np.nan)
    X = np.zeros((T, S), np.int32)
    for s in prange(S):
        for t in range(T - 1):
            if not need[t, s]:
                continue
            e = t + 1
            if not np.isfinite(C[e, s]) or lup[e, s]:                      # 隔天停牌或開盤就漲停 → 買不到
                continue
            p, k, pend, out, last, x = O[e, s], 0, False, np.nan, np.nan, e
            for j in range(e, T):
                if not np.isfinite(C[j, s]):
                    continue
                k += 1
                last, x = C[j, s], j
                if pend:
                    if not ldn[j, s]:
                        out = O[j, s]
                        break
                    continue
                hit = np.nan
                if k > cap:
                    hit = O[j, s]                                          # 抱滿 → 開盤賣
                elif L[j, s] <= p * (1 - stp):
                    hit = p * (1 - stp) if j == e or O[j, s] > p * (1 - stp) else O[j, s]
                elif H[j, s] >= p * (1 + tgt):
                    hit = p * (1 + tgt) if j == e or O[j, s] < p * (1 + tgt) else O[j, s]
                if np.isfinite(hit):
                    if ldn[j, s] and hit < C[j, s] * 1.0001 + 1e-9 and j > e:
                        pend = True
                        continue
                    out = hit
                    break
            if not np.isfinite(out):
                out = last
            R[t, s] = out * (1 - SELL) / (p * (1 + BUY)) - 1
            X[t, s] = x
    return R, X


def files_seen():
    return sorted(glob.glob(os.path.join(SEEN, "b82", "data", "best", "2*.csv.gz")))


def files_exam():
    a = glob.glob(os.path.join(HERE, "data", "px", "*.csv.gz"))
    k = {m: {os.path.basename(f)[:8] for f in a if f".{m}." in os.path.basename(f) and os.path.basename(f)[:8] <= "20210731"} for m in ("tw", "tp")}
    if min(k["tw"] | {"9"}) > "20100110" or k["tw"] != k["tp"]:
        raise SystemExit(f"行情還沒抓齊：上市 {len(k['tw'])} 天、上櫃 {len(k['tp'])} 天，差 {sorted(k['tw'] ^ k['tp'])[:5]}")
    return sorted(f for f in a if re.match(r"\d{8}", os.path.basename(f)) and os.path.basename(f)[:8] <= "20210731")
