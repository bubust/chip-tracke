# -*- coding: utf-8 -*-
"""獨立重算 B240-股 4 個策略：S10×甲、S_BIAS×甲、S_BIAS×乙、S2×丁。

規則只依 research/b240/PLAN-stock.md 第 1、2、3、5、9 節，以及網站訊號函式
（scanner.py 的 screen_s10 / screen_s2、price_levels.py 的 pivots、scanner_course.py 的 screen_bias）的文字寫成。
本檔不 import stk.py、run_stk.py、sim_a40.py。
輸出（交易、彙總、偷看測試）寫到 OUT 資料夾，不寫進 repo。
"""
import glob
import os
import sys
import time

import numpy as np
import pandas as pd
from numba import njit

T0 = time.time()
DATA = r"C:\Users\牆泥袋溥\Desktop\claude-files\chip-tracker-b81\research\b82\data\best"
EVT = r"C:\Users\牆泥袋溥\Desktop\claude-files\chip-tracker-b81\research\best\data\events.csv"
OUT = r"C:\Users\牆泥袋溥\AppData\Local\Temp\claude\s\401614024916\scratchpad\recheck_out"
REPO = r"C:\Users\牆泥袋溥\Desktop\claude-files\chip-b240"
BUY_C, SELL_C = 0.002425, 0.005425          # 買 0.2425%、賣 0.5425%（計畫第 3 節）
SIG_LO, SIG_HI = 20240701, 20261020         # 訊號日區間（YYYYMMDD）


# ───────── 漲跌停取整（計畫第 9 節：照升降單位無條件捨去；tick 依未取整的價格決定，同網站 _limit_up_price）
def tick_of(x):
    x = np.asarray(x, dtype=float)
    return np.select([x < 10, x < 50, x < 100, x < 500, x < 1000],
                     [0.01, 0.05, 0.10, 0.50, 1.00], 5.00)


def floor_tick(raw):
    t = tick_of(raw)
    return np.round(np.floor(raw / t + 1e-9) * t, 6)     # 取到 6 位（同網站 round(…,6)），避免 39.400000000000006 這種浮點誤差


def ceil_tick(raw):
    # 跌停價進位（實際收盤在跌停的日子：落在進位價 9179 次、捨去價 9 次，見 2026-12-24 檢驗；計畫第 9 節沒寫跌停取整）
    t = tick_of(raw)
    return np.round(np.ceil(raw / t - 1e-9) * t, 6)


# ───────── 網站 price_levels.pivots 的等價版（高點；只看 i、左 k 根、右 k 根）
@njit
def piv_high(h, k):
    n = h.shape[0]
    out = np.zeros(n, np.bool_)
    for i in range(k, n - k):
        ok = True
        for j in range(i - k, i):
            if h[j] >= h[i]:
                ok = False
                break
        if ok:
            for j in range(i + 1, i + k + 1):
                if h[j] > h[i]:
                    ok = False
                    break
        out[i] = ok
    return out


# ───────── S2 W底（網站 screen_s2 的整段版：只用 ≤t 的資料；pattern 用還原價，門檻用實際價）
@njit
def s2_scan(H, L, C, m10, m20, m60, V, CA, pvh, bowl, wave, minb, maxb, out):
    n = H.shape[0]
    for t in range(n):
        if t < 60 or CA[t] <= 10.0 or V[t] < 300.0:      # 網站：n<61 跳過（n=t+1）；今日量 ≥300 張；收盤 >10
            continue
        if not (m10[t] > m20[t] and m20[t] > m60[t]):
            continue
        lo = t - maxb
        if lo < 0:
            lo = 0
        ih = -1
        i = t - minb
        while i >= lo:                                    # H1＝窗內最近的波段高點
            if pvh[i]:
                ih = i
                break
            i -= 1
        if ih < 0:
            continue
        H1 = H[ih]
        b0 = ih - bowl
        if b0 < 0:
            b0 = 0
        if ih - b0 < 2:
            continue
        i1 = b0                                           # 前低 L1：b0..ih-1 的第一個最低點
        for j in range(b0 + 1, ih):
            if L[j] < L[i1]:
                i1 = j
        L1 = L[i1]
        if L1 <= 0 or H1 < L1 * (1.0 + wave / 100.0):
            continue
        L2 = L[ih + 1]                                    # 盤整低點 L2：ih+1..t
        for j in range(ih + 2, t + 1):
            if L[j] < L2:
                L2 = L[j]
        if L2 <= L1:
            continue
        bh = H[ih + 1]                                    # 盤整高點：ih+1..t-1
        for j in range(ih + 2, t):
            if H[j] > bh:
                bh = H[j]
        if bh > H1:
            continue
        if C[t] <= bh:                                    # 型態用還原價（計畫第 2 節）
            continue
        out[t] = True


# ───────── 單檔交易模擬（計畫第 3、9 節）
@njit
def sim_one(r0, en, stop, tgt, N, use_ma, O, H, L, C, AH, LD, MA10):
    """r0＝進場列（隔天開盤買，已確認買得到）；en＝這檔資料的結束列（不含）。
    回傳 (賣出價(還原), 賣出列)。賣不掉（跌停鎖死）就順延到下一個沒鎖死的日子開盤。"""
    pe = O[r0]
    sp = pe * (1.0 - stop)
    tp = pe * (1.0 + tgt) if tgt > 0 else 1e18
    pend = False
    mf = False
    for r in range(r0, en):
        if pend or mf:                                    # 待賣（順延或均線破）→ 開盤賣
            mf = False
            if AH[r] > LD[r]:
                return O[r], r
            pend = True
            continue
        if r - r0 == N:                                   # 抱滿 N 天＝第 N+1 個有交易的日子（進場日算第 1 天）開盤賣
            if AH[r] > LD[r]:
                return O[r], r
            pend = True
            continue
        px = -1.0
        if O[r] <= sp:
            px = O[r]
        elif L[r] <= sp:
            px = sp
        elif O[r] >= tp:
            px = O[r]
        elif H[r] >= tp:
            px = tp
        if px > 0:
            if AH[r] > LD[r]:
                return px, r
            pend = True
            continue
        if use_ma and C[r] < MA10[r]:                     # 收盤跌破 10 日線 → 隔天開盤全出
            mf = True
    return C[en - 1], en - 1                              # 資料結束仍未出場：最後收盤


@njit
def sim_many(r0s, ens, stop, tgt, N, use_ma, O, H, L, C, AH, LD, MA10):
    m = r0s.shape[0]
    px = np.empty(m)
    xr = np.empty(m, np.int64)
    for i in range(m):
        p, x = sim_one(r0s[i], ens[i], stop, tgt, N, use_ma, O, H, L, C, AH, LD, MA10)
        px[i] = p
        xr[i] = x
    return px, xr


# ───────── 每檔的訊號與股票池（只用 ≤ 該列的資料；網站與計畫的規則都在這裡）
def stock_flags(dt, o, h, l, c, v, ed, er, cal):
    n = len(dt)
    gi = np.searchsorted(cal, dt)
    if len(ed):
        cp = np.concatenate(([1.0], np.cumprod(er)))
        G = cp[np.searchsorted(ed, dt, side="right")]     # 還原倍數：事件日起累乘（計畫第 9 節）
        pos = np.searchsorted(ed, dt)
        pc = np.minimum(pos, len(ed) - 1)
        exday = ed[pc] == dt
        M = np.where(exday, er[pc], 1.0)                  # 當天的倍數（只用來算漲跌停價）
    else:
        G = np.ones(n)
        exday = np.zeros(n, bool)
        M = np.ones(n)
    Oa, Ha, La, Ca = o * G, h * G, l * G, c * G
    LU = np.full(n, np.nan)
    LD = np.full(n, np.nan)
    if n > 1:
        LU[1:] = floor_tick(c[:-1] / M[1:] * 1.10)        # 漲停＝（前一日實際收盤 ÷ 當天倍數）× 1.1，取整
        LD[1:] = ceil_tick(c[:-1] / M[1:] * 0.90)           # 跌停：進位（見 ceil_tick）
    S = pd.Series
    ret = np.full(n, np.nan)
    if n > 1:
        ret[1:] = Ca[1:] / Ca[:-1] - 1
    vol = S(ret).rolling(20, min_periods=15).std().values            # 前 20 根日報酬標準差（含今天）
    ma10 = S(Ca).rolling(10).mean().values
    ma20 = S(Ca).rolling(20).mean().values
    ma60 = S(Ca).rolling(60).mean().values
    v20 = S(v).rolling(20).mean().values
    cnt = np.arange(1, n + 1)
    un = np.zeros(n, bool)                                 # 原因不明的跳空（非事件日，超過 10%＋0.6%）
    if n > 1:
        un[1:] = (~exday[1:]) & ((np.abs(Oa[1:] / Ca[:-1] - 1) > 0.106) | (np.abs(Ca[1:] / Ca[:-1] - 1) > 0.106))
    unc = S(un.astype(float)).rolling(60, min_periods=1).sum().values   # 近 60 根（含今天）
    pool = (c >= 10) & (cnt >= 120) & (v20 >= 500) & (unc == 0)          # 股票池（實際價）
    # S10：收盤 ≥ 漲停價 − 0.1 tick（網站 _is_limit_up）
    s10 = c >= LU - 0.1 * tick_of(LU)
    # S_BIAS：近 3 根的 60 日乖離，最小 ≤ −20%（網站 screen_bias，無確認條件）
    bias = (Ca / ma60 - 1) * 100
    m3 = S(bias).rolling(3, min_periods=1).min().values
    bias_f = m3 <= -20.0
    # S2：W底（網站 screen_s2 的整段版）
    pvh = piv_high(Ha, 3)
    s2 = np.zeros(n, np.bool_)
    s2_scan(Ha, La, Ca, ma10, ma20, ma60, v, c, pvh, 60, 10.0, 3, 20, s2)
    return dict(O=Oa, H=Ha, L=La, C=Ca, AO=o, AH=h, AC=c, LU=LU, LD=LD, MA10=ma10, VOL=vol,
                POOL=pool, S10=s10, BIAS=bias_f, S2=s2, EX=exday, GI=gi)


def load_raw():
    parts = []
    for f in sorted(glob.glob(os.path.join(DATA, "2*.csv.gz"))):
        d = pd.read_csv(f, dtype={"stock_id": str},
                        usecols=["date", "stock_id", "open", "high", "low", "close", "volume"])
        m = d.stock_id.str.fullmatch(r"[1-9]\d{3}") & ~d.stock_id.str.startswith("91")
        parts.append(d[m])
    df = pd.concat(parts, ignore_index=True).sort_values(["stock_id", "date"], kind="mergesort")
    return df.reset_index(drop=True)


def load_events():
    ev = pd.read_csv(EVT, dtype={"stock_id": str}, usecols=["date", "stock_id", "prev_close", "ref"])
    ev["r"] = ev.prev_close / ev.ref
    ev = ev.sort_values(["stock_id", "date"])
    return {sid: (g.date.values.astype(np.int64), g.r.values.astype(float)) for sid, g in ev.groupby("stock_id")}


STRATS = [  # 名稱, 訊號, 停損, 停利(0＝不設), 最多天數, 是否用 10 日線出場
    ("S10×甲", "S10", 0.08, 0.25, 250, False),
    ("S_BIAS×甲", "BIAS", 0.08, 0.25, 250, False),
    ("S_BIAS×乙", "BIAS", 0.15, 0.25, 60, False),
    ("S2×丁", "S2", 0.08, 0.0, 250, True),
]


def main():
    os.makedirs(OUT, exist_ok=True)
    raw = load_raw()
    evmap = load_events()
    cal = np.sort(raw.date.unique()).astype(np.int64)
    dup = int(raw.duplicated(["stock_id", "date"]).sum())
    print(f"讀入 {len(raw)} 列、{raw.stock_id.nunique()} 檔、{len(cal)} 個交易日；重複列 {dup}；{time.time()-T0:.1f}s", flush=True)

    codes = raw.stock_id.values
    starts = np.flatnonzero(np.r_[True, codes[1:] != codes[:-1]])
    ends = np.r_[starts[1:], len(raw)]
    dts = raw.date.values.astype(np.int64)
    ov, hv, lv, cv, vv = (raw[k].values.astype(float) for k in ["open", "high", "low", "close", "volume"])
    sids = [codes[a] for a in starts]
    F = {}
    rawd = {}
    lens = []
    for a, b in zip(starts, ends):
        sid = codes[a]
        ed, er = evmap.get(sid, (np.array([], np.int64), np.array([], float)))
        sl = slice(a, b)
        rawd[sid] = (dts[sl], ov[sl], hv[sl], lv[sl], cv[sl], vv[sl])
        f = stock_flags(dts[sl], ov[sl], hv[sl], lv[sl], cv[sl], vv[sl], ed, er, cal)
        for k, val in f.items():
            F.setdefault(k, []).append(val)
        lens.append(b - a)
    F = {k: np.concatenate(v) for k, v in F.items()}
    NR = len(F["GI"])
    SID = np.repeat(np.arange(len(sids)), lens).astype(np.int64)
    offs = np.r_[0, np.cumsum(lens)[:-1]]
    END = np.repeat(offs + np.array(lens), lens).astype(np.int64)  # 每列所屬檔的結束列（不含）
    GI = F["GI"].astype(np.int64)
    AO, LU = F["AO"], F["LU"]
    EB = np.zeros(NR, bool)                                # 第 r 列收盤後，隔天（同檔、連續交易日）買得到
    EB[:-1] = (SID[1:] == SID[:-1]) & (GI[1:] == GI[:-1] + 1) & (AO[1:] < LU[1:])
    glo = int(np.searchsorted(cal, SIG_LO))
    ghi = int(np.searchsorted(cal, SIG_HI, side="right") - 1)
    WIN = (GI >= glo) & (GI <= ghi)
    POOL = F["POOL"]
    elig = np.flatnonzero(POOL & EB)                       # 對照候選（同池、隔天買得到）
    eg = GI[elig]
    o2 = np.argsort(eg, kind="stable")
    elig, eg = elig[o2], eg[o2]
    O, H, L, C, AH, LD, MA10, VOL = (F[k] for k in ["O", "H", "L", "C", "AH", "LD", "MA10", "VOL"])
    AH = F["AH"]

    def run_entry(rows, stop, tgt, N, ma):
        return sim_many(rows + 1, END[rows], stop, tgt, N, ma, O, H, L, C, AH, LD, MA10)

    def yfrom(px, entry_rows):
        return px * (1 - SELL_C) / (O[entry_rows] * (1 + BUY_C)) - 1

    summary = []
    all_trades = []
    for si, (name, sig, stop, tgt, N, ma) in enumerate(STRATS):
        cand = np.flatnonzero(F[sig] & POOL & EB & WIN)
        lastx = np.full(len(sids), -1, np.int64)
        rows_t, xr_t = [], []
        for r in cand:
            s = SID[r]
            if GI[r] < lastx[s]:                           # 出場日之前的新訊號略過；出場當天可再做
                continue
            px, xr = sim_many(np.array([r + 1]), np.array([END[r]]), stop, tgt, N, ma, O, H, L, C, AH, LD, MA10)
            lastx[s] = GI[xr[0]]
            rows_t.append(r)
            xr_t.append(xr[0])
        rows_t = np.array(rows_t, np.int64)
        xr_t = np.array(xr_t, np.int64)
        y = yfrom(sim_many(rows_t + 1, END[rows_t], stop, tgt, N, ma, O, H, L, C, AH, LD, MA10)[0], rows_t + 1)
        c1 = np.full(len(rows_t), np.nan)
        c2 = np.full(len(rows_t), np.nan)
        c1all = np.full(len(rows_t), np.nan)
        n1 = np.zeros(len(rows_t), int)
        n2 = np.zeros(len(rows_t), int)
        n1all = np.zeros(len(rows_t), int)
        for k, r in enumerate(rows_t):
            g, s = GI[r], SID[r]
            lo, hi = np.searchsorted(eg, g, "left"), np.searchsorted(eg, g, "right")
            cc = elig[lo:hi]
            cc = cc[SID[cc] != s]
            vs = VOL[r]
            if np.isfinite(vs):
                vv_ = VOL[cc]
                cm = cc[(vv_ >= 0.8 * vs) & (vv_ <= 1.2 * vs)]   # 波動 0.8～1.2 倍（NaN 比較為 False）
            else:
                cm = cc[:0]
            rng = np.random.default_rng(1000 * si + k)
            p1 = cm if len(cm) <= 5 else rng.choice(cm, 5, replace=False)
            p2 = cc if len(cc) <= 5 else rng.choice(cc, 5, replace=False)
            if len(cm):
                pxa, _ = sim_many(cm + 1, END[cm], stop, tgt, N, ma, O, H, L, C, AH, LD, MA10)
                c1all[k] = yfrom(pxa, cm + 1).mean()
                n1all[k] = len(cm)
            if len(p1):
                px1, _ = sim_many(p1 + 1, END[p1], stop, tgt, N, ma, O, H, L, C, AH, LD, MA10)
                c1[k] = yfrom(px1, p1 + 1).mean()
                n1[k] = len(p1)
            if len(p2):
                px2, _ = sim_many(p2 + 1, END[p2], stop, tgt, N, ma, O, H, L, C, AH, LD, MA10)
                c2[k] = yfrom(px2, p2 + 1).mean()
                n2[k] = len(p2)
        df = pd.DataFrame({
            "strat": name, "sid": [sids[SID[r]] for r in rows_t], "sig_date": cal[GI[rows_t]],
            "entry_date": cal[GI[rows_t + 1]], "exit_date": cal[GI[xr_t]], "y": y,
            "c1": c1, "n1": n1, "c1_all": c1all, "n1_all": n1all, "c2": c2, "n2": n2,
            "sig_row": rows_t,
        })
        df.to_csv(os.path.join(OUT, f"trades_{si}.csv"), index=False, encoding="utf-8-sig")
        all_trades.append(df)
        summary.append(stat_row(name, df))
        print(f"{name}: {len(df)} 筆（{time.time()-T0:.1f}s）", flush=True)
    S = pd.DataFrame(summary)
    S.to_csv(os.path.join(OUT, "summary.csv"), index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print(S.to_string(index=False), flush=True)
    return dict(F=F, SID=SID, GI=GI, END=END, sids=sids, cal=cal, rawd=rawd, evmap=evmap,
                trades=pd.concat(all_trades, ignore_index=True), stats=S)


def stat_row(name, df):
    y = df.y.values
    cmp1 = np.isfinite(df.c1.values)
    d1 = (y - df.c1.values)[cmp1]
    byday = pd.DataFrame({"d": d1, "day": df.sig_date.values[cmp1]}).groupby("day").d.mean()
    cmp2 = np.isfinite(df.c2.values)
    cmpa = np.isfinite(df.c1_all.values)
    return {
        "策略": name, "筆數": len(df), "勝率": round(float((y > 0).mean()), 4),
        "每筆平均(扣成本)": round(float(y.mean()), 5),
        "有對照筆數": int(cmp1.sum()),
        "策略(同筆)": round(float(y[cmp1].mean()), 5),
        "波動相近隨機5檔平均": round(float(df.c1.values[cmp1].mean()), 5),
        "策略−對照": round(float(d1.mean()), 5),
        "策略−對照(每天平均一次)": round(float(byday.mean()), 5),
        "策略−全部合格平均": round(float((y - df.c1_all.values)[cmpa].mean()), 5),
        "策略−第二對照(隨便5檔)": round(float((y - df.c2.values)[cmp2].mean()), 5),
    }


def lookahead_test(res, n=20, seed=7):
    """隨機抽 n 筆交易：把該檔的行情與事件截到訊號日（含）以前，重算四個旗標，看訊號日那一列是否一樣。"""
    rng = np.random.default_rng(seed)
    tr = res["trades"]
    pick = tr.sample(n, random_state=seed)
    F, SIDa, GI, cal = res["F"], res["SID"], res["GI"], res["cal"]
    sigkey = {"S10×甲": "S10", "S_BIAS×甲": "BIAS", "S_BIAS×乙": "BIAS", "S2×丁": "S2"}
    ok = 0
    rows = []
    for _, t in pick.iterrows():
        r = int(t.sig_row)
        sid = t.sid
        dt, o, h, l, c, v = res["rawd"][sid]
        cut = dt <= int(t.sig_date)
        ed, er = res["evmap"].get(sid, (np.array([], np.int64), np.array([], float)))
        keep = ed <= int(t.sig_date)
        f = stock_flags(dt[cut], o[cut], h[cut], l[cut], c[cut], v[cut], ed[keep], er[keep], cal)
        same = {k: bool(f[k][-1] == F[k][r]) for k in ["POOL", "S10", "BIAS", "S2"]}
        good = all(same.values())
        ok += good
        rows.append((t.strat, sid, int(t.sig_date), good, sum(not x for x in same.values())))
    print(f"偷看測試：{ok}/{n} 筆截斷前後訊號一致", flush=True)
    for x in rows:
        if not x[3]:
            print("  不一致：", x, flush=True)
    return ok, n


def site_check(res, n_rand=300, n_pos=100, seed=11):
    """抽樣用網站原函式比對：S10 用實際價、S2／S_BIAS 用還原價（網站 screen_s2 沒有池子條件，這裡不套池子）。"""
    sys.path.insert(0, REPO)
    from scanner import screen_s10, screen_s2
    from scanner_course import screen_bias
    F, SID, GI, END, cal, sids = res["F"], res["SID"], res["GI"], res["END"], res["cal"], res["sids"]
    WIN = (GI >= np.searchsorted(cal, SIG_LO)) & (GI <= np.searchsorted(cal, SIG_HI, side="right") - 1)
    rng = np.random.default_rng(seed)
    win_rows = np.flatnonzero(WIN)
    pos = {k: np.flatnonzero(F[k] & WIN) for k in ["S10", "BIAS", "S2"]}
    sample = list(rng.choice(win_rows, n_rand, replace=False))
    for k in pos:
        sample += list(rng.choice(pos[k], min(n_pos, len(pos[k])), replace=False))
    mism = {"S10": [], "BIAS": [], "S2": []}
    cnt = {"S10": 0, "BIAS": 0, "S2": 0}
    for r in sample:
        r = int(r)
        sid = sids[SID[r]]
        a = int(np.searchsorted(SID, SID[r], "left"))
        sl = slice(a, r + 1)
        dts = [str(int(x)) for x in cal[GI[sl]]]
        if len(dts) < 65:
            continue
        dt_, o_, h_, l_, c_, v_ = res["rawd"][sid]
        loc = slice(0, r - a + 1)                              # rawd 與 F 的同一檔列順序一致
        # S10：實際價（網站用實際價算漲停）
        dfa = pd.DataFrame({"date": dts, "open": o_[loc], "high": h_[loc], "low": l_[loc],
                            "close": c_[loc], "volume": v_[loc]})
        hit = any(x["stock_id"] == sid for x in screen_s10({sid: dfa}))
        mine = bool(F["S10"][r])
        cnt["S10"] += 1
        if hit != mine:
            mism["S10"].append((sid, dts[-1], mine, hit))
        # S2、S_BIAS：還原價（我們的還原收盤與網站函式同樣用 close 判斷；成交量用張）
        dfr = pd.DataFrame({"date": dts, "open": F["O"][sl], "high": F["H"][sl], "low": F["L"][sl],
                            "close": F["C"][sl], "volume": v_[loc]})
        hit2 = any(x["stock_id"] == sid for x in screen_s2({sid: dfr}))
        cnt["S2"] += 1
        if hit2 != bool(F["S2"][r]):
            mism["S2"].append((sid, dts[-1], bool(F["S2"][r]), hit2))
        # 網站 screen_bias 有收盤≥10 門檻；我們的旗標不含價格門檻。兩邊（實際與還原）都 ≥10 才比，跨 10 元的列略過
        a10, b10 = c_[r - a] >= 10, F["C"][r] >= 10
        if a10 != b10:
            continue
        hit3 = any(x["stock_id"] == sid for x in screen_bias({sid: dfr}))
        cnt["BIAS"] += 1
        if hit3 != (bool(F["BIAS"][r]) and bool(a10)):
            mism["BIAS"].append((sid, dts[-1], bool(F["BIAS"][r]), hit3))
    for k in mism:
        print(f"網站比對 {k}：抽 {cnt[k]} 列，不一致 {len(mism[k])} 列；前 5 例 {mism[k][:5]}", flush=True)
    return mism


def vv_of(res, sl):
    return res["F"]["VV"][sl] if "VV" in res["F"] else res["VOLRAW"][sl]


if __name__ == "__main__":
    if "--check" in sys.argv:
        res = main()
        lookahead_test(res)
        site_check(res)
        print(f"檢查完成 {time.time()-T0:.1f}s", flush=True)
    else:
        res = main()
        print(f"主程式完成 {time.time()-T0:.1f}s", flush=True)
