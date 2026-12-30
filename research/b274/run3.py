"""B274 第三部分：規則見 PLAN3.md。python research/b274/run3.py → results/b274_3.json"""
import json, os
import numpy as np, pandas as pd
import run2 as R2
from run2 import ROOT, COST, HOLD, boot, is_settle, signals
RNG = np.random.default_rng(2743)
d = pd.read_csv(os.path.join(ROOT, "research", "b227", "data", "tx5.csv.gz")).reset_index(drop=True)
dt = pd.to_datetime(d.ts + 28800, unit="s"); dy, hm = dt.dt.strftime("%Y-%m-%d").values, dt.dt.strftime("%H:%M").values
ds = sorted({a for a, b in zip(dy, hm) if b == "09:00"}); st = {a for i, a in enumerate(ds) if is_settle(a, ds[max(0, i - 25):i])}
f = np.ones(len(d)); O0, C0 = d.o.values, d.c.values
for i in [i for i in range(1, len(d)) if hm[i] == "13:30" and dy[i] in st]: f[:i] *= O0[i] / C0[i - 1]
o, h, l, c = (d[k].values.astype(float) * f for k in "ohlc")
MO, YR, TM = dt.dt.strftime("%Y-%m").values, dt.dt.year.values, (dt.dt.hour * 60 + dt.dt.minute).values
W = (pd.Series(h).rolling(48).max() - pd.Series(l).rolling(48).min()).shift(1).values / c


def hold(s, i, stop):
    e = o[i]; z = e * (1 - s * stop) if stop else None
    for j in range(i, i + HOLD):
        if stop and s * (o[j] - z) <= 0 and j > i: return s * (o[j] / e - 1) - COST
        if stop and s * ((l[j] if s > 0 else h[j]) - z) <= 0: return s * (z / e - 1) - COST
    return s * (c[i + HOLD - 1] / e - 1) - COST


def go(sig, s, stop, y0, y1):
    x, y, m, my, yr = [], [], [], [], []
    for q in sig:
        i = q[0] + 1
        if i >= len(o) - HOLD or not y0 <= YR[i] <= y1: continue
        w = (MO == MO[i]) & (np.minimum(abs(TM - TM[i]), 1440 - abs(TM - TM[i])) <= 60) & (np.abs(np.arange(len(o)) - i) > 12); w[-HOLD - 1:] = False
        k = np.flatnonzero(w & (W > .7 * W[i]) & (W < 1.4 * W[i])); k = k if len(k) >= 5 else np.flatnonzero(w)
        x.append(hold(s, i, stop) * 100); m.append(MO[i]); yr.append(YR[i])
        for j in RNG.choice(k, 5): y.append(hold(s, int(j), stop) * 100); my.append(MO[j])
    x, y, yr = map(np.array, (x, y, yr))
    return {"n": len(x), "win": round((x > 0).mean(), 3), "pct": round(x.mean(), 3), "rand_win": round((y > 0).mean(), 3), "rand": round(y.mean(), 3), "yr": {int(k): [int((yr == k).sum()), round(x[yr == k].mean(), 3)] for k in sorted(set(yr))}, "test": boot(x, y, np.array(m), np.array(my))}


up = signals(h, l, c, o)[0]; dn = signals(-l, -h, -c, -o)[0]; R = {}
for nm, sig, s in (("跌後急彈做多", dn, 1), ("漲後急殺做空", up, -1)):
    for sn, stop in (("停損1%", .01), ("不設停損", None)):
        for p, a, b in (("考卷2025起", 2025, 2026), ("前段2021-24", 2021, 2024)):
            R[f"{nm} {sn} {p}"] = r = go(sig, s, stop, a, b); print(f"{nm} {sn} {p}", json.dumps(r, ensure_ascii=False, default=float))
json.dump(R, open(os.path.join(R2.HERE, "results", "b274_3.json"), "w"), ensure_ascii=False, indent=1, default=float)
