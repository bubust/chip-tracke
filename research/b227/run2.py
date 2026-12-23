"""B227 第二輪：尾盤順勢／開盤區間／美股開盤（規則見 PLAN.md）：python research/b227/run2.py → results/b227_2.json"""
import json
import os
import sys
from collections import defaultdict

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import data as DT  # noqa: E402
import run as X  # noqa: E402

COST = 0.0002


def load():
    d, info = DT.load5()
    t = pd.to_datetime(d.ts, unit="s", utc=True)
    tw = t.dt.tz_convert("Asia/Taipei").dt.tz_localize(None)
    d["hm"] = (tw.dt.hour * 60 + tw.dt.minute).to_numpy()
    d["date"] = tw.dt.strftime("%Y-%m-%d")
    nyt = t.dt.tz_convert("America/New_York")
    d["ny"] = (nyt.dt.hour * 60 + nyt.dt.minute).to_numpy()
    # 每晚的代號＝那晚 15:00 的日期
    d["nd"] = (tw - pd.Timedelta(hours=6)).dt.strftime("%Y-%m-%d")
    return d, {x[0] for x in info}


def sessions(d):
    """{(日期, day/night): 那一盤 5 分 K 的 index 範圍}"""
    day = (d.hm >= 525) & (d.hm < 825)
    ngt = (d.hm >= 900) | (d.hm < 300)
    S = {}
    for nm, mk, key in (("day", day, "date"), ("night", ngt, "nd")):
        x = d[mk]
        for k, g in x.groupby(key, sort=True):
            if len(g) >= (55 if nm == "day" else 150):              # 缺太多的不做（正常 60／168 根）
                S[(k, nm)] = g.index.to_numpy()
    return S


def trade(d, j, end, sd, stop_pct=None, stop=None):
    """第 j 根開盤進，到 end 那根開盤出；回 dict"""
    o, h, l = d["_o"], d["_h"], d["_l"]
    e = o[j]
    s = e * (1 - sd * stop_pct) if stop is None else stop
    if sd * (e - s) <= 0:
        return None
    x, why = o[end], "time"
    for k in range(j, end):
        if k > j and sd * (o[k] - s) <= 0:
            x, why = o[k], "stop"
            break
        if (l[k] <= s) if sd > 0 else (h[k] >= s):
            x, why = s, "stop"
            break
    risk = abs(e - s) / e
    ret = sd * (x / e - 1) - COST
    return {"j": j, "end": end, "side": sd, "sp": risk, "ret": ret, "R": ret / risk, "why": why}


def at(ix, hm, v):
    w = np.where(hm[ix] == v)[0]
    return int(ix[w[0]]) if len(w) else None


def signals(d, S, rolls):
    hm, ny, c, h, l = d["_hm"], d["_ny"], d["_c"], d["_h"], d["_l"]
    out = {"A": [], "B": [], "C": []}
    pc = None
    for (k, nm) in sorted(S):
        ix = S[(k, nm)]
        if nm == "day":
            prev, pc = pc, float(c[ix[-1]])
            if k in rolls:
                continue
            end = at(ix, hm, 820)
            j, q = at(ix, hm, 780), at(ix, hm, 775)
            if prev and end and j and q and abs(c[q] / prev - 1) >= 0.01:
                out["A"].append((k, j, end, 1 if c[q] > prev else -1, None))
            a = ix[hm[ix] < 555]
            w = ix[(hm[ix] >= 555) & (hm[ix] < 690)]
            if len(a) >= 6 and end:
                out["B"] += brk(k, a, w, end, c, h, l)
        else:
            nyo = np.where((ny[ix] >= 570) & (ny[ix] < 690))[0]
            end = at(ix, hm, 295)
            if len(nyo) and end:
                w = ix[nyo]
                a = ix[ix < w[0]]
                if len(a) >= 60:
                    out["C"] += brk(k, a, w, end, c, h, l)
    return out


def brk(k, a, w, end, c, h, l):
    hi, lo = h[a].max(), l[a].min()
    for q in w:
        sd = 1 if c[q] > hi else -1 if c[q] < lo else 0
        if sd:
            return [(k, int(q) + 1, end, sd, (hi + lo) / 2)] if q + 1 < end else []
    return []


def summ(tr):
    if not tr:
        return {"n": 0}
    r, R_ = np.array([t["ret"] for t in tr]), np.array([t["R"] for t in tr])
    eq = np.cumsum(r)
    yr = sorted({t["date"][:4] for t in tr})
    return {"n": len(tr), "win": float((r > 0).mean()), "R": float(R_.mean()), "ret%": float(r.mean() * 100), "R_cost2x": float(((r - COST) / np.array([t["sp"] for t in tr])).mean()),
            "pts_now": float(r.mean() * 37800), "mdd%": float((np.maximum.accumulate(np.r_[0, eq]) - np.r_[0, eq]).max() * 100), "sp%": float(np.median([t["sp"] for t in tr]) * 100),
            "stopped": float(np.mean([t["why"] == "stop" for t in tr])), "yr": {y: [round(float(np.mean([t["R"] for t in tr if t["date"][:4] == y])), 3), sum(t["date"][:4] == y for t in tr)] for y in yr}}


def main():
    d, rolls = load()
    A = {"_" + k: d[k].to_numpy() for k in ("o", "h", "l", "c", "hm", "ny")}
    S = sessions(d)
    sg = signals(A, S, rolls)
    rng = np.random.default_rng(2272)
    by = defaultdict(list)
    for (k, nm) in S:
        by[(k[:4], nm)].append(k)
    T, P = {}, {}
    for nm, xs in sg.items():
        ses = "night" if nm == "C" else "day"
        T[nm], P[nm] = [], []
        for (k, j, end, sd, st) in xs:
            t = trade(A, j, end, sd, 0.004, st)
            if not t:
                continue
            T[nm].append({"date": k, **t})
            pool = [q for q in by[(k[:4], ses)] if q != k and (ses == "night" or q not in rolls)]
            m = 0
            while m < 5:
                q = pool[int(rng.integers(len(pool)))]
                ix = S[(q, ses)]
                j2, e2 = at(ix, A["_hm"], A["_hm"][j]), at(ix, A["_hm"], A["_hm"][end])
                if j2 is None or e2 is None or j2 >= e2:
                    continue
                P[nm].append({"date": q, **trade(A, j2, e2, sd, t["sp"])})
                m += 1
    bt = lambda tr, pl: X.R.boot([t["R"] for t in tr], [p["R"] for p in pl], np.array([t["date"][:7] for t in tr]), np.array([p["date"][:7] for p in pl]))   # noqa: E731
    fr, bk = (lambda t: t["date"] < "2025"), (lambda t: t["date"] >= "2025")
    out = {}
    for nm in T:
        f = lambda g, q: [x for x in g[nm] if q(x)]   # noqa: E731
        al = lambda x: True   # noqa: E731
        out[nm] = {a: {**summ(f(T, q)), "plac": summ(f(P, q))} for a, q in (("全部", al), ("前段", fr), ("後段", bk), ("做多", lambda x: x["side"] > 0), ("做空", lambda x: x["side"] < 0))}
        out[nm]["全部"]["test"] = bt(T[nm], P[nm])
    best = max(out, key=lambda k: out[k]["前段"]["R"])
    out[best]["後段"]["test"] = bt([t for t in T[best] if bk(t)], [t for t in P[best] if bk(t)])
    q = X.R.bh({**{k: out[k]["全部"]["test"]["p"] for k in T}, "後段": out[best]["後段"]["test"]["p"]})
    for k in T:
        out[k]["全部"]["test"]["q"] = q[k]
    out[best]["後段"]["test"]["q"] = q["後段"]
    json.dump({"best": best, "res": out, "trades": T}, open(os.path.join(HERE, "results", "b227_2.json"), "w"), ensure_ascii=False, indent=1, default=float)
    print("前段選出", best)
    for nm, v in out.items():
        for a, x in v.items():
            print(nm, a, {k: (round(y, 3) if isinstance(y, float) else y) for k, y in x.items() if k not in ("plac",)}, "隨便", {k: round(x["plac"][k], 3) for k in ("win", "R", "ret%")})


if __name__ == "__main__":
    main()
