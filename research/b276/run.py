"""B276 跳空選股考卷：規則見 PLAN.md。python research/b276/run.py [前段] → results/b276.json"""
import json, os, sys
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [ROOT, os.path.join(ROOT, "research", "b94")]
from run60 import bh  # noqa: E402
import gap_scan as G  # noqa: E402
OLD = "前段" in sys.argv; A, Z = ("20160101", "20211231") if OLD else ("20220101", "20261228")
COST, NS = 0.785, (5, 10, 20)
d = pd.read_csv(os.path.join(HERE, "data", "rs_stocks.csv.gz"), dtype={"sid": str, "date": str})
cal = sorted(pd.read_csv(os.path.join(HERE, "data", "rs_twii.csv"), dtype={"date": str}).date); ci = {x: i for i, x in enumerate(cal)}
d = d[(d.v > 0) & d.date.isin(ci) & ~d.sid.str.startswith("00") & (d.date >= str(int(A[:4]) - 1) + "0101") & (d.date <= "20261231")]
d = d[~d.sid.isin(d[(d.c <= 0) | (d.l <= 0)].sid.unique())].sort_values(["sid", "date"]).reset_index(drop=True)
if OLD: d = d[d.date <= "20220215"].reset_index(drop=True)
d["h"], d["l"] = d[["o", "h", "l", "c"]].max(axis=1), d[["o", "h", "l", "c"]].min(axis=1); d["di"] = d.date.map(ci)
F = []
for sid, q in d.groupby("sid", sort=False):
    n = len(q)
    if n < 130: continue
    o, h, l, c, v, raw = (q[k].values for k in ("o", "h", "l", "c", "v", "craw")); r = np.r_[0, c[1:] / c[:-1] - 1]; S = pd.Series
    big = np.abs(r) > .105; pool = (raw >= 10) & (S(v).rolling(20).mean().values >= 500) & (np.arange(n) >= 119) & (S(big).rolling(60).sum().values == 0)
    f = {"sid": sid, "date": q.date.values, "di": q.di.values, "pool": pool, "vol": S(r).rolling(20).std().shift(1).values, "hi60": c > S(h).rolling(60).max().shift(1).values}
    no = np.r_[o[1:], np.nan]; cb = np.cumsum(big)
    for N in NS:
        e = np.r_[c[N:], np.full(N, np.nan)]; bad = np.r_[cb[N:], np.full(N, 0)] > cb; x = np.where(bad, np.nan, (e / no - 1) * 100)
        f[f"L{N}"] = np.where(no >= c * 1.095, np.nan, x); f[f"S{N}"] = np.where(no <= c * .905, np.nan, -x)
    for s, nm in ((1, "U"), (-1, "D")):
        k, seen = np.zeros(n, int), set()
        for t, z in enumerate(G.states(h, l, s)):
            if z and not (z["k"] == 9 and z["g"] in seen):
                k[t] = z["k"]; seen |= {z["g"]} if z["k"] == 9 else set()
        f[nm] = k
    F.append(pd.DataFrame(f))
d = pd.concat(F, ignore_index=True); d = d[d.pool & (d.vol > 0) & (d.date >= A) & (d.date <= Z)].reset_index(drop=True)
cols = [a + str(N) for a in "LS" for N in NS]; X = {k: np.full(len(d), np.nan) for k in cols}
for _, q in d.groupby("di"):
    q = q.sort_values("vol"); v = q.vol.values; a, b = np.searchsorted(v, v * .8, "left"), np.searchsorted(v, v * 1.2, "right")
    for k in cols:
        r = q[k].values; ok = np.isfinite(r); cs, cn = np.r_[0, np.cumsum(np.where(ok, r, 0))], np.r_[0, np.cumsum(ok)]
        m = cn[b] - cn[a] - ok; X[k][q.index.values] = np.where((m >= 5) & ok, r - (cs[b] - cs[a] - np.where(ok, r, 0)) / np.maximum(m, 1), np.nan)
ms = sorted(d.date.str[:6].unique()); mi = d.date.str[:6].map({x: i for i, x in enumerate(ms)}).values; K = len(ms); rng = np.random.default_rng(276); W = np.zeros((2000, K))
for i in range(2000): np.add.at(W[i], ((rng.integers(0, K, K // 3 + 1)[:, None] + np.arange(3)) % K).ravel()[:K], 1)
R, days = {}, d.di.nunique()
def add(key, col, mask, main=False):
    x = X[col]; k = mask & np.isfinite(x); x = x[k]; raw = d[col].values[k]; m = mi[k]; y = d.date.values[k].astype("U4")
    if len(x) < 30: return
    bs = (W @ np.bincount(m, x, K)) / np.maximum(W @ np.bincount(m, minlength=K), 1)
    R[key] = {"n": len(x), "day": round(mask.sum() / days, 1), "diff": round(x.mean(), 3), "lo": round(np.quantile(bs, .025), 3), "hi": round(np.quantile(bs, .975), 3), "p": max(2 * min((bs <= 0).mean(), (bs >= 0).mean()), 5e-4),
              "net": round(raw.mean() - COST, 3), "win": round((raw > COST).mean(), 3), "yr": {t: round(x[y == t].mean(), 2) for t in sorted(set(y))}, "main": main}
U, D = d.U.values, d.D.values
for N in NS:
    for nm, v, a, un in (("多", U, "L", "回檔沒補"), ("空", D, "S", "反彈沒補")):
        for k, t in ((1, "表態"), (2, "中繼"), (9, un), (3, "第3個以上")): add(f"{nm}方{t} 抱{N}天", f"{a}{N}", v == k, N == 10 and k != 3)
    add(f"多方表態＋破60日高 抱{N}天", f"L{N}", (U == 1) & d.hi60.values, N == 20)
q = bh({k: v["p"] for k, v in R.items() if v["main"]})
for k, v in R.items():
    if k in q:
        v["q"] = round(q[k], 4); pos = sum(x > 0 for x in v["yr"].values())
        v["v"] = "✅" if v["lo"] > 0 and v["q"] < .05 and v["net"] > 0 and pos >= 4 and v["n"] >= 300 else "✗" if v["hi"] < 0 else "△"
    print("★" if v["main"] else " ", k, json.dumps(v, ensure_ascii=False, default=float))
json.dump(R, open(os.path.join(HERE, "results", "b276_old.json" if OLD else "b276.json"), "w"), ensure_ascii=False, indent=1, default=float)
