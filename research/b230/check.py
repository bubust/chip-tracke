"""另外寫一遍核對：①突破單的賺賠用最直白的迴圈重算 ②把後面的資料切掉，前面的訊號不能變 ③三段合計。python research/b230/check.py"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run as R  # noqa: E402

T, X = R.T, R.X
b = T.L.load()
cx = T.ctx(b)
br = R.breakout(cx)
br = R.sub(br, br["ok"])
v = R.run1(cx, br, "2021-07-01", "2027")
U = dict(zip(br["i"].tolist(), br["u"].tolist()))
bad = 0
for x, i, s in zip(v["x"], v["i"], v["sd"]):
    e = b.o[i + 1]
    sp, out = e * (1 - s * U[int(i)]), None
    for q in range(i + 1, min(i + 13, len(b.c))):
        if q > i + 1 and s * (b.o[q] - sp) <= 0:
            out = b.o[q]
            break
        if (b.l[q] <= sp if s > 0 else b.h[q] >= sp):
            out = sp
            break
    out = b.c[min(i + 12, len(b.c) - 1)] if out is None else out
    bad += abs(s * (out / e - 1) - T.COST - x) > 1e-9
print("重算", len(v["x"]), "筆，不一樣", bad)

n0, diff, tot = len(b.c), 0, 0
for cut in np.linspace(n0 * .3, n0 * .95, 6).astype(int):
    c = type(b)(**{k: (z[:cut] if isinstance(z, np.ndarray) and len(z) == n0 else z) for k, z in vars(b).items()})
    y = R.breakout(T.ctx(c))
    y = R.sub(y, y["ok"])
    a = br["i"][br["i"] < cut - 1]
    w = y["i"][y["i"] < cut - 1]
    tot, diff = tot + len(a), diff + len(set(a.tolist()) ^ set(w.tolist()))
print("切掉後面：比對", tot, "個訊號，不一樣", diff)

r = json.load(open(os.path.join(R.HERE, "results", "res.json")))
S = {}
for k in r["2020"]["main"]:
    g = [r[p]["main"][k] for p in r]
    n = sum(z["n"] for z in g)
    S[k] = {"n": n, "sum": round(sum(z["n"] * z["pts"] for z in g)), "pts": round(sum(z["n"] * z["pts"] for z in g) / n, 1), "win": round(sum(z["n"] * z["win"] for z in g) / n, 3)}
    print(k, S[k])
json.dump(S, open(os.path.join(R.HERE, "results", "total.json"), "w"), ensure_ascii=False, indent=1)
