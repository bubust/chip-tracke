"""B240 選股考卷（規則見 PLAN-stock.md）。python run_stk.py seen｜exam｜seen_chip｜exam_chip
seen＝2021-10～2026-10 看過的資料，只用來確認程式跟以前的數字對得上；exam＝2010～2021-07，只開一次。"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd

import stk as K
from run_fut import bh, boot

MODE = sys.argv[1] if len(sys.argv) > 1 else "seen"                                     # seen｜exam｜seen_chip｜exam_chip
BASE = MODE.split("_")[0]
EX = {"甲": (.08, .25, 250), "乙": (.15, .25, 60), "丙": (9., 1e9, 60), "丁": (.08, 1e9, 250), "只拿掉停損": (9., .25, 250), "只放寬停損": (.15, .25, 250)}
MAIN = ["甲", "乙", "丙", "丁"]
STR = ["S2", "S10", "S_BIAS", "S_BREAKBOTTOM", "S_KDJ_LOW", "S_RSI_OS", "S_RSI_HOT", "S_STRONG", "S_FIB", "S1", "S_FBD"]


def ma10_exit(P, O, H, L, C, lup, ldn, need, low=None, cap=250):
    """丁：盤中 −8% 停損；收盤跌破 10 日線 → 隔天開盤賣。low 有給＝自由人版（收盤跌破訊號日低點 → 隔天開盤賣）"""
    T, S = C.shape
    if low is None:
        m = np.full((T, S), np.nan)
        for s in range(S):
            t = np.where(np.isfinite(C[:, s]))[0]
            if len(t) >= 10:
                m[t, s] = K.sma(C[t, s], 10)
        return _trail(O, H, L, C, lup, ldn, need, m, m * 0, False, cap)
    return _trail(O, H, L, C, lup, ldn, need, low * 0, low, True, cap)


@K.njit(parallel=True, cache=True)
def _trail(O, H, L, C, lup, ldn, need, m, low, fixed, cap):
    T, S = C.shape
    R, X = np.full((T, S), np.nan), np.zeros((T, S), np.int32)
    for s in K.prange(S):
        for t in range(T - 1):
            e = t + 1
            if not need[t, s] or not np.isfinite(C[e, s]) or lup[e, s]:
                continue
            p, k, pend, out, last, x = O[e, s], 0, False, np.nan, np.nan, e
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
                if L[j, s] <= p * .92:
                    if ldn[j, s] and j > e:
                        pend = True
                        continue
                    out = p * .92 if j == e or O[j, s] > p * .92 else O[j, s]
                    break
                if C[j, s] < (low[t, s] if fixed else m[j, s]):
                    pend = True
            if not np.isfinite(out):
                out = last
            R[t, s] = out * (1 - K.SELL) / (p * (1 + K.BUY)) - 1
            X[t, s] = x
    return R, X


def trades(sig, R, X, lo, hi):
    """同一檔一次只抱一筆"""
    out = []
    for s in np.where(sig.any(axis=0))[0]:
        end = -1
        for t in np.where(sig[:, s])[0]:
            if t < lo or t > hi or t < end or not np.isfinite(R[t, s]):
                continue
            out.append((t, s))
            end = X[t, s]
    return np.array(out, int).reshape(-1, 2)


def index(base, dates):
    """加權指數收盤，對齊到 dates"""
    tx = pd.read_csv(os.path.join(K.HERE, "data", "taiex.csv") if base == "exam" else os.path.join(K.SEEN, "b82", "data", "taiex.csv"), names=["date", "close"], dtype=str)
    tx["date"] = tx.date.str.replace("-", "")
    tx["close"] = pd.to_numeric(tx.close, errors="coerce")
    tx = tx.dropna().sort_values("date")                                          # 檔案沒有標題列、也沒照日期排
    return tx.drop_duplicates("date").set_index("date").close.reindex(dates).ffill()


def chips(P, d, raw=False):
    """外資、投信當天買賣超（張數不重要，只看正負）→ 連買天數"""
    dates, sids = P["dates"], P["sids"]
    F, T_ = np.full(P["C"].shape, np.nan), np.full(P["C"].shape, np.nan)
    have = np.zeros(len(dates), bool)
    for t, x in enumerate(dates):
        fs = [os.path.join(d, f"{x}.{m}.csv.gz") for m in ("tw", "tp")]
        if not all(map(os.path.exists, fs)):
            continue
        q = pd.concat([pd.read_csv(f, dtype={"stock_id": str}) for f in fs])
        q = q[q.stock_id.isin(set(sids))].drop_duplicates("stock_id")
        j = np.searchsorted(sids, q.stock_id.to_numpy())
        F[t], T_[t] = 0, 0                                                       # 表上沒有＝那天沒有買賣
        F[t, j], T_[t, j] = pd.to_numeric(q.foreign), pd.to_numeric(q.trust)
        have[t] = True

    def run(a):
        out = np.zeros(a.shape, int)
        for t in range(len(a)):
            out[t] = np.where(a[t] > 0, (out[t - 1] if t else 0) + 1, 0)
        return out
    if raw:
        return T_, run(T_), have
    return run(F), run(T_), have


def trust(P, d):
    """投信當天買賣超（股）、連買天數、哪幾天有資料"""
    return chips(P, d, raw=True)


def main():
    t0 = time.time()
    exam, chip = MODE.startswith("exam"), MODE.endswith("_chip")
    if exam:
        P = K.load(K.files_exam(), os.path.join(K.HERE, "data", "ev", "events_old.csv"), os.path.join(K.HERE, "data", "exam.npz"))
    else:
        P = K.load(K.files_seen(), os.path.join(K.SEEN, "best", "data", "events.csv"), os.path.join(K.HERE, "data", "seen.npz"))
    dates = P["dates"]
    print(MODE, dates[0], dates[-1], P["C"].shape, "原因不明的跳空", int(P["U"].sum()), round(time.time() - t0))
    A = [P[k] * P["G"] for k in "OHLC"]
    lo, hi = (0, len(dates) - 2) if exam else (np.searchsorted(dates, "20240701"), np.searchsorted(dates, "20261020"))
    sig, pool, lup, ldn, tv = K.panel_par(P, os.path.join(K.HERE, "data", f"{BASE}.npz"))
    print("訊號好了", round(time.time() - t0))
    ret = pd.DataFrame(A[3]).ffill().pct_change(fill_method=None).to_numpy()
    sd = pd.DataFrame(ret).rolling(20, min_periods=15).std().to_numpy()
    out = {e: K.outcomes(*A, lup, ldn, pool, *EX[e]) for e in EX if e != "丁"}
    out["丁"] = ma10_exit(P, *A, lup, ldn, pool)
    out["自由人"] = ma10_exit(P, *A, lup, ldn, pool, low=A[2], cap=60)
    print("每一格的買賣結果好了", round(time.time() - t0))
    med = np.nanmedian(np.where(pool, tv, np.nan), axis=1)
    ix = index("exam" if exam else "seen", dates)
    m60 = ix.rolling(60).mean()
    # 非主要：恐慌日（股票池裡 ≥5% 的股票出現負乖離訊號）隔天買「股票池隨便一檔」的平均，只列數字
    pc = (sig["S_BIAS"] & pool).sum(axis=1) / np.maximum(pool.sum(axis=1), 1)
    last, ev = -99, []
    for t in np.where(pc >= .05)[0]:
        if t - last > 60 and lo <= t <= hi:
            ev.append(dict(day=str(dates[t]), share=round(float(pc[t]) * 100, 1), pool60=round(float(np.nanmean(np.where(pool[t], out["丙"][0][t], np.nan))) * 100, 1),
                           idx60=round(float(ix.iloc[min(t + 60, len(ix) - 1)] / ix.iloc[t] - 1) * 100, 1)))
            last = t
    print("恐慌日", ev)
    json.dump(ev, open(os.path.join(K.HERE, "results", f"panic_{MODE}.json"), "w", encoding="utf-8"), ensure_ascii=False)
    up = ((ix > m60) & (m60 > m60.shift(1))).to_numpy()
    first3 = up & ((ix <= m60).rolling(4).sum().to_numpy() > 0)                    # 加權站上且上彎的季線後 3 個交易日內
    U = {f"{a}×{e}": (sig[a], e) for a in STR for e in EX}
    U["漲停＋不追高＋成交大×甲"] = (sig["S10"] & sig["near20"] & (tv >= med[:, None]), "甲")
    U["負乖離＋止跌確認×乙"] = (sig["BIAS_OK"], "乙")
    U["負乖離或破底翻×乙"] = (sig["S_BIAS"] | sig["S_BREAKBOTTOM"], "乙")
    U["自由人2009"] = (sig["up5"] & first3[:, None], "自由人")
    P2 = {}
    if chip:                                                                         # 第二階段：籌碼加分條件，自己一組檢定
        f3, t2, have = chips(P, os.path.join(K.HERE, "data", "inst") if exam else os.path.join(K.SEEN, "b82", "data", "inst"))
        print("有法人資料的天數", int(have.sum()), dates[have][0], dates[have][-1])
        ca, cb = (f3 >= 3) & (t2 >= 2), (f3 >= 3) & (t2 >= 1)
        U = {"W底＋外資連買3＋投信連買2×甲": (sig["S2"] & ca, "甲"), "假跌破＋投信買＋外資連買3×甲": (sig["S_FBD"] & cb, "甲")}
        P2 = dict(zip(U, (ca, cb)))
        U.update({"W底（同一段、不加條件）×甲": (sig["S2"] & have[:, None], "甲"), "假跌破（同一段、不加條件）×甲": (sig["S_FBD"] & have[:, None], "甲")})
    main_ = list(P2) if chip else [k for k in U if k.split("×")[-1] in MAIN or "×" not in k]
    above = (ix >= m60).to_numpy()
    for e in ([] if chip else MAIN):
        U[f"負乖離（加權在季線上）×{e}"] = (sig["S_BIAS"] & above[:, None], e)
        U[f"負乖離（加權在季線下）×{e}"] = (sig["S_BIAS"] & ~above[:, None], e)
    ym, yr = np.array([int(d[:6]) for d in dates]), np.array([int(d[:4]) for d in dates])
    half = ym <= (201512 if exam else 202506)
    rows, keep = [], {}
    for i, (nm, (sg, e)) in enumerate(U.items()):
        R, X = out[e]
        tr = trades(sg & pool, R, X, lo, hi)
        if len(tr) < 5:
            print(nm, "筆數太少", len(tr))
            continue
        rng = np.random.default_rng(2400 + i)
        c1, c2, w1, c3 = (np.full(len(tr), np.nan) for _ in range(4))
        order = np.argsort(tr[:, 0], kind="stable")
        tr = tr[order]
        for t in np.unique(tr[:, 0]):
            cand = np.where(pool[t] & np.isfinite(R[t]) & np.isfinite(sd[t]))[0]
            for q in np.where(tr[:, 0] == t)[0]:
                s = tr[q, 1]
                a = cand[cand != s]
                if len(a):
                    c2[q] = R[t, rng.choice(a, min(5, len(a)), replace=False)].mean()
                    g = a[P2[nm][t, a]] if nm in P2 else []
                    if len(g):
                        c3[q] = R[t, rng.choice(g, min(5, len(g)), replace=False)].mean()
                    b = a[(sd[t, a] >= .8 * sd[t, s]) & (sd[t, a] <= 1.2 * sd[t, s])]
                    if len(b):
                        z = R[t, rng.choice(b, min(5, len(b)), replace=False)]
                        c1[q], w1[q] = z.mean(), (z > 0).mean()                 # 勝率要一檔一檔算，不能用 5 檔平均後的正負
        y = R[tr[:, 0], tr[:, 1]]
        T = pd.DataFrame(dict(t=tr[:, 0], s=tr[:, 1], y=y, c1=c1, c2=c2, w1=w1, x=X[tr[:, 0], tr[:, 1]]))
        T["ym"], T["yr"], T["h"] = ym[T.t], yr[T.t], half[T.t]
        keep[nm] = T
        w = T.dropna(subset=["c1"])
        d = w.y - w.c1
        m, a, b, p = boot(d, w.ym)
        day = d.groupby(w.t).mean()
        yy = d.groupby(w.yr).mean()
        rows.append(dict(name=nm, main=nm in main_, n=len(T), win=(y > 0).mean(), y=y.mean(), med=np.median(y), cwin=w.w1.mean(), c1=w.c1.mean(), c2=np.nanmean(c2),
                         d=m, lo=a, hi=b, p=p, d2=float(np.nanmean(y - c2)), d3=float(np.nanmean(y - c3)) if np.isfinite(c3).any() else np.nan, h1=d[w.h].mean(), h2=d[~w.h].mean(), day=day.mean(), days=len(day), yrs=f"{(yy > 0).sum()}/{len(yy)}",
                         hold=float((T.x - T.t).mean()), worst=float(np.percentile(y, 5))))
    Z = pd.DataFrame(rows)
    Z["q"] = np.nan
    Z.loc[Z.main, "q"] = bh(Z[Z.main].p.to_numpy())
    Z["ok"] = Z.main & (Z.d > 0) & (Z.lo > 0) & (Z.q < .05) & (Z.y > 0) & (Z.d2 > 0) & (Z.h1 > 0) & (Z.h2 > 0) & (Z.day > 0) & (Z.n >= 300)
    os.makedirs(os.path.join(K.HERE, "results"), exist_ok=True)
    Z.to_json(os.path.join(K.HERE, "results", f"stk_{MODE}.json"), orient="records", force_ascii=False, indent=1)
    pd.to_pickle(keep, os.path.join(K.HERE, "data", f"stk_{MODE}_trades.pkl"))
    pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_rows", 200, "display.unicode.east_asian_width", True)
    S = Z.copy()
    for c in ("win", "y", "med", "cwin", "c1", "c2", "d", "lo", "hi", "d2", "d3", "h1", "h2", "day", "worst"):
        S[c] = (S[c] * 100).round(2)
    print(S.drop(columns=["p"]).round(3).to_string())
    pd.Series(pool.sum(axis=1), index=yr).groupby(level=0).mean().round(0).to_frame("每天股票池檔數").to_csv(os.path.join(K.HERE, "results", f"pool_{MODE}.csv"))
    print("秒", round(time.time() - t0))


if __name__ == "__main__":
    main()
