"""補充（看完考試後才加，只能當參考，不算通過）：python research/b228/extra.py → results/extra.json
1. 美股開盤突破（B227 的 C）把停利拉近，勝率和平均怎麼變
2. 拉回接、突破追、轉折確認追，跟「同時刻別天」比（2021-07～2026-12 全部、固定幾組出場的平均）"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib as L  # noqa: E402
import search as S  # noqa: E402
import exam as X  # noqa: E402

b = L.load()
cx = S.ctx(b)
out = {}
# 1 美股開盤突破
g = b.td * 2 + b.sess
st = np.where(np.r_[True, g[1:] != g[:-1]])[0]
en = np.r_[st[1:] - 1, len(b.c) - 1]
E = []
for a, z in zip(st, en):
    if b.sess[a] == 1 or b.date[a] < "2021-07-01":
        continue
    ix = np.arange(a, z + 1)
    pre = ix[(b.ny[ix] < 570) & (b.hm[ix] >= 900)]
    post = ix[(b.ny[ix] >= 570) & (b.ny[ix] < 690)]
    if len(pre) < 50 or len(post) < 20 or z - post[0] < 60:
        continue
    hi, lo = b.h[pre].max(), b.l[pre].min()
    w = post[(b.c[post] > hi) | (b.c[post] < lo)]
    if len(w):
        s = 1 if b.c[w[0]] > hi else -1
        E.append((w[0], s, abs(b.o[w[0] + 1] / ((hi + lo) / 2) - 1)))
i, sd, u = np.array([e[0] for e in E]), np.array([e[1] for e in E]), np.array([e[2] for e in E])
yr = np.array([b.date[k][:4] for k in i]).astype(int)
rows = []
for tg in (.25, .5, .75, 1, 1.5, 2, 99):
    r, ex = S.sim(b.o, b.h, b.l, b.c, cx["send"], i.astype(np.int64), sd.astype(np.int64), u, u, float(tg), 1.0, -1, False)
    y = r - S.COST
    f = lambda m: [int(m.sum()), round(float((y[m] > 0).mean()), 3), round(float(y[m].mean() * L.P0), 1)]   # noqa: E731
    be = -y[y <= 0].mean() / (y[y > 0].mean() - y[y <= 0].mean())
    rows.append({"tg": tg, "pts": round(float(np.median(u) * tg * L.P0)), "stop": round(float(np.median(u) * L.P0)), "all": f(yr > 0), "be": round(float(be), 3), "2021-2024": f(yr <= 2024), "2025-2026": f(yr >= 2025),
                 "yr": {int(k): f(yr == k) for k in np.unique(yr)}})
    print("美股突破 目標", tg, "倍停損距離", rows[-1])
out["us"] = rows
# 2 三種進場方式
sg = S.signals(cx)
res = []
for fam, names in (("拉回接", ["拉回0.382接", "拉回0.5接", "拉回0.618接"]), ("突破前高追", ["站上前高"]), ("轉折確認追", ["確認順向"]), ("走太遠順著追", ["走2.0倍順向"]), ("走太遠反向接", ["走2.0倍反向"])):
    for tf in (15, 30, 60):
        for n0 in names:
            D, P, M = [], [], []
            for tg, stp, tm in ((.5, 1, 96), (1, 1, 96), (2, 1, 228), (1, 2, 228)):
                v = S.score(b, cx, sg, {"sig": f"{n0}{tf}", "filt": "不篩", "tg": float(tg), "st": float(stp), "tm": tm}, "2021-07-01", "2027", 5, 3, full=True)
                D.append(v["x"]); P.append(v["p"]); M.append(np.array([q[:7] for q in b.date[v["i"]]]))
            x, p, m = np.concatenate(D), np.concatenate(P), np.concatenate(M)
            d, ci, pv = X.boot(x, p, m)
            res.append({"fam": fam, "sig": f"{n0}{tf}", "n": len(D[1]), "pts": x.mean() * L.P0, "rand": np.nanmean(p) * L.P0, "diff": d * L.P0, "ci": [float(z * L.P0) for z in ci], "p": float(pv)})
for r, q in zip(res, X.bh([r["p"] for r in res])):
    r["q"] = float(q)
    print(r["fam"], r["sig"], "約", r["n"], "筆 平均", round(r["pts"], 1), "點 對照", round(r["rand"], 1), "差", round(r["diff"], 1), [round(z, 1) for z in r["ci"]], "q", round(q, 3))
out["fam"] = res
json.dump(out, open(os.path.join(HERE, "results", "extra.json"), "w"), ensure_ascii=False, indent=1, default=float)
