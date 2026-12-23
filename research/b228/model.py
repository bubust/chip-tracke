"""B228 第 8 類：把轉折的數字合成一條線性公式（練習段算係數）。python research/b228/model.py → results/model.json"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib as L  # noqa: E402
import search as S  # noqa: E402

NAMES = ["15分方向×幾倍", "30分方向×幾倍", "60分方向×幾倍", "15分回檔", "30分回檔", "60分回檔", "日線20均距離", "日線5均距離", "這一盤漲跌", "前盤收起漲跌", "近1小時", "近4小時", "近一天",
         "美股時段×這一盤漲跌", "日盤×這一盤漲跌"]


def feats(b, cx):
    n = len(b.c)
    al = np.arange(n)
    U = S.th5(cx["P"][60], al)
    F, run = [], {}
    for tf in (15, 30, 60):
        p = cx["P"][tf]
        s0, x0, D, K, W = S.running(b.c, b.h, b.l, p["at"], p["tail"], p["p"], p["t"])
        u = S.th5(p, al)
        run[tf] = (D * np.abs(x0 / s0 - 1) / u, (b.c / x0 - 1) / u)
    F += [run[t][0] for t in (15, 30, 60)] + [run[t][1] for t in (15, 30, 60)]
    d = L.daily(b)
    di = b.td - b.td[0]
    for m in (20, 5):
        ma = np.convolve(d.c, np.ones(m) / m)[:len(d.c)]
        F.append(np.where(di > m, (b.c / ma[np.maximum(di - 1, 0)] - 1) / U, 0))
    g = b.td * 2 + b.sess
    st = np.where(np.r_[True, g[1:] != g[:-1]])[0]
    w = np.searchsorted(st, al, side="right") - 1
    so = (b.c / b.o[st][w] - 1) / U
    pc = (b.c / np.r_[b.o[0], b.c[st[1:] - 1]][w] - 1) / U
    lag = lambda k: (b.c / np.r_[np.full(k, b.c[0]), b.c[:-k]] - 1) / U   # noqa: E731
    F += [so, pc, lag(12), lag(48), lag(228), so * cx["us"], so * b.sess]
    X = np.column_stack(F)
    return np.clip(np.nan_to_num(X), -5, 5), U


def fit(X, y, lam):
    A = X.T @ X + lam * np.eye(X.shape[1]) * len(y)
    return np.linalg.solve(A, X.T @ y)


def pred(b, hz):
    cx = S.ctx(b)
    X, U = feats(b, cx)
    ix = np.where((b.hm % 60 == 55) | ((b.sess == 1) & (b.hm % 60 == 40)))[0]
    ix = ix[(ix > 5000) & (ix + 1 + hz < len(b.c))]
    y = (b.c[ix + hz] / b.o[ix + 1] - 1) / U[ix]
    tr = (b.date[ix] >= "2021-07-01") & (b.date[ix] < "2024")
    sg = X[ix][tr].std(0)
    w = fit(X[ix][tr] / sg, np.clip(y[tr], -4, 4), .02)
    return cx, X, U, ix, y, tr, sg, w, X[ix] / sg @ w


if __name__ == "__main__":
    b = L.load()
    out = {}
    for hz in (24, 48, 96):
        cx, X, U, ix, y, tr, sg, w, ph = pred(b, hz)
        # 練習段自己交叉驗證：一個月留出來、其他月算係數
        mon = np.array([x[:7] for x in b.date[ix]])[tr]
        Xt, yt = X[ix][tr] / sg, np.clip(y[tr], -4, 4)
        cv = np.zeros(len(yt))
        for m in np.unique(mon):
            a = mon != m
            cv[~a] = Xt[~a] @ fit(Xt[a], yt[a], .02)
        print("==", hz * 5 // 60, "小時  交叉驗證相關", round(float(np.corrcoef(cv, yt)[0, 1]), 4))
        print("  係數", {n: round(float(v), 3) for n, v in zip(NAMES, w)})
        r = np.sign(cv) * (b.c[ix + hz] / b.o[ix + 1] - 1)[tr] * 100
        for q in (.5, .8, .9):
            k = np.abs(cv) >= np.quantile(np.abs(cv), q)
            print("  最強", round(1 - q, 1), "n", k.sum(), "平均%", round(r[k].mean() - .02, 4), "方向對", round((r[k] > 0).mean(), 3), "t", round(r[k].mean() / r[k].std() * np.sqrt(k.sum() / max(1, hz / 12)), 2))
        out[hz] = {"w": w.tolist(), "sg": sg.tolist(), "q80": float(np.quantile(np.abs(ph[tr]), .8)), "q90": float(np.quantile(np.abs(ph[tr]), .9))}
    json.dump(out, open(os.path.join(HERE, "results", "model.json"), "w"), ensure_ascii=False, indent=1)
