"""B274：規則見 PLAN.md。python research/b274/run.py → results/b274.json（資料放 research/b227/data/）"""
import json, os, sys
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [ROOT, os.path.join(ROOT, "research", "b94")]
from wave import engine as E, intraday as I  # noqa: E402
from run60 import bh, boot  # noqa: E402
I.set_params(json.load(open(os.path.join(ROOT, "wave", "stats.json"), encoding="utf-8")))
D = os.path.join(ROOT, "research", "b227", "data"); COST, HOLD = 0.0002, 276
RNG = np.random.default_rng(274)
d = pd.read_csv(os.path.join(D, "tx5.csv.gz")).reset_index(drop=True)
dt = pd.to_datetime(d.ts + 28800, unit="s"); O, H, L, C = (d[k].values.astype(float) for k in "ohlc"); N = len(d)
MO, YR = dt.dt.strftime("%Y-%m").values, dt.dt.year.values
# 每個盤（日盤 08:45、夜盤 15:00 起算）切 15／30／60 分
m = dt.dt.hour * 60 + dt.dt.minute; off = np.where((m >= 525) & (m < 830), m - 525, (m - 900) % 1440); T0 = d.ts.values - off * 60
def tf(k):
    g = pd.DataFrame({"g": T0 * 1000 + off // k, "i": np.arange(N), "h": H, "l": L, "c": C}).groupby("g", sort=False)
    return g.h.max().values, g.l.min().values, g.c.last().values, g.i.last().values
h60, l60, c60, e60 = tf(60); h30, l30, c30, e30 = tf(30); h15, l15, c15, e15 = tf(15)
is15 = np.zeros(N, bool); is15[e15] = True; is30 = np.zeros(N, bool); is30[e30] = True
low15 = np.full(N, np.nan); low15[e15] = l15; hi15 = np.full(N, np.nan); hi15[e15] = h15
piv = E.zigzag(h60, l60, I.theta(h60, l60, c60, E.deg_cfg("intra")))
def walk(j, s, e, tgt, inner, outer, touch0):
    for i in range(j, min(N, j + HOLD)):
        lo, hi = (L[i], H[i]) if s > 0 else (-H[i], -L[i]); o = s * O[i]
        if i > j and o <= outer: return o, i
        if i > j and o >= tgt: return o, i
        if lo <= outer: return outer, i
        if hi >= tgt and not (i == j and touch0): return tgt, i
        if inner is not None and is15[i] and s * C[i] < inner: return s * C[i], i
    return s * C[min(N - 1, j + HOLD - 1)], min(N - 1, j + HOLD - 1)
def tr(j, s, e, T, two, touch0):                                     # e、T 是乘過方向的
    a = abs(T); x, i = walk(j, s, e, T + .01 * a, T - .005 * a if two else None, T - (.006 if two else .005) * a, touch0)
    return {"j": j, "s": s, "r": (x - e) / a - COST, "i": i}
def rand(ts, two):
    out = []
    for t in ts:
        ks = np.where(YR == YR[t["j"]])[0]
        for j in RNG.choice(ks[(ks > 500) & (ks < N - HOLD - 2)], 5): e = t["s"] * O[j]; out.append(tr(int(j), t["s"], e, e, two, False))
    return out
def pk(a, b, key="r"):
    x, y = np.array([t[key] for t in a]), np.array([t[key] for t in b])
    return {"n": len(a), "win": round(float((x > 0).mean()), 3), "pct": round(float(x.mean()) * 100, 3), "rand_win": round(float((y > 0).mean()), 3), "rand": round(float(y.mean()) * 100, 3),
            "yr": {int(k): round(float(x[[YR[t["j"]] == k for t in a]].mean()) * 100, 3) for k in sorted({YR[t["j"]] for t in a})},
            "test": boot(x * 100, y * 100, np.array([MO[t["j"]] for t in a]), np.array([MO[t["j"]] for t in b]))}
R = {}
# 1
ev = {"A": [], "B": [], "C": []}
by = sorted(piv, key=lambda q: q["ci"])
for n in range(3, len(by)):
    P = by[n - 3:n + 1]; a = e60[by[n]["ci"]] + 1; b = e60[by[n + 1]["ci"]] if n + 1 < len(by) else N - 1
    hi, lo = max(q["p"] for q in P if q["t"] == "H"), min(q["p"] for q in P if q["t"] == "L")
    if not .01 <= (hi - lo) / lo <= .06: continue
    for s, T in ((1, hi), (-1, -lo)):
        if ev.setdefault("seen" + str(s), None) == T or a >= N or s * C[a - 1] >= T: continue
        k = next((i for i in range(a, min(N - 2, a + 2000)) if (H[i] if s > 0 else -L[i]) >= T), None)
        if k is None or k > b + 300: continue
        ev["seen" + str(s)] = T; ev["A"].append((k, s, max(T, s * O[k]), T, s * O[k] < T))
        q = next((i for i in range(k, min(N - 2, k + 24)) if is30[i] and s * C[i] > T), None)
        if q is None: continue
        ev["B"].append((q + 1, s, s * O[q + 1], T, False))
        for i in range(q + 1, min(N - 2, q + 49)):
            if not is15[i]: continue
            c = s * C[i]
            if c < T - .005 * abs(T): break
            if (low15[i] if s > 0 else -hi15[i]) <= T and c >= T - .003 * abs(T): ev["C"].append((i + 1, s, s * O[i + 1], T, False)); break
for k in "ABC":
    for two in (0, 1):
        a = [tr(j, s, e, T, two, t0) for j, s, e, T, t0 in ev[k] if e > T - .005 * abs(T) and e < T + .01 * abs(T) and j < N - HOLD]
        R[f"1{k}{'雙層' if two else '單層'}"] = pk(a, rand(a, two)); R[f"1{k}{'雙層' if two else '單層'}"]["ls"] = [[sum(t["s"] == s for t in a), round(float(np.mean([t["r"] for t in a if t["s"] == s])) * 100, 3)] for s in (1, -1)]
# 2
a = []
for n in range(2, len(by)):
    x, y, z = by[n - 2:n + 1]; j = e60[z["ci"]] + 1
    if j >= N - HOLD: continue
    v1, v2 = abs(y["p"] - x["p"]) / max(1, y["i"] - x["i"]), abs(z["p"] - y["p"]) / max(1, z["i"] - y["i"])
    s = (1 if z["p"] > y["p"] else -1) * (1 if v2 > v1 else -1); a.append({"j": j, "s": s, "r": s * (C[j + HOLD - 1] / O[j] - 1) - COST})
b = [{"j": int(j), "r": t["s"] * (C[j + HOLD - 1] / O[j] - 1) - COST} for t in a for j in RNG.choice(np.where((YR == YR[t["j"]]) & (np.arange(N) < N - HOLD))[0], 5)]
R["2效率"] = pk(a, b)
# 3
w = pd.read_csv(os.path.join(D, "twii_15m.csv")); w["d"], w["t"] = w.date.str[:10], w.date.str[11:]
S = {k: g.set_index("t") for k, g in w.groupby("d")}; X = {}
for i, (dd, tt) in enumerate(zip(dt.dt.strftime("%Y-%m-%d"), dt.dt.strftime("%H:%M"))):
    if tt in ("09:00", "09:15", "13:25"): X.setdefault(dd, {})[tt] = i
g = {"真": [], "假": []}; ds = sorted(S); prev = None
for dd in ds:
    q, z = X.get(dd, {}), S[dd]
    if prev and len(q) == 3 and "09:00" in z.index and len(z) == 18:
        pf, ps = prev; f0, f1 = O[q["09:00"]], O[q["09:15"]]; gap = f0 / pf - 1; s = 1 if gap > 0 else -1
        if .003 <= abs(gap) < .04:
            db = s * ((f1 - z.c["09:00"]) - (pf - ps)); base = s * ((f0 - pf))        # 價差變化；09:00 時幾乎整個跳空都是價差
            shrink = db < base; t = {"j": q["09:15"], "s": s, "r": s * (C[q["13:25"]] / f1 - 1) - COST}
            if shrink: g["真" if s * (f1 - f0) >= 0 else "假"].append(t)
    prev = (C[q["13:25"]], z.c.iloc[-1]) if "13:25" in q else None
R["3真減假"] = pk(g["真"], g["假"])
q = bh({k: (v["test"] or {}).get("p") for k, v in R.items()})
for k in R: R[k]["q"] = round(q.get(k, 1), 4); print(k, R[k])
json.dump(R, open(os.path.join(HERE, "results", "b274.json"), "w"), ensure_ascii=False, indent=1, default=float)
