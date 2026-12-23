"""B228 考試：固定的 7 個方法在沒看過的時段考一次（PLAN.md）→ results/exam.json"""
import json
import os
import sys
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib as L  # noqa: E402
import search as S  # noqa: E402


def boot(x, p, mon, n=2000, seed=0):
    """每筆真−對照平均，按月整塊重抽"""
    d = x - np.nanmean(p, 1)
    u = np.unique(mon)
    s = np.array([d[mon == m].sum() for m in u])
    c = np.array([(mon == m).sum() for m in u])
    j = np.random.default_rng(seed).integers(0, len(u), (n, len(u)))
    b = s[j].sum(1) / c[j].sum(1)
    return d.mean(), np.percentile(b, [2.5, 97.5]), min(1.0, 2 * min((b <= 0).mean(), (b >= 0).mean()) + 1 / n)


def bh(p):
    p = np.asarray(p)
    o = np.argsort(p)
    q = np.empty(len(p))
    m = 1.0
    for k in range(len(p) - 1, -1, -1):
        m = min(m, p[o[k]] * len(p) / (k + 1))
        q[o[k]] = m
    return q


def main():
    fin = json.load(open(os.path.join(HERE, "results", "final.json")))
    b = L.load()
    cx = S.ctx(b)
    sg = S.signals(cx)
    with Pool(3) as P:
        cx["names"] = S.wave_names(cx, {r["sig"]: sg[r["sig"]] for r in fin["intraday"]}, P)
    out = []
    for r in fin["intraday"]:
        v = S.score(b, cx, sg, r, "2025-01-01", "2027", 20, 11, full=True)
        mon = np.array([z[:7] for z in b.date[v["i"]]])
        d, ci, p = boot(v["x"], v["p"], mon)
        yr = np.array([z[:4] for z in b.date[v["i"]]])
        o = {k: float(z) for k, z in v.items() if np.isscalar(z)}
        o.update(name=f"{r['sig']}〔{r['filt']}〕", rule=[r["tg"], r["st"], r["tm"]], diff=d * 100, ci=[float(z * 100) for z in ci], p=float(p),
                 yr={y: [int((yr == y).sum()), float(v["x"][yr == y].mean() * 100), float((v["x"][yr == y] > 0).mean())] for y in np.unique(yr)}, ret04=float((v["x"].mean() - .0002) * 100),
                 long=[int((v["sd"] > 0).sum()), float(v["x"][v["sd"] > 0].mean() * 100)], short=[int((v["sd"] < 0).sum()), float(v["x"][v["sd"] < 0].mean() * 100) if (v["sd"] < 0).any() else None])
        out.append(o)
    import daily as D
    import daily_pick as DP
    for r in fin["daily"]:
        s = DP.score(r["sig"], r["mode"], r["hold"], r["stop"], 2020, 2026)
        idx, sd = DP.SG[r["sig"]]
        z = D.run(DP.x, idx[DP.yr[idx] >= 2020], sd, r["hold"], r["mode"], r["stop"])
        ii = z[:, 0].astype(int)
        rng = np.random.default_rng(1)
        al = np.where((DP.yr >= 2020) & (np.arange(len(DP.c)) < len(DP.c) - 1))[0]
        pl = np.array([[D.run(DP.x, np.array([j]), sd, r["hold"], r["mode"], r["stop"])[0, 1] for j in rng.choice(al[DP.side200[al] == DP.side200[i]], 20)] for i in ii])
        d, ci, p = boot(z[:, 1], pl, np.array([DP.x.index[i][:7] for i in ii]))
        y = DP.yr[ii]
        out.append({**{k: float(v) for k, v in s.items()}, "name": r["sig"], "rule": [r["mode"], r["hold"], r["stop"]], "diff": d * 100, "ci": [float(v * 100) for v in ci], "p": float(p), "ret04": s["ret"] - .02,
                    "pts": s["ret"] / 100 * L.P0, "yr": {str(k): [int((y == k).sum()), float(z[y == k, 1].mean() * 100), float((z[y == k, 1] > 0).mean())] for k in np.unique(y)}})
    for o, q in zip(out, bh([o["p"] for o in out])):
        o["q"] = float(q)
        ypos = all(v[1] > 0 for v in o["yr"].values())
        o["verdict"] = "✅" if o["ret"] > 0 and o["ci"][0] > 0 and q < .05 and ypos and o["ret04"] > 0 else "✗" if o["ci"][1] < 0 else "△"
        print(o["verdict"], o["name"], o["rule"], f"n{o['n']:.0f} 平均{o['ret']:.3f}%（{o['pts']:.0f} 點） 勝率{o['win']:.0%}(打平{o['be']:.0%}) 對照{o['pret']:.3f}% {o['pwin']:.0%} 差{o['diff']:.3f} [{o['ci'][0]:.3f},{o['ci'][1]:.3f}] p{o['p']:.3f} q{q:.2f} 成本加倍{o['ret04']:.3f}",
              {k: [v[0], round(v[1], 3), round(v[2], 2)] for k, v in o["yr"].items()}, o.get("long"), o.get("short"))
    json.dump(out, open(os.path.join(HERE, "results", "exam.json"), "w"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()
