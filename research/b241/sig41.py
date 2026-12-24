"""B241：B240 沒做過的策略，改寫成整段一起算的訊號（規則＝網站程式的預設參數）。check41.py 跟網站原本的函式逐日比對。"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from numba import njit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "b240"))
import stk as K  # noqa: E402
from stk import lag, macd, rmax, rmin, sma  # noqa: E402

import course2  # noqa: E402
import rs_scan as RS  # noqa: E402
import scanner  # noqa: E402

WIN = 520                                                        # 正式站掃描只讀最近 520 根
LONG = ["S1_10", "S1_20", "S1_60", "S5", "S_THUNDER", "S_XIANREN", "S_WMACD", "S_BB1", "S_GAP_BOTTOM", "S_LIMIT_OPEN", "S_NBREAK", "S_BEST"]
SHORT = ["S1_SHORT", "S_DBREAK", "S_W60_BREAK", "S_MA_ALLDOWN", "S_DANGER", "S_KDJ_HIGH", "S_KDJ_DIV"]
RSN = ["S_RS_STRONG", "S_RS_WEAK"]
TWII = os.path.join(os.path.dirname(K.ROOT), "chip-tracker", "research", "wave", "data", "TWII.csv")


def kdj(h, l, c):
    hn, ln = (pd.Series(x).rolling(9, min_periods=1) for x in (h, l))
    hn, ln = hn.max().to_numpy(), ln.min().to_numpy()
    rsv = np.where(hn > ln, (c - ln) / np.where(hn > ln, hn - ln, 1) * 100, 50.)
    k = pd.Series(np.r_[50., rsv]).ewm(alpha=1 / 3, adjust=False).mean().to_numpy()
    d = pd.Series(np.r_[50., k[1:]]).ewm(alpha=1 / 3, adjust=False).mean().to_numpy()[1:]
    return k[1:], d, 3 * k[1:] - 2 * d


def week_part(dates, c, spans=()):
    """每天看到的週 K：這週還沒走完也算一根。回傳 週序號、上週為止的週收盤陣列、各 EMA 的「到今天」值"""
    iso = pd.to_datetime(pd.Series(dates)).dt.isocalendar()
    w = (iso["year"].astype(int) * 100 + iso["week"].astype(int)).to_numpy()
    wi = np.r_[0, np.cumsum(w[1:] != w[:-1])]
    last = np.r_[np.where(w[1:] != w[:-1])[0], len(w) - 1]
    return wi, c[last]


def ema_live(wc, wi, c, n):
    """週 EMA（adjust=False），今天的值＝上週 EMA 往今天收盤靠"""
    e = K.ema(wc, n)
    a = 2 / (n + 1)
    p = np.where(wi > 0, e[np.maximum(wi - 1, 0)], np.nan)
    return e, np.where(wi > 0, p + a * (c - p), c)


def wma_live(wc, wi, c, n):
    s = np.r_[0, np.cumsum(wc)]
    ok = wi >= n - 1
    out = np.full(len(c), np.nan)
    i = wi[ok]
    out[ok] = (s[i] - s[i - n + 1] + c[ok]) / n
    return out


def xianren(o, h, l, c, v, raw):
    n, sig = len(c), np.zeros(len(c), bool)
    av = lag(sma(v, 20))
    top, pc = np.maximum(o, c), lag(c)
    up, body, rng = h - top, np.abs(c - o), h - l
    cand = (np.arange(n) >= 20) & (av > 0) & (v >= av * 2) & (rng > 0) & (up >= body * 1.5) & (up >= rng * .4) & (up >= pc * .02)
    probe = {}
    for p in np.where(cand)[0]:
        if p < 20:
            continue
        for k in range(6):
            e = p - k
            s = e - 15
            if s < 0:
                break
            cs = c[s:e]
            if cs.max() / cs.min() - 1 <= .15:
                if h[p] > h[s:e].max():
                    probe[p] = av[p]
                break
    ts = {p + 1 + q for p in probe for q in range(1, 11)}
    for t in ts:
        if t >= n or t < 51 or raw[t] <= 10 or v[t] < 300:
            continue
        for pause in range(1, 11):
            pi = t - 1 - pause
            if pi not in probe:
                continue
            a = probe[pi]
            if (c[pi + 1:t] < l[pi]).any() or (h[pi + 1:t] > h[pi]).any():
                break
            at = lambda i: v[i] >= a * 1.5 and c[i] > c[i - 1] and c[i] >= o[i]
            if not at(t) or c[t] <= max(o[pi], c[pi]) or any(at(d) for d in range(pi + 2, t)):
                break
            sig[t] = True
            break
    return sig


def neck(o, h, l, c, v):
    """每一根是不是長紅帶量突破頸線；回傳頸線價（不是＝NaN）"""
    out = np.full(len(c), np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        q = (c > o) & ((c - o) / lag(c) >= .02) & (v >= lag(sma(v, 20)) * 1.5) & (np.arange(len(c)) >= 85)
    for b in np.where(q)[0]:
        pi = b - 60 + int(np.argmax(h[b - 60:b - 4]))
        nk = h[pi]
        if c[b] <= nk or c[b - 1] > nk or c[pi + 1:b].max() > nk:
            continue
        lo = l[max(0, pi - 60):pi + 1].min()
        if lo <= 0 or nk / lo - 1 < .2 or (nk - l[pi + 1:b].min()) / nk < .05:
            continue
        out[b] = nk
    return out


def signals(dates, o, h, l, c, v, raw, up, base, ro, rl, days=(10, 20, 60)):
    """一檔股票整段。o,h,l,c＝算型態用的價格（還原）；raw/ro/rl＝實際收盤、開盤、最低；up＝漲停價；base＝平盤價"""
    n, S, T = len(c), {}, np.arange(len(c))
    pr = raw >= 10
    with np.errstate(invalid="ignore", divide="ignore"):
        M = {k: sma(c, k) for k in (5, 10, 20, 60)}
        a1, a2, a3 = macd(c, 12, 26, 9)
        b1, b2, b3 = macd(c, 108, 216, 18)
        o1, o2 = lag(a3), lag(a3, 2)
        c1 = lag(c)
        # S1（不破前低 10／20／60 天）
        q = (T >= 234) & (raw > 10) & (c > o) & (a1 > 0) & (a2 > 0) & (a3 < 0) & ((o1 < o2) | (o1 <= lag(rmin(a3, 12)) + 1e-9)) & (np.abs(a3) < np.abs(o1)) & (b1 > 0) & (b2 > 0) & (b3 > 0)
        for d in days:
            S[f"S1_{d}"] = np.zeros(n, bool)
        for t in np.where(q)[0]:
            a = max(0, t - 499)
            if scanner.held_prev_low(c[a:t + 1]):
                for d in days:
                    S[f"S1_{d}"][t] = not scanner.broke_prior_low(h[a:t + 1], l[a:t + 1], float(c[t]), d)
        S["S1_SHORT"] = (T >= 234) & (raw > 10) & (c < o) & (a1 < 0) & (a2 < 0) & (a3 > 0) & ((o1 > o2) | (o1 >= lag(rmax(a3, 12)) - 1e-9)) & (np.abs(a3) < np.abs(o1)) \
            & (b1 < 0) & (b2 < 0) & (b3 < 0) & (c <= lag(rmax(c, 10)))
        # S5
        ab = (c > M[5]) & (c > M[10]) & (c > M[20]) & (c > M[60])
        S["S5"] = ab & ~np.r_[False, ab[:-1]] & np.isfinite(lag(M[60])) & (raw > 10) & (v > 300) & (lag(v) > 0) & (v >= lag(v) * 1.5)
        # 平地一聲雷：盤整突破（近 30 天內）＋底部量滾量
        lo90, hi90, av20 = lag(rmin(c, 90)), lag(rmax(c, 90)), lag(sma(v, 20))
        br = (T >= 90) & ((hi90 - lo90) / lo90 <= .15) & (c > hi90) & (av20 > 0) & (v >= av20 * 2.5)
        th, lb = np.zeros(n, bool), -99
        for t in range(n):
            if br[t]:
                lb = t
            th[t] = t >= 111 and t - lb <= 30 and c[t] > hi90[lb] and pr[t]
        be = c < M[60]
        near = pd.Series((c <= M[60]).astype(float)).rolling(5).max().to_numpy()
        base60 = lag(sma(v, 60), 3)
        rec = sum((np.nan_to_num(lag(v, k)) >= base60 * 2).astype(int) for k in range(1, 3)) + (v >= base60 * 2)
        hi250 = pd.Series(h).rolling(250, min_periods=1).max().to_numpy()
        vr = (T >= 199) & pr & (v >= 500) & (c > M[60]) & (lag(near) > 0) & (lag(pd.Series(be.astype(float)).rolling(60).mean().to_numpy(), 5) >= .6 - 1e-9) & ((hi250 - rmin(l, 120)) / hi250 >= .25) \
            & (base60 > 0) & (sma(v, 3) >= base60 * 2) & (rec >= 2)
        S["S_THUNDER"] = th | vr
        S["S_XIANREN"] = xianren(o, h, l, c, v, raw)
        # 布林一倍
        sd = pd.Series(c).rolling(20).std(ddof=0).to_numpy()
        S["S_BB1"] = (T >= 29) & pr & (c > M[20] + sd) & (lag(sd, 5) > 0) & (sd >= lag(sd, 5) * 1.2) & (c >= lag(c, 20) * 1.1)
        # 天量缺口（資料期間＝最近 520 根）
        gu = l > lag(h)
        gm = pd.Series(v).rolling(WIN - 20, min_periods=1).max().to_numpy()
        q = (T >= 149) & pr & (pd.Series(gu.astype(float)).rolling(5).max().to_numpy() > 0) & (rmax(v, 20) >= lag(gm, 20))
        S["S_GAP_BOTTOM"] = np.zeros(n, bool)
        for t in np.where(q)[0]:
            vi = t - 19 + int(np.argmax(v[t - 19:t + 1]))
            a = max(0, vi - 120, t - WIN + 1)
            H = h[a:vi + 1].max()
            if (H - l[vi]) / H < .25:
                continue
            g = np.where(gu[vi + 1:t + 1])[0]
            if len(g) and vi + 1 + g[0] >= t - 4:
                g = vi + 1 + g[0]
                S["S_GAP_BOTTOM"][t] = l[g:t + 1].min() > h[g - 1]
        # 漲停打開（用實際價格）
        lu = raw >= up - 1e-6
        jump = lu & (ro >= base * 1.05 - 1e-9)
        st = np.zeros(n, int)
        for t in range(1, n):
            st[t] = st[t - 1] + 1 if jump[t] else 0
        S["S_LIMIT_OPEN"] = (T >= 29) & pr & (lag(st) >= 2) & (~lu | (rl < up - 1e-6)) & (lag(v) > 0) & (v >= 3 * lag(v))
        # N 字突破
        nk = neck(o, h, l, c, v)
        q = np.isfinite(nk) & (T >= 89) & pr
        bi = np.where(np.isfinite(nk))[0]
        for i, b in enumerate(bi):
            for t in range(max(b + 1, 89), min(b + 10, n)):
                if np.isfinite(nk[t]):
                    break
                if pr[t] and l[b + 1:t + 1].min() >= nk[b] * .97 and l[t] <= nk[b] * 1.03 and c[t] >= nk[b]:
                    q[t] = True
        S["S_NBREAK"] = q
        # 週 K
        wi, wc = week_part(dates, c)
        w20, w60 = wma_live(wc, wi, c, 20), wma_live(wc, wi, c, 60)
        cw20, cw60 = sma(wc, 20), sma(wc, 60)
        e1, l1 = ema_live(wc, wi, c, 10)
        e2, l2 = ema_live(wc, wi, c, 20)
        dif, dl = e1 - e2, l1 - l2
        dea = K.ema(dif, 50)
        pv = np.maximum(wi - 1, 0)
        dd = np.where(wi > 0, dea[pv] + 2 / 51 * (dl - dea[pv]), 0)
        osc, osp = dl - dd, (dif - dea)[pv]
        fr = np.array([np.searchsorted(wi, x) for x in range(wi[-1] + 1)])                 # 每週第一天
        belw = np.r_[0, np.cumsum(wc < cw20)]
        bel = belw[wi] - belw[np.maximum(wi - 25, 0)] > 0
        S["S_WMACD"] = (T >= 149) & pr & (wi >= 29) & (c > w20) & (osc > 0) & (osp <= 0) & bel
        for t in np.where(S["S_WMACD"])[0]:
            a = fr[max(0, wi[t] - 51)]
            H = h[a:t + 1].max()
            S["S_WMACD"][t] = (H - l[a:t + 1].min()) / H >= .25
        S["S_W60_BREAK"] = (T >= 289) & pr & (wi >= 61) & (c < w60) & (wc[pv] >= cw60[pv])
        # 均線全下彎
        bl = (c < M[5]) & (c < M[10]) & (c < M[20]) & (c < M[60])
        S["S_MA_ALLDOWN"] = (T >= 69) & pr & bl & ~np.r_[False, bl[:-1]] & (M[5] < lag(M[5], 5)) & (M[10] < lag(M[10], 5)) & (M[20] < lag(M[20], 5)) & (M[60] < lag(M[60], 5))
        # 危險量
        hm = lag(pd.Series(v).rolling(WIN - 5, min_periods=1).max().to_numpy(), 5)
        h5 = rmax(h, 5)
        gd = pd.Series((h < lag(l)).astype(float)).rolling(5).max().to_numpy() > 0
        S["S_DANGER"] = (T >= 199) & pr & (c >= hi250 * .9) & (hm > 0) & (rmax(v, 5) >= hm * .9) & ((h5 <= lag(rmax(h, 60), 5) * 1.01) | gd)
        # KDJ
        k, d, j = kdj(h, l, c)
        S["S_KDJ_HIGH"] = (T >= 69) & pr & (j < k) & (j < d) & ((lag(j) >= lag(k)) | (lag(j) >= lag(d))) & (lag(k) > 80) & (lag(d) > 80) & (lag(rmax(j, 3)) > 100) & (c / rmin(l, 60) - 1 >= .2)
        x = (j < d) & (lag(j) >= lag(d))
        q = (T >= 79) & pr & (pd.Series(x.astype(float)).rolling(3).max().to_numpy() > 0) & (h5 >= lag(rmax(h, 52), 8))
        k5 = rmax(k, 5)
        for t in np.where(q)[0]:
            p = t - 59 + int(np.argmax(h[t - 59:t - 7]))
            kp = k[max(0, p - 2):p + 3].max()
            q[t] = kp >= 80 and k5[t] <= kp - 5
        S["S_KDJ_DIV"] = q
        S["S_DBREAK"] = course2.sig_dbreak(o, h, l, c, v, **course2.LIVE_PARAMS["S_DBREAK"])[0] & (c < M[60]) & pr
        # 研究候選：負乖離、破底翻 3 天內都出現
        X = K.signals(o, h, l, c, v, raw, up)
        w3 = lambda a: pd.Series(a.astype(float)).rolling(3, min_periods=1).max().to_numpy() > 0
        S["S_BEST"] = (X["S_BIAS"] & w3(X["S_BREAKBOTTOM"])) | (X["S_BREAKBOTTOM"] & w3(X["S_BIAS"]))
        S["_s1"] = X["S1"]
    return S


@njit(cache=True)
def _rs(ds, hi, lo, big, lf, lt, ld, lp, nl, dn):
    """一檔股票：每天對加權最近 4 段判斷稍強(1)／稍弱(-1)／都不是(0)。big＝到那天為止單日跳動超過 11% 的次數"""
    n = len(ds)
    out = np.zeros(n, np.int8)
    for t in range(n):
        g = dn[t]
        if g < 0 or nl[g] < 4 or ds[0] > lf[g, 0]:
            continue
        k0 = max(0, np.searchsorted(ds, lf[g, 0]) - 5)
        if big[t] - big[k0] > 0:
            continue
        ok = np.zeros((2, 4), np.int8)                          # 1 ok、0 no、-1 odd
        ex, bad = 0., False
        for m in range(4):
            v = np.zeros(2)
            for e in range(2):
                d = lf[g, m] if e == 0 else lt[g, m]
                k = min(np.searchsorted(ds, d, side="right") - 1, t)
                if k < 0:
                    bad = True
                    break
                hh = (ld[g, m] < 0) == (e == 0)                 # 跌段起點、漲段終點看最高
                a, b = max(0, k - 1), min(t + 1, k + 2)
                v[e] = hi[a:b].max() if hh else lo[a:b].min()
            if bad:
                break
            s, q = v[1] / v[0] - 1, lp[g, m]
            ex += s - q
            cap = max(.03, abs(q))
            if q > 0:
                ok[0, m] = -1 if (s < -.03 or s > q + cap) else (1 if s > q else 0)
                ok[1, m] = -1 if s < -.03 else (1 if s < q else 0)
            else:
                ok[0, m] = -1 if s > .03 else (1 if s > q else 0)
                ok[1, m] = -1 if (s > .03 or s < q - cap) else (1 if s < q else 0)
        if bad:
            continue
        for w in range(2):
            r = ok[w]
            if (r == -1).any() or r[3] != 1 or (r == 1).sum() < 3 or (ex <= 0 if w == 0 else ex >= 0):
                continue
            u = dnn = False
            for m in range(4):
                if r[m] == 1:
                    if ld[g, m] > 0:
                        u = True
                    else:
                        dnn = True
            if u and dnn:
                out[t] = 1 if w == 0 else -1
                break
    return out


_IX = {}


def rs_legs(dates):
    """每個交易日加權最近 4 段"""
    ix = _IX.setdefault("ix", RS._prep(pd.read_csv(TWII)))
    T = len(dates)
    lf, lt, ld, lp, nl = np.zeros((T, 4), np.int64), np.zeros((T, 4), np.int64), np.zeros((T, 4), np.int64), np.zeros((T, 4)), np.zeros(T, np.int64)
    for t, d in enumerate(dates):
        g = RS.index_legs(ix, str(d))
        nl[t] = len(g)
        if len(g) == 4:
            for m, x in enumerate(g):
                lf[t, m], lt[t, m], ld[t, m], lp[t, m] = int(x["d_from"]), int(x["d_to"]), x["d"], x["pct"]
    ic = pd.Series(ix["c"], index=ix["dates"]).pct_change()
    return lf, lt, ld, lp, nl, ic


def rs_one(ds, h, l, c, L, day_idx):
    lf, lt, ld, lp, nl, ic = L
    with np.errstate(invalid="ignore"):
        ch = np.abs(np.r_[0, c[1:] / c[:-1] - 1]) > .11
    big = np.cumsum(ch)
    r = _rs(ds.astype(np.int64), h, l, big, lf, lt, ld, lp, nl, day_idx)
    a = pd.Series(c, index=ds).pct_change()
    j = pd.concat([a, ic.reindex(ds)], axis=1).dropna()
    cr = j.iloc[:, 0].rolling(60, min_periods=30).corr(j.iloc[:, 1]).reindex(ds).ffill().to_numpy()
    return r, cr


def _part(a):
    npz, cols = a
    z = np.load(npz)
    P = {k: z[k] for k in z.files}
    T_ = len(P["dates"])
    lim = np.where(P["dates"] >= K.LIM_DAY, .10, .07)
    names = LONG + SHORT + RSN
    out = {k: np.zeros((T_, len(cols)), bool) for k in names}
    L = rs_legs(P["dates"])
    for i, s in enumerate(cols):
        t = np.where(np.isfinite(P["C"][:, s]))[0]
        if len(t) < 121:
            continue
        o, h, l, c, v = (P[k][t, s] for k in "OHLCV")
        base = np.r_[np.nan, c[:-1]] / P["J"][t, s]
        with np.errstate(invalid="ignore"):
            up = K.tick_floor(base * (1 + lim[t]))[0]
        g = P["G"][t, s] / P["G"][t[-1], s]
        X = signals(P["dates"][t], o * g, h * g, l * g, c * g, v, c, up, base, o, l)
        for k in LONG + SHORT:
            out[k][t, i] = X[k]
        r, cr = rs_one(P["dates"][t], h * g, l * g, c * g, L, t.astype(np.int64))
        with np.errstate(invalid="ignore"):
            out["S_RS_STRONG"][t, i], out["S_RS_WEAK"][t, i] = (r == 1) & (cr >= .5) & (c >= 10), (r == -1) & (cr >= .5) & (c >= 10)
    return cols, out


def build(base, n=5):
    f = os.path.join(HERE, "data", f"sig_{base}.npz")
    if os.path.exists(f):
        return dict(np.load(f))
    npz = os.path.join(K.HERE, "data", f"{base}.npz")
    T_, S_ = np.load(npz)["dates"].shape[0], np.load(npz)["sids"].shape[0]
    Z = {k: np.zeros((T_, S_), bool) for k in LONG + SHORT + RSN}
    with ProcessPoolExecutor(n) as ex:
        for cols, out in ex.map(_part, [(npz, np.arange(i, S_, n * 4)) for i in range(n * 4)]):
            for k in Z:
                Z[k][:, cols] = out[k]
    np.savez_compressed(f, **Z)
    return Z


if __name__ == "__main__":
    import time
    for b in sys.argv[1:]:
        t0 = time.time()
        Z = build(b)
        pool = np.load(os.path.join(K.HERE, "data", f"{b}_prep.npz"))["pool"]
        print(b, round(time.time() - t0), "秒", {k: int((v & pool).sum()) for k, v in Z.items()}, flush=True)
