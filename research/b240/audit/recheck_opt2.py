# -*- coding: utf-8 -*-
"""第二組考題（PLAN-stock.md 第 11、13 節）獨立重算。
五項：S1×戊、S1＋近高×戊、S1＋近高×回落20%、S10＋近高×戊、S2＋近高×回落20%。

用法：
  python recheck_opt2.py seen            看過的 2021-10～2026-10：跑 5 項，印結果並和 results/opt2_seen.json 比
  python recheck_opt2.py seen --verify   另外抽樣比對 S1 的 numba 版和網站 scanner.py 的函式
  python recheck_opt2.py exam-check      考卷：只讀 2017 年一小段、算旗標，只印筆數與日期（不印任何勝率或報酬）
  python recheck_opt2.py exam            考卷正式跑（等用戶通知才執行）

規則來源：
- S1：scanner.py 的 screen_s1（預設參數）。條件照它寫成 numba；held_prev_low／broke_prior_low 的邏輯照網站 helper 寫，--verify 會和網站函式比。
- S10、S2、S_BIAS：沿用 recheck_stk.py（已和網站函式比過）。
- 股票池、成交、漲跌停、一次一筆、跌停鎖死順延、抱 N 天：同 recheck_stk.py（計畫第 2、3、9 節）。
- 近高：還原收盤 ≥ 近 250 根（含今天，至少 120 根）還原最高價 × 0.9。
- 戊：停損 15%、最多 60 天、無停利。回落20%：停損 15%；收盤 ≤ 進場後最高收盤 × 0.8 → 隔天開盤走；最多 250 天。
- 對照：同一天、同股票池、買得到、波動 0.8～1.2 倍，隨機 20 檔、可放回，同樣出場。
- 第 13 節的現行做法：事件日先除以倍數再查跳空；不明跳空（超過漲跌停再加 0.6%）還原價接平、之後 60 根不進池；
  事件日沒交易的倍數順延到下一個交易日；跌停價進位。
"""
import glob
import json
import os
import sys
import time

import numpy as np
import pandas as pd
from numba import njit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
REPO = r"C:\Users\牆泥袋溥\Desktop\claude-files\chip-b240"
sys.path.insert(0, REPO)
import recheck_stk as R  # noqa: E402

T0 = time.time()
PX = os.path.join(REPO, r"research\b240\data\px")
EV_OLD = os.path.join(REPO, r"research\b240\data\ev\events_old.csv")
OPT2_JSON = os.path.join(REPO, r"research\b240\results\opt2_seen.json")
OUT = r"C:\Users\牆泥袋溥\AppData\Local\Temp\claude\s\401614024916\scratchpad\recheck_opt2_out"
BUY_C, SELL_C = R.BUY_C, R.SELL_C
LIM_DAY = 20150601
NCTRL = 20
LIM_BASE_MOD = int(os.environ.get('LIM_BASE_MOD', '0'))   # 變體，只用來查差異
TRAIL_SIGMAX = int(os.environ.get('TRAIL_SIGMAX', '0'))   # 變體：最高收盤是否含訊號日收盤
TRAIL_EXCL = int(os.environ.get('TRAIL_EXCL', '0'))   # 回落20% 的最高收盤：0＝含今天（預設）；1＝不含今天（變體，只用來對照）
SEED = int(os.environ.get('OPT2_SEED', '0'))   # 對照抽樣的種子偏移（檢查隨機誤差用）


# ───────── 網站 S1 的 helper（numba 版；--verify 會和 scanner.py 比）
@njit
def held_nb(C, t):
    """held_prev_low：紅線＝前一個低點（昨天以前最近一個收盤比前後一天都低）的收盤；之後收盤不能連兩天在線下，今天要在線上。"""
    j = -1
    for jj in range(t - 2, 0, -1):
        if C[jj] <= C[jj - 1] and C[jj] < C[jj + 1]:
            j = jj
            break
    if j < 0:
        return True
    line = C[j]
    if C[t] < line:
        return False
    for i in range(j + 1, t):
        if C[i] < line and C[i + 1] < line:
            return False
    return True


@njit
def broke_nb(H, L, Ct, t, days, pvh):
    """broke_prior_low（days=60）：swing_lows（相鄰波段高點之間的最低點，最後一段到昨天）裡，最近 days 根內的前低是否
    後面的比前面的低，或今天收盤跌破最近的前低。"""
    if days <= 0:
        return False
    bnd = np.empty(t + 3, np.int64)
    m = 0
    for i in range(3, t - 2):              # pivots(h[:t+1], 3)：i ≤ t-3
        if pvh[i]:
            bnd[m] = i
            m += 1
    rh = -1                                 # recent_high(h[:t+1], 3)：i ∈ {t-1, t-2}
    lo_r = max(3, t - 2)
    for i in range(t - 1, lo_r - 1, -1):
        ok = True
        for j in range(i - 3, i):
            if H[j] >= H[i]:
                ok = False
                break
        if ok:
            for j in range(i + 1, t + 1):
                if H[j] > H[i]:
                    ok = False
                    break
        if ok:
            rh = i
            break
    if rh >= 0:
        bnd[m] = rh
        m += 1
    bnd[m] = t
    m += 1
    lw = np.empty(m, np.int64)
    nl = 0
    for k in range(m - 1):
        a = bnd[k]
        b = bnd[k + 1]
        if b - a < 2:
            continue
        best = a + 1
        for j in range(a + 2, b):
            if L[j] < L[best]:
                best = j
        if best >= t + 1 - days:
            lw[nl] = best
            nl += 1
    for i in range(1, nl):
        if L[lw[i]] < L[lw[i - 1]]:
            return True
    if nl > 0 and Ct < L[lw[nl - 1]]:
        return True
    return False


@njit
def s1_post(C, H, L, pvh, cand, out):
    for q in range(cand.shape[0]):
        t = cand[q]
        out[t] = held_nb(C, t) and not broke_nb(H, L, C[t], t, 60, pvh)


# ───────── 回落20% 的出場（單筆與多筆）
@njit
def sim_trail_one(r0, en, stop, N, O, H, L, C, AH, LD, excl, sigmax):
    pe = O[r0]
    sp = pe * (1.0 - stop)
    pend = False
    mf = False
    m = -1.0
    if sigmax:
        m = C[r0 - 1]
    for r in range(r0, en):
        if pend or mf:
            mf = False
            if AH[r] > LD[r]:
                return O[r], r
            pend = True
            continue
        if r - r0 == N:
            if AH[r] > LD[r]:
                return O[r], r
            pend = True
            continue
        px = -1.0
        if O[r] <= sp:
            px = O[r]
        elif L[r] <= sp:
            px = sp
        if px > 0:
            if AH[r] > LD[r]:
                return px, r
            pend = True
            continue
        if excl:                            # 變體：最高收盤不含今天
            if m > 0 and C[r] <= 0.8 * m:
                mf = True
            if C[r] > m:
                m = C[r]
        else:
            if C[r] > m:
                m = C[r]
            if C[r] <= 0.8 * m:             # 收盤比進場後最高收盤低 20% 以上（含今天）
                mf = True
    return C[en - 1], en - 1


@njit
def sim_trail_many(r0s, ens, stop, N, O, H, L, C, AH, LD, excl, sigmax):
    k = r0s.shape[0]
    px = np.empty(k)
    xr = np.empty(k, np.int64)
    for i in range(k):
        p, x = sim_trail_one(r0s[i], ens[i], stop, N, O, H, L, C, AH, LD, excl, sigmax)
        px[i] = p
        xr[i] = x
    return px, xr


# ───────── 每檔旗標（沿用 recheck_stk 的規則，但漲跌停依日期切 7%／10%，並照第 13 節的現行做法）
def ewm_macd(x, f, s, sg):
    e1 = pd.Series(x).ewm(span=f, adjust=False).mean().values
    e2 = pd.Series(x).ewm(span=s, adjust=False).mean().values
    dif = e1 - e2
    dea = pd.Series(dif).ewm(span=sg, adjust=False).mean().values
    return dif, dea, dif - dea


def stock_flags2(dt, o, h, l, c, v, ed, er, cal):
    n = len(dt)
    gi = np.searchsorted(cal, dt)
    J = np.ones(n)
    if len(ed):
        pos = np.searchsorted(dt, ed, side="left")       # 事件日沒交易 → 倍數移到之後第一個交易日
        ok = pos < n
        np.multiply.at(J, pos[ok], er[ok])
    lim = np.where(dt >= LIM_DAY, 0.10, 0.07)
    M = J.copy()                                          # 當天倍數（§9 漲跌停用）
    pc = np.full(n, np.nan)
    pc[1:] = c[:-1] / J[1:]                               # 事件日先除以倍數再查跳空（§13）
    u = np.zeros(n, bool)
    if n > 1:
        with np.errstate(invalid="ignore"):
            u[1:] = (np.abs(o[1:] / pc[1:] - 1) > lim[1:] + 0.006) | (np.abs(c[1:] / pc[1:] - 1) > lim[1:] + 0.006)
    Jm = J.copy()
    Jm[u] *= pc[u] / o[u]                                 # 不明跳空：還原價接平（§13）
    if LIM_BASE_MOD:
        M = Jm.copy()                                     # 變體：漲跌停基準用接平後的倍數（stk 的做法）
    G = np.cumprod(Jm)
    Oa, Ha, La, Ca = o * G, h * G, l * G, c * G
    LU = np.full(n, np.nan)
    LD = np.full(n, np.nan)
    if n > 1:
        LU[1:] = R.floor_tick(c[:-1] / M[1:] * (1 + lim[1:]))   # 漲停：往下取（§9）
        LD[1:] = R.ceil_tick(c[:-1] / M[1:] * (1 - lim[1:]))    # 跌停：往上取（§13）
    S = pd.Series
    ret = np.full(n, np.nan)
    if n > 1:
        ret[1:] = Ca[1:] / Ca[:-1] - 1
    vol = S(ret).rolling(20, min_periods=15).std().values
    ma10 = S(Ca).rolling(10).mean().values
    ma20 = S(Ca).rolling(20).mean().values
    ma60 = S(Ca).rolling(60).mean().values
    v20 = S(v).rolling(20).mean().values
    cnt = np.arange(1, n + 1)
    unc = S(u.astype(float)).rolling(60, min_periods=1).sum().values    # 近 60 根有不明跳空 → 不進池
    pool = (c >= 10) & (cnt >= 120) & (v20 >= 500) & (unc == 0)
    s10 = c >= LU - 0.1 * R.tick_of(LU)
    bias = (Ca / ma60 - 1) * 100
    m3 = S(bias).rolling(3, min_periods=1).min().values
    bias_f = m3 <= -20.0
    pvh = R.piv_high(Ha, 3)
    s2 = np.zeros(n, np.bool_)
    R.s2_scan(Ha, La, Ca, ma10, ma20, ma60, v, c, pvh, 60, 10.0, 3, 20, s2)
    # S1（網站 screen_s1 預設參數）：先用 MACD、紅K、谷底等條件粗篩，再用 numba 版的 helper 判斷
    dif1, dea1, osc1 = ewm_macd(Ca, 12, 26, 9)
    dif2, dea2, osc2 = ewm_macd(Ca, 108, 216, 18)
    s1pre = np.zeros(n, bool)
    if n > 234:
        idx = np.arange(234, n)
        rmin12 = S(osc1).rolling(12).min().shift(1).values        # 前 12 根（不含今天）的最低 OSC
        p1 = osc1[idx - 1]
        p2 = osc1[idx - 2]
        loc = (p1 < p2) | (p1 <= rmin12[idx] + 1e-9)
        cond = (c[idx] > 10) & (Ca[idx] > Oa[idx]) & (dif1[idx] > 0) & (dea1[idx] > 0) & (osc1[idx] < 0)
        cond &= loc & (np.abs(osc1[idx]) < np.abs(p1))
        cond &= (dif2[idx] > 0) & (dea2[idx] > 0) & (osc2[idx] > 0)
        s1pre[idx] = cond
    s1 = np.zeros(n, np.bool_)
    s1_post(Ca, Ha, La, pvh, np.flatnonzero(s1pre).astype(np.int64), s1)
    hmax = S(Ha).rolling(250, min_periods=120).max().values
    nh = Ca >= 0.9 * hmax                                  # 離一年高點 10% 以內（NaN → False）
    return dict(O=Oa, H=Ha, L=La, C=Ca, AO=o, AH=h, AC=c, LU=LU, LD=LD, VOL=vol,
                POOL=pool, S10=s10, BIAS=bias_f, S2=s2, S1=s1, NH=nh, GI=gi)


def load_exam(d0, d1):
    parts = []
    for f in sorted(glob.glob(os.path.join(PX, "*.csv.gz"))):
        d = int(os.path.basename(f)[:8])
        if d < d0 or d > d1:
            continue
        x = pd.read_csv(f, dtype={"stock_id": str},
                        usecols=["date", "stock_id", "open", "high", "low", "close", "volume"])
        m = x.stock_id.str.fullmatch(r"[1-9]\d{3}") & ~x.stock_id.str.startswith("91")
        parts.append(x[m])
    df = pd.concat(parts, ignore_index=True)
    return df.sort_values(["stock_id", "date"], kind="mergesort").reset_index(drop=True)


def load_events_old():
    ev = pd.read_csv(EV_OLD, dtype={"stock_id": str}, usecols=["date", "stock_id", "prev_close", "ref"])
    ev = ev[(ev.prev_close > 0) & (ev.ref > 0)].copy()
    ev["r"] = ev.prev_close / ev.ref
    ev = ev.sort_values(["stock_id", "date"])
    return {sid: (g.date.values.astype(np.int64), g.r.values.astype(float)) for sid, g in ev.groupby("stock_id")}


def build(raw, evmap, cal):
    codes = raw.stock_id.values
    starts = np.flatnonzero(np.r_[True, codes[1:] != codes[:-1]])
    ends = np.r_[starts[1:], len(raw)]
    dts = raw.date.values.astype(np.int64)
    ov, hv, lv, cv, vv = (raw[k].values.astype(float) for k in ["open", "high", "low", "close", "volume"])
    sids = [codes[a] for a in starts]
    F, lens = {}, []
    for a, b in zip(starts, ends):
        ed, er = evmap.get(codes[a], (np.array([], np.int64), np.array([], float)))
        sl = slice(a, b)
        f = stock_flags2(dts[sl], ov[sl], hv[sl], lv[sl], cv[sl], vv[sl], ed, er, cal)
        for k, val in f.items():
            F.setdefault(k, []).append(val)
        lens.append(b - a)
    F = {k: np.concatenate(v) for k, v in F.items()}
    lens = np.array(lens)
    offs = np.r_[0, np.cumsum(lens)[:-1]]
    F["SID"] = np.repeat(np.arange(len(sids)), lens).astype(np.int64)
    F["END"] = np.repeat(offs + lens, lens).astype(np.int64)
    F["MA10"] = np.zeros(len(F["SID"]))
    return F, sids


def run_strats(F, sids, cal, lo, hi):
    SID, END, GI = F["SID"], F["END"], F["GI"].astype(np.int64)
    O, H, L, C, AO, AH, LD, LU, VOL, MA10 = (F[k] for k in ["O", "H", "L", "C", "AO", "AH", "LD", "LU", "VOL", "MA10"])
    NR = len(SID)
    POOL, NH = F["POOL"], F["NH"]
    EB = np.zeros(NR, bool)
    EB[:-1] = (SID[1:] == SID[:-1]) & (GI[1:] == GI[:-1] + 1) & (AO[1:] < LU[1:])
    glo = int(np.searchsorted(cal, lo))
    ghi = int(np.searchsorted(cal, hi, side="right") - 1)
    WIN = (GI >= glo) & (GI <= ghi)
    elig = np.flatnonzero(POOL & EB)
    eg = GI[elig]
    o2 = np.argsort(eg, kind="stable")
    elig, eg = elig[o2], eg[o2]

    def yfrom(px, e):
        return px * (1 - SELL_C) / (O[e] * (1 + BUY_C)) - 1

    def sim(rows_entry, ends_, kind):
        if kind == "hold":
            return R.sim_many(rows_entry, ends_, 0.15, 0.0, 60, False, O, H, L, C, AH, LD, MA10)
        return sim_trail_many(rows_entry, ends_, 0.15, 250, O, H, L, C, AH, LD, TRAIL_EXCL, TRAIL_SIGMAX)

    specs = [
        ("S1×戊", "S1", None, "hold"),
        ("S1＋近高×戊", "S1", "NH", "hold"),
        ("S1＋近高×回落20%", "S1", "NH", "trail"),
        ("S10＋近高×戊", "S10", "NH", "hold"),
        ("S2＋近高×回落20%", "S2", "NH", "trail"),
    ]
    results = []
    trades_all = {}
    for name, sig, extra, kind in specs:
        sigmask = F[sig] & POOL & EB & WIN
        if extra:
            sigmask = sigmask & NH
        cand = np.flatnonzero(sigmask)
        lastx = np.full(len(sids), -1, np.int64)
        rows_t, xr_t = [], []
        for r in cand:                                    # 一次一筆：出場日之前的新訊號略過
            s = SID[r]
            if GI[r] < lastx[s]:
                continue
            _, xr = sim(np.array([r + 1], np.int64), np.array([END[r]], np.int64), kind)
            lastx[s] = GI[xr[0]]
            rows_t.append(r)
            xr_t.append(xr[0])
        rows_t = np.array(rows_t, np.int64)
        if len(rows_t) == 0:
            continue
        px, _ = sim(rows_t + 1, END[rows_t], kind)
        y = yfrom(px, rows_t + 1)
        cmean = np.full(len(rows_t), np.nan)
        cnh = np.full(len(rows_t), np.nan)
        for k, r in enumerate(rows_t):
            g, s = GI[r], SID[r]
            lo_i, hi_i = np.searchsorted(eg, g, "left"), np.searchsorted(eg, g, "right")
            cc = elig[lo_i:hi_i]
            cc = cc[SID[cc] != s]
            vs = VOL[r]
            if not np.isfinite(vs) or len(cc) == 0:
                continue
            vv_ = VOL[cc]
            cm = cc[(vv_ >= 0.8 * vs) & (vv_ <= 1.2 * vs)]
            if len(cm) == 0:
                continue
            rng = np.random.default_rng(SEED * 1000003 + 10007 * (len(results) + 1) + k)
            draws = cm[rng.integers(0, len(cm), NCTRL)]          # 可放回
            pxc, _ = sim(draws + 1, END[draws], kind)
            cmean[k] = yfrom(pxc, draws + 1).mean()
            cmn = cm[NH[cm]]
            if len(cmn):
                dn = cmn[rng.integers(0, len(cmn), NCTRL)]
                pxn, _ = sim(dn + 1, END[dn], kind)
                cnh[k] = yfrom(pxn, dn + 1).mean()
        df = pd.DataFrame({"sig_gi": GI[rows_t], "sig_date": cal[GI[rows_t]], "sid": [sids[SID[r]] for r in rows_t],
                           "exit_date": cal[GI[np.array(xr_t, np.int64)]], "y": y, "c": cmean, "cnh": cnh})
        trades_all[name] = df
        results.append(stats(name, kind, df))
    return results, trades_all


def stats(name, kind, df):
    ok = df.c.notna().values
    d = (df.y - df.c).values[ok]
    yv = df.y.values[ok]
    cv = df.c.values[ok]
    win = (df.y.values > 0).mean()
    months = (df.sig_date.values[ok] // 100).astype(np.int64)
    um, inv = np.unique(months, return_inverse=True)
    S_m = np.bincount(inv, weights=d, minlength=len(um))
    N_m = np.bincount(inv, minlength=len(um)).astype(float)
    rng = np.random.default_rng(20260101)
    boots = np.empty(2000)
    for b in range(2000):
        k = rng.integers(0, len(um), len(um))                  # 月份 block bootstrap
        boots[b] = S_m[k].sum() / N_m[k].sum()
    sd = df.sig_date.values[ok]
    med = np.median(sd)
    h1 = d[sd < med].mean() if (sd < med).any() else np.nan
    h2 = d[sd >= med].mean() if (sd >= med).any() else np.nan
    byday = pd.Series(d).groupby(sd).mean()
    return {"name": name, "exit": "戊 −15%/60天" if kind == "hold" else "回落20%走", "n": len(df), "n_cmp": int(ok.sum()),
            "win": 100 * win, "y": 100 * yv.mean(), "c": 100 * cv.mean(), "d": 100 * d.mean(),
            "lo": 100 * np.percentile(boots, 2.5), "hi": 100 * np.percentile(boots, 97.5),
            "h1": 100 * h1, "h2": 100 * h2, "day": 100 * byday.mean(),
            "c_nh": 100 * np.nanmean(df.cnh.values[ok]) if np.isfinite(df.cnh.values[ok]).any() else np.nan,
            "d_nh": 100 * np.nanmean((df.y.values - df.cnh.values)[ok])}


def print_table(results):
    print(f"{'策略':<18}{'出場':<12}{'筆數':>6}{'勝率%':>8}{'每筆%':>8}{'對照%':>8}{'差%':>8}{'95%下':>8}{'95%上':>8}{'前半':>8}{'後半':>8}{'每天差%':>9}{'對照(也近高)%':>14}")
    for r in results:
        print(f"{r['name']:<18}{r['exit']:<12}{r['n']:>6}{r['win']:>8.2f}{r['y']:>8.3f}{r['c']:>8.3f}{r['d']:>8.3f}"
              f"{r['lo']:>8.3f}{r['hi']:>8.3f}{r['h1']:>8.3f}{r['h2']:>8.3f}{r['day']:>9.3f}{r['c_nh']:>14.3f}")


def compare_json(results):
    js = json.load(open(OPT2_JSON, encoding="utf-8"))
    want = {"S1×戊": ("S1", "戊"), "S1＋近高×戊": ("S1＋近高", "戊"), "S1＋近高×回落20%": ("S1＋近高", "回落"),
            "S10＋近高×戊": ("S10＋近高", "戊"), "S2＋近高×回落20%": ("S2＋近高", "回落")}
    print("\n與 opt2_seen.json 比（我 / json）：")
    for r in results:
        key = want.get(r["name"])
        if key is None:
            continue
        hit = [j for j in js if j["name"] == key[0] and key[1] in j["exit"]]
        if not hit:
            print(r["name"], "json 沒有對應項")
            continue
        j = hit[0]
        print(f"  {r['name']}: 筆數 {r['n']} / {j['n']}｜勝率 {r['win']:.2f} / {j['win']:.2f}｜每筆 {r['y']:.3f} / {j['y']:.3f}"
              f"｜對照 {r['c']:.3f} / {j['c']:.3f}｜差 {r['d']:.3f} / {j['d']:.3f}｜區間 [{r['lo']:.3f},{r['hi']:.3f}] / [{j['lo']:.3f},{j['hi']:.3f}]"
              f"｜前後半 {r['h1']:.3f},{r['h2']:.3f} / {j['h1']:.3f},{j['h2']:.3f}｜每天差 {r['day']:.3f} / {j['day']:.3f}")


def verify_s1(raw, F, sids, cal, n_rand=150, seed=5):
    """抽樣比對：numba 版的 helper 和網站 scanner.py 的 held_prev_low／broke_prior_low；再用 screen_s1 整段比對。"""
    import scanner as SC
    rng = np.random.default_rng(seed)
    SID, GI = F["SID"], F["GI"].astype(np.int64)
    pre = np.flatnonzero(F["S1"] | (np.random.default_rng(1).random(len(SID)) < 0.02))
    pre = pre[pre >= 234]
    pick = rng.choice(pre, min(n_rand, len(pre)), replace=False)
    bad_h = bad_b = 0
    for r in pick:
        a = int(np.searchsorted(SID, SID[r], "left"))
        t = int(r - a)
        C = F["C"][a:r + 1]
        H = F["H"][a:r + 1]
        L = F["L"][a:r + 1]
        pvh = R.piv_high(F["H"][a:a + (r - a) + 1], 3)
        if SC.held_prev_low(C) != held_nb(C, t):
            bad_h += 1
        w = SC.broke_prior_low(H, L, float(C[-1]), 60)
        if w != broke_nb(H, L, C[t], t, 60, pvh):
            bad_b += 1
    print(f"verify S1 helper：抽 {len(pick)} 列，held 不一致 {bad_h}，broke 不一致 {bad_b}", flush=True)
    # 整段：網站 screen_s1 用還原價 df（同 recheck_stk 的抽樣做法，只比 close 跨 10 元一致的列）
    samp = rng.choice(np.flatnonzero((GI >= np.searchsorted(cal, 20211001)) & (np.arange(len(SID)) > 0)), 120, replace=False)
    m_ok = m_bad = 0
    for r in samp:
        a = int(np.searchsorted(SID, SID[r], "left"))
        t = int(r - a)
        if t < 234:
            continue
        sl = slice(a, r + 1)
        df = pd.DataFrame({"date": [str(int(x)) for x in cal[GI[sl]]], "open": F["O"][sl], "high": F["H"][sl],
                           "low": F["L"][sl], "close": F["C"][sl], "volume": F["AC"][sl] * 0 + 1000})
        raw_close_gate = F["AC"][r] > 10
        adj_gate = F["C"][r] > 10
        if raw_close_gate != adj_gate:
            continue
        hit = any(x["stock_id"] == sids[SID[r]] for x in SC.screen_s1({sids[SID[r]]: df}))
        if hit == bool(F["S1"][r]):
            m_ok += 1
        else:
            m_bad += 1
    print(f"verify screen_s1 整段：一致 {m_ok}，不一致 {m_bad}", flush=True)


def main(mode, verify=False):
    os.makedirs(OUT, exist_ok=True)
    if mode == "seen":
        raw = R.load_raw()
        evmap = R.load_events()
        lo, hi = 20211001, 20261020
    else:
        d0, d1 = (20170101, 20171231) if mode == "exam-check" else (20100101, 20210731)
        raw = load_exam(d0, d1)
        evmap = load_events_old()
        lo, hi = d0, d1
    cal = np.sort(raw.date.unique()).astype(np.int64)
    print(f"[{mode}] 讀入 {len(raw)} 列、{raw.stock_id.nunique()} 檔、{len(cal)} 日（{cal[0]}～{cal[-1]}）；重複列 {int(raw.duplicated(['stock_id','date']).sum())}；{time.time()-T0:.1f}s", flush=True)
    F, sids = build(raw, evmap, cal)
    print(f"旗標完成：列 {len(F['SID'])}；池內列 {int(F['POOL'].sum())}；S1 {int(F['S1'].sum())}；S10 {int(F['S10'].sum())}；S2 {int(F['S2'].sum())}；近高 {int(F['NH'].sum())}；{time.time()-T0:.1f}s", flush=True)
    if mode == "exam-check":
        print("考卷模式：只讀檢查，未跑任何策略。", flush=True)
        return
    if verify:
        verify_s1(raw, F, sids, cal)
    results, trades = run_strats(F, sids, cal, lo, hi)
    print_table(results)
    if mode == "seen":
        compare_json(results)
    for name, df in trades.items():
        df.to_csv(os.path.join(OUT, f"trades_{mode}_{name.replace('/', '_')}.csv"), index=False, encoding="utf-8-sig")
    with open(os.path.join(OUT, f"summary_{mode}.json"), "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=1, default=float)
    print(f"完成 {time.time()-T0:.1f}s", flush=True)


if __name__ == "__main__":
    args = sys.argv[1:]
    mode = args[0] if args else "seen"
    main(mode, verify="--verify" in args)
