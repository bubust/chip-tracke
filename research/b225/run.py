"""B225 目標只抓 300 點——規則見 PLAN.md。python research/b225/run.py → results/b225.json（要先有 research/b199/data/twii_15m.csv、research/force/data/twii_d.csv）"""
import importlib.util
import json
import os
import sys
from collections import Counter
from multiprocessing import Pool

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sp = importlib.util.spec_from_file_location("b223r2", os.path.join(ROOT, "research", "b223", "run2.py"))
Q = importlib.util.module_from_spec(sp)
sys.modules["b223r2"] = Q
sp.loader.exec_module(Q)
R = Q.R
from wave import brief as BR, engine as E, intraday as I  # noqa: E402

R.MAX_DAYS = 5
CUT = "2025-07-01"
TP, S1, S2 = 0.008, 0.004, 0.008


def orders_b(m15):
    """第 i 根收盤後掛的單：{side: (進場, 前低/前高)}；還沒突破才有"""
    h, l, c = (m15[k].values.astype(float) for k in "hlc")
    piv = E.zigzag(h, l, I.theta(h, l, c, E.deg_cfg("intra15")))
    out = []
    for i in range(len(c)):
        cf, tn = E.state_at(piv, h, l, i)
        ps = cf[-20:] + ([tn] if tn else [])
        o = {}
        for s in (1, -1):
            q = ps if s > 0 else [{"p": -x["p"], "t": "L" if x["t"] == "H" else "H"} for x in ps]
            cd = BR.swing_entry(q, -1e18, s * c[i], BR.MIN_RISK * c[i])
            if cd and cd[0] > s * c[i]:
                o[s] = (s * cd[0], s * cd[1])
        out.append(o)
    return out


def book(kind, stop, fixed, src, m15, day_of, start, ma5):
    """src：A＝[(s 單, o 單)]、B／C＝orders_b"""
    O, H, L = m15.o.values, m15.h.values, m15.l.values
    out, i, n, done = [], start, len(m15), set()
    while i < n - 1:
        j, c = i + 1, []
        if kind == "A":
            for od in src[i]:
                f = Q.fill_of(od, O[j], H[j], L[j]) if od and od["how"] in ("stop", "limit") else None
                if f is not None:
                    c.append((abs(f - O[j]), f, od["side"], od["stop"], None))
        else:
            px = m15.c.values[i]
            for s, (e, st) in src[i].items():
                key = (s, round(e, 2), round(st, 2))
                if key in done or (kind == "C" and s * (px - ma5[i]) <= 0):
                    continue
                if (H[j] >= e) if s > 0 else (L[j] <= e):
                    f = max(O[j], e) if s > 0 else min(O[j], e)
                    c.append((abs(f - O[j]), f, s, st, key))
        if c:
            _, f, s, st, key = min(c, key=lambda t: t[0])
            if key:
                done.add(key)
            tp = 300 / f if fixed else TP
            d = {"150": 150 / f if fixed else S1, "300": 300 / f if fixed else S2}.get(stop)
            S = f * (1 - s * d) if d else st
            T = f * (1 + s * tp)
            if s * (f - S) > 0:
                ex, why, jx, both = R.simulate(m15, j, s, f, S, T, True, day_of)
                rr, pts = R.r_of(s, f, S, ex)
                out.append({"date": m15.date[j], "side": s, "entry": f, "stop": S, "target": T, "exit": ex, "why": why, "both": both, "R": rr, "pts": pts,
                            "be": abs(f - S) / abs(T - S), "bars": jx - j + 1})
                i = jx + 1
                continue
        i += 1
    return out


def pk(tr, pl=None):
    if not tr:
        return {"n": 0}
    s = R.summ(tr)
    P = np.array([t["pts"] for t in tr])
    s = {"n": s["n"], "win": s["pos"], "be": round(float(np.mean([t["be"] for t in tr])), 4), "R": s["R_mean"], "pct": round(float(np.mean([t["pts"] / t["entry"] for t in tr])) * 100, 3),
         "pts": round(float(P.mean()), 1), "sum": s["pts_sum"], "mdd": s["mdd"], "streak": s["max_lose_streak"], "why": dict(Counter(t["why"] for t in tr)),
         "hours": round(float(np.median([t.get("bars", 0) for t in tr])) / 4, 1),
         "yr": {y: [round(float(np.mean([t["R"] for t in tr if t["date"][:4] == y])), 3), sum(t["date"][:4] == y for t in tr)] for y in sorted({t["date"][:4] for t in tr})}}
    if pl:
        s["rand"], s["rand_R"] = R.summ(pl)["pos"], R.summ(pl)["R_mean"]
        s["test"] = R.boot([t["R"] for t in tr], [p["R"] for p in pl], np.array([t["date"][:7] for t in tr]), np.array([p["date"][:7] for p in pl]))
    return s


def main():
    Q.init()
    m15 = Q.G["m15"]
    days = list(dict.fromkeys(m15.day))
    start = Q.G["fk"][days[60]]
    day_of = pd.Series(m15.day).map({d: n for n, d in enumerate(days)}).values
    d = Q.G["daily"]
    m5 = dict(zip(d.date, d.c.rolling(5).mean().shift(1)))                 # 昨天為止的 5 日均價
    ma5 = m15.day.map(m5).values
    with Pool(4, initializer=Q.init) as p:
        A = [(None, None)] * start + p.map(Q.one, range(start, len(m15)), chunksize=200)
    B = orders_b(m15)
    rng = np.random.default_rng(225)
    T, res = {}, {}
    for fixed in (False, True):
        for k in "ABC":
            for st in ("150", "300", "結構"):
                nm = f"{k}｜停損{st}" + ("｜固定點數" if fixed else "")
                tr = book(k, st, fixed, A if k == "A" else B, m15, day_of, start, ma5)
                T[nm] = tr
                res[nm] = {"all": pk(tr, Q.placebo(tr, m15, day_of, start, rng) if not fixed else None),
                           "long": pk([t for t in tr if t["side"] > 0]), "short": pk([t for t in tr if t["side"] < 0]),
                           "front": pk([t for t in tr if t["date"] < CUT]), "back": pk([t for t in tr if t["date"] >= CUT])}
    ok = {k: v["front"]["R"] for k, v in res.items() if "固定" not in k and v["front"]["n"] >= 20}
    best = max(ok, key=ok.get)
    bk = [t for t in T[best] if t["date"] >= CUT]
    back = pk(bk, Q.placebo(bk, m15, day_of, start, rng))
    pv = {"後段：" + best: back["test"]["p"], **{k: v["all"]["test"]["p"] for k, v in res.items() if "固定" not in k}}
    q = R.bh(pv)
    back["test"]["q"] = q["後段：" + best]
    for k, v in res.items():
        if k in q:
            v["all"]["test"]["q"] = q[k]
    out = {"best": best, "back": back, "res": res}
    json.dump({"out": out, "trades": {k: v for k, v in T.items() if "固定" not in k}}, open(os.path.join(HERE, "results", "b225.json"), "w"), ensure_ascii=False, default=float)
    return out


if __name__ == "__main__":
    o = main()
    for k, v in o["res"].items():
        a = v["all"]
        print(k, {x: a.get(x) for x in ("n", "win", "be", "rand", "R", "rand_R", "pts", "sum", "mdd", "streak", "hours", "yr")}, a.get("test"),
              "| 多", [v["long"].get(x) for x in ("n", "win", "R")], "空", [v["short"].get(x) for x in ("n", "win", "R")], "| 前", [v["front"].get(x) for x in ("n", "win", "R")], "後", [v["back"].get(x) for x in ("n", "win", "R")])
    print("選", o["best"], o["back"])
