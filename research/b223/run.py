"""B223 回測：15／30／60 分三個進場＋「最好的時機」小搜尋——規則見 PLAN.md（跑之前寫死）
python research/b223/run.py  → results/b223.json、REPORT.md"""
import json
import os
import sys
from collections import Counter

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "research", "b94"))
from wave import engine as E, intraday as I  # noqa: E402
import entry as EN  # noqa: E402
from run60 import bh, boot  # noqa: E402

I.set_params(json.load(open(os.path.join(ROOT, "wave", "stats.json"), encoding="utf-8")))
COST, MAX_DAYS, N_PLAC, WARM, CUT = 0.0002, 20, 5, 60, "2025-07-01"
RNG = np.random.default_rng(223)
theta = lambda h, l, c, deg: I.theta(h, l, c, E.deg_cfg(deg))   # noqa: E731
# 代號 → (進場, 停損, 目標, 最低風報比)
ORIG = {"E15 原始": ("E15", "L3", "O", 0), "E30 原始": ("E30", "L3", "O", 0), "E60 原始": ("E60", "L3", "O", 0)}
GRID = {}
for k in ("E15", "E30", "E60"):
    GRID[f"{k}｜停損墊高低點｜結構目標≥1:2"] = (k, "HL", "S", 2)
    GRID[f"{k}｜停損墊高低點｜固定1:2"] = (k, "HL", "2R", 0)
    GRID[f"{k}｜停損L3｜固定1:2"] = (k, "L3", "2R", 0)
GRID["EP 等回踩｜停損L3｜目標H0"] = ("EP", "L3", "S", 0)
GRID["EP 等回踩｜停損L3｜固定1:2"] = ("EP", "L3", "2R", 0)


def load():
    m = pd.read_csv(os.path.join(HERE, "data", "twii_15m.csv"))
    d = m["date"].str[:10]
    m["d"] = d.map({x: k for k, x in enumerate(dict.fromkeys(d))})
    return m


def hold(v, j0, stop, target, fill_bar):
    """第 j0 根成交後抱到出場（v 已轉方向，一律當做多）；fill_bar＝掛單在盤中成交，那根只看停損"""
    o, h, l, c, day = v["o"], v["h"], v["l"], v["c"], v["day"]
    for j in range(j0, len(c)):
        if j > j0:
            if day[j] - day[j0] >= MAX_DAYS:
                return o[j], "time", j, False
            if o[j] <= stop:
                return o[j], "stop", j, False
            if o[j] >= target:
                return o[j], "target", j, False
        t = h[j] >= target and not (j == j0 and fill_bar)
        if l[j] <= stop:
            return stop, "stop", j, bool(t)
        if t:
            return target, "target", j, False
    return c[-1], "open", len(c) - 1, False


def row(v, s, j, e, S, T, fill_bar, dates):
    x, why, jx, both = hold(v, j, S, T, fill_bar)
    pts = x - e - COST * abs(e)
    return {"date": dates[j], "s": s, "e": s * e, "S": s * S, "T": s * T, "x": s * x, "why": why, "both": both, "j": int(j), "jx": int(jx),
            "R": pts / (e - S), "pts": pts, "rr": (T - e) / (e - S), "be": (e - S) / (T - S)}


def trades(V, SG, spec, dates, sides=(1, -1)):
    kind, stop, tgt, rr = spec
    n = len(dates)
    ev = sorted(((x["i"], s, x) for s in sides for x in SG[s] if x["kind"] == kind), key=lambda t: t[0])
    cand, skip = [], Counter()
    for i, s, x in ev:
        v = V[s]
        if i + 1 >= n:
            continue
        if kind != "EP":
            j, e, fb = i + 1, float(v["o"][i + 1]), False
        else:                                                          # 掛單等回踩：跌到掛單價成交（跳空用開盤價）；過期或先跌破 L3 就取消
            j = next((k for k in range(i + 1, n) if v["day"][k] >= x["until"] or v["l"][k] <= x["lv"]), None)
            if j is None or v["day"][j] >= x["until"]:
                skip["沒等到"] += 1
                continue
            e, fb = min(float(v["o"][j]), x["lv"]), float(v["o"][j]) > x["lv"]
        lv = EN.levels(x, e, stop, tgt, rr)
        if not lv:
            skip["風報比或價位不合"] += 1
            continue
        cand.append((j, s, e, lv, fb))
    out, busy = [], -1
    for j, s, e, (S, T), fb in sorted(cand, key=lambda t: t[0]):
        if j <= busy:
            skip["手上還有單"] += 1
            continue
        out.append(row(V[s], s, j, e, S, T, fb, dates))
        busy = out[-1]["jx"]
    return out, dict(skip)


def placebo(V, tr, dates, start):
    yr = np.array([d[:4] for d in dates])
    by = {y: np.where((yr == y) & (np.arange(len(dates)) >= start) & (np.arange(len(dates)) < len(dates) - 2))[0] for y in set(yr)}
    out = []
    for t in tr:
        v, dS, dT = V[t["s"]], abs(t["e"] - t["S"]) / t["e"], abs(t["T"] - t["e"]) / t["e"]
        for k in RNG.choice(by[t["date"][:4]], N_PLAC):
            j = int(k) + 1
            e = float(v["o"][j])
            out.append(row(v, t["s"], j, e, e - dS * abs(e), e + dT * abs(e), False, dates))
    return out


def summ(tr):
    if not tr:
        return {"n": 0}
    P, R = np.array([t["pts"] for t in tr]), np.array([t["R"] for t in tr])
    eq = np.r_[0, np.cumsum(P)]
    mx = st = 0
    for p in P:
        st = st + 1 if p <= 0 else 0
        mx = max(mx, st)
    return {"n": len(tr), "win": round(float((P > 0).mean()), 4), "breakeven": round(float(np.mean([t["be"] for t in tr])), 4),
            "R": round(float(R.mean()), 4), "pts": round(float(P.mean()), 1), "sum": round(float(P.sum())), "mdd": round(float((np.maximum.accumulate(eq) - eq).max())),
            "streak": mx, "why": dict(Counter(t["why"] for t in tr)), "both": sum(t["both"] for t in tr),
            "risk": round(float(np.median([abs(t["e"] - t["S"]) for t in tr]))), "rr": round(float(np.median([t["rr"] for t in tr])), 2),
            "days": round(float(np.median([(t["jx"] - t["j"]) / 18 for t in tr])), 1)}


def test(tr, pl):
    return boot([t["R"] for t in tr], [p["R"] for p in pl], np.array([t["date"][:7] for t in tr]), np.array([p["date"][:7] for p in pl])) if tr else None


def main():
    m = load()
    dates = m["date"].tolist()
    b = EN.bars(m.o, m.h, m.l, m.c, m.d.values, theta)
    start = int(np.argmax(m.d.values >= WARM))
    V = {s: EN.side_view(b, s) for s in (1, -1)}
    SG = {s: [x for x in EN.scan(V[s])[0] if x["i"] >= start] for s in V}
    print("訊號數", {s: dict(Counter(x["kind"] for x in SG[s])) for s in V})
    res, T = {"orig": {}, "grid": {}, "tests": {}, "signals": {str(s): dict(Counter(x["kind"] for x in SG[s])) for s in V}}, {}
    prim = {}
    for nm, sp in ORIG.items():
        for side, sd in (("做多", (1,)), ("做空", (-1,))):
            tr, sk = trades(V, SG, sp, dates, sd)
            pl = placebo(V, tr, dates, start)
            t = test(tr, pl)
            res["orig"][f"{nm}・{side}"] = {**summ(tr), "plac": summ(pl), "test": t, "skip": sk,
                                          "yr": {y: [round(float(np.mean([x["R"] for x in tr if x["date"][:4] == y])), 3), sum(x["date"][:4] == y for x in tr)] for y in sorted({x["date"][:4] for x in tr})}}
            T[f"{nm}・{side}"] = tr
            if side == "做多":
                prim[f"{nm}・{side}"] = t
    for nm, sp in GRID.items():
        tr, sk = trades(V, SG, sp, dates)
        T[nm] = tr
        res["grid"][nm] = {"front": summ([t for t in tr if t["date"] < CUT]), "skip": sk}
    ok = {k: g["front"]["R"] for k, g in res["grid"].items() if g["front"]["n"] >= 20}
    best = max(ok, key=ok.get) if ok else None
    res["best"] = best
    if best:
        bk = [t for t in T[best] if t["date"] >= CUT]
        pl = placebo(V, bk, dates, start)
        t = test(bk, pl)
        prim["後段：" + best] = t
        old = json.load(open(os.path.join(ROOT, "research", "b209", "results", "b209.json")))["trades_new"]
        old = [x for x in old if x["date"] >= CUT]
        res["back"] = {**summ(bk), "plac": summ(pl), "test": t, "long": summ([x for x in bk if x["s"] > 0]), "short": summ([x for x in bk if x["s"] < 0]),
                       "b209_same": {"n": len(old), "win": round(float(np.mean([x["pts"] > 0 for x in old])), 4), "R": round(float(np.mean([x["R"] for x in old])), 4),
                                     "sum": round(float(sum(x["pts"] for x in old)))}}
    q = bh({k: (t or {}).get("p") for k, t in prim.items()})
    res["tests"] = {k: ({**t, "q": round(q[k], 4)} if t else None) for k, t in prim.items()}
    for nm in GRID:                                                    # 非主要：後段的完整表（選完才看）
        res["grid"][nm]["back"] = summ([t for t in T[nm] if t["date"] >= CUT])
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    json.dump({"res": res, "trades": T}, open(os.path.join(HERE, "results", "b223.json"), "w"), ensure_ascii=False, indent=1, default=float)
    return res


if __name__ == "__main__":
    r = main()
    print(json.dumps(r["tests"], ensure_ascii=False, indent=0))
    for k, g in r["orig"].items():
        print(k, {x: g.get(x) for x in ("n", "win", "breakeven", "R", "pts", "sum", "mdd", "risk", "rr", "days", "skip", "yr")}, "隨機", (g["plac"].get("win"), g["plac"].get("R")), g["test"])
    for k, g in r["grid"].items():
        print(k, "| 前", {x: g["front"].get(x) for x in ("n", "win", "breakeven", "R", "sum")}, "| 後", {x: g["back"].get(x) for x in ("n", "win", "breakeven", "R", "sum")}, g["skip"])
    print("選出", r["best"], json.dumps(r.get("back"), ensure_ascii=False))
