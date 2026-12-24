"""B231 看大做小（PLAN.md）。python research/b231/run.py → results/res.json；python research/b231/run.py fake a b → 假行情"""
import json
import os
import sys

import numpy as np
from numba import njit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "b229"))
import exam as X  # noqa: E402
import turn as T  # noqa: E402

P0, K, C = T.L.P0, 20, T.COST
BIG, SML, OUT, SES = ("60分", "日線", "60分＋日線"), (30, 15, 5), ("抱1小時", "小的反轉就出", "抱到60分反轉"), ("日盤", "全部")


@njit(cache=True)
def simx(o, h, l, c, i, sd, u, end, tr, one):
    x, ex, busy = np.full(len(i), np.nan), np.full(len(i), -1), -1
    for k in range(len(i)):
        j = i[k] + 1
        if j >= len(c) - 1 or end[k] < j or (one and i[k] < busy):
            continue
        x[k], ex[k] = T_walk(o, h, l, c, end[k], j, sd[k], u[k], 99., 0., u[k] if tr else 0.)
        busy = ex[k]
    return x, ex


T_walk = T.walk


def prep(b):
    cx = T.ctx(b)
    x = T.L.agg(b, 60)
    i, p, t, ci = T.L.zz(x.h, x.l, T.L.theta(x, "intra"))
    at, n, al = x.end[ci], len(b.c), np.arange(len(b.c))
    nx = {}                                                            # 之後第一次「60 分反向轉折確認」在第幾根：做多看高點確認、做空看低點確認
    for s in (1, -1):
        a = at[t == s]                                                 # t=1 高點 → 對做多不利
        z = np.searchsorted(a, al, side="right")
        nx[s] = np.where(z < len(a), a[np.minimum(z, len(a) - 1)], n - 1)
    cx["nx"] = nx
    d60, dd = cx["leg60"], cx["dt"]
    cx["big"] = {"60分": d60, "日線": dd, "60分＋日線": np.where(d60 == dd, d60, 0)}
    cx["sg"] = {}
    for tf in SML:
        A, P = T.scan(b.h, b.l, b.c, *(cx["P"][tf][k] for k in ("at", "st", "en", "p", "t", "U")))
        m = A[:, 0] == 2
        o = np.argsort(A[m, 1], kind="stable")
        cx["sg"][tf] = tuple(v[o] for v in (A[m, 1], A[m, 2], P[m]))
    cx["yr"] = np.array([z[:4] for z in b.date]).astype(int)
    cx["key"] = b.slot * 2 + b.sess
    return cx


def ends(cx, i, s, out):
    if out == 0:
        return np.minimum(i + 12, len(cx["b"].c) - 1)
    if out == 1:
        return cx["send"][np.minimum(i + 1, len(cx["b"].c) - 1)]
    return np.where(s > 0, cx["nx"][1][i], cx["nx"][-1][i])


def trades(cx, r, d0, d1):
    b, (big, tf, out, ses, rel) = cx["b"], r
    i, s, _ = cx["sg"][tf]
    m = (cx["big"][big][i] * s * rel > 0) & (b.date[i] >= d0) & (b.date[i] < d1)
    if ses == "日盤":
        m &= b.sess[i] == 1
    i, s = i[m], s[m]
    u = cx["P"][tf]["U"][i]
    x, ex = simx(b.o, b.h, b.l, b.c, i, s, u, ends(cx, i, s, OUT.index(out)), out == OUT[1], True)
    k = ~np.isnan(x)
    return dict(x=x[k] - C, i=i[k], sd=s[k], ex=ex[k], u=u[k])


def placebo(cx, r, v, seed=3):
    b, (big, tf, out, ses, rel) = cx["b"], r
    rng, pool, J = np.random.default_rng(seed), {}, np.empty((len(v["i"]), K), np.int64)
    g = cx["big"][big]
    for a, (i, s) in enumerate(zip(v["i"], v["sd"])):
        kk = (cx["yr"][i], cx["key"][i], s)
        if kk not in pool:
            pool[kk] = np.where((cx["yr"] == kk[0]) & (cx["key"] == kk[1]) & (g * s * rel > 0))[0]
        J[a] = rng.choice(pool[kk], K)
    j, s, u = J.ravel(), np.repeat(v["sd"], K), np.repeat(v["u"], K)
    x, _ = simx(b.o, b.h, b.l, b.c, j, s, u, ends(cx, j, s, OUT.index(out)), out == OUT[1], False)
    return x.reshape(-1, K) - C


def stat(cx, r, d0, d1):
    v = trades(cx, r, d0, d1)
    x = v["x"]
    if len(x) < 15:
        return {"n": len(x)}
    p = placebo(cx, r, v)
    y = cx["yr"][v["i"]]
    d, ci, pv = X.boot(x, p, np.array([z[:7] for z in cx["b"].date[v["i"]]]))
    w, q, eq = x[x > 0], x[x <= 0], np.r_[0, np.cumsum(x)]
    f = lambda m: [int(m.sum()), round(float((x[m] > 0).mean()), 3), round(float(x[m].mean() * P0), 1)] if m.any() else [0, 0, 0]   # noqa: E731
    return dict(n=len(x), win=float((x > 0).mean()), be=float(-q.mean() / (w.mean() - q.mean())), pts=float(x.mean() * P0), rand=float(np.nanmean(p) * P0), rwin=float(np.nanmean(p > 0)), diff=float(d * P0), ci=[float(z * P0) for z in ci], p=float(pv),
                w=float(w.mean() * P0), l=float(q.mean() * P0), dd=float((np.maximum.accumulate(eq) - eq).max() * P0), hold=float(np.median(v["ex"] - v["i"]) / 12), stop=float(np.median(v["u"]) * P0), long=f(v["sd"] > 0), short=f(v["sd"] < 0),
                yr={int(k): f(y == k) for k in np.unique(y)})


def practice(cx, d0="2021-07-01", d1="2025-01-01"):
    out = []
    for rel in (1, -1):
        for big in BIG:
            for tf in SML:
                for o in OUT:
                    for ses in SES:
                        r = (big, tf, o, ses, rel)
                        v = trades(cx, r, d0, d1)
                        x, y = v["x"], cx["yr"][v["i"]]
                        out.append({"r": r, "n": len(x), "pts": float(x.mean() * P0), "win": float((x > 0).mean()), "t": float(x.mean() / x.std() * np.sqrt(len(x))), "up": int(sum(x[y == k].mean() > 0 for k in np.unique(y))),
                                    "long": float(x[v["sd"] > 0].mean() * P0), "short": float(x[v["sd"] < 0].mean() * P0)})
    return out


def choose(pr):
    got = []
    for rel, mx in ((1, 3), (-1, 2)):
        seen, n = set(), 0
        for z in sorted((z for z in pr if z["r"][4] == rel and z["n"] >= 150 and z["pts"] > 0 and z["up"] >= 3), key=lambda z: -z["t"]):
            k = (z["r"][1], z["r"][2])
            if k in seen or n >= mx:
                continue
            seen.add(k)
            n += 1
            got.append(z)
    return got


def name(r):
    return f"{'順' if r[4] > 0 else '逆'}{r[0]}、{r[1]}分轉折、{r[3]}、{r[2]}"


def grow(cx, tf, rel):
    """小的轉折出現後：先從極值走滿 60 分的門檻（大的也轉了），還是先破掉極值？回 (次數, 成真比例, 純隨機該有的比例)"""
    b = cx["b"]
    i, s, ext = cx["sg"][tf]
    m = (cx["leg60"][i] * s * rel > 0) & (b.date[i] >= "2021-07-01")
    won, base = [], []
    for q, d, e, ub in zip(i[m], s[m], ext[m], cx["u60"][i[m]]):
        c0, tgt = b.c[q], e * (1 + d * ub)
        if d * (tgt - c0) <= 0:
            continue
        r = np.nan
        for z in range(q + 1, min(q + 3000, len(b.c))):
            if (d * (b.l[z] - e) < 0) if d > 0 else (b.h[z] > e):
                r = 0
                break
            if (b.h[z] >= tgt) if d > 0 else (b.l[z] <= tgt):
                r = 1
                break
        if r == r:
            won.append(r)
            base.append(abs(c0 - e) / abs(tgt - e))
    return len(won), float(np.mean(won)), float(np.mean(base))


def line(k, v):
    return f"{k}：" + (f"{v['n']} 筆 勝{v['win']:.0%}（打平{v['be']:.0%} 隨便{v['rwin']:.0%}） 每筆{v['pts']:+.0f}（隨便{v['rand']:+.0f}） 差[{v['ci'][0]:+.0f},{v['ci'][1]:+.0f}] p{v['p']:.3f} q{v.get('q', 9):.2f} 賺{v['w']:.0f}賠{v['l']:.0f} 回落{v['dd']:.0f} 抱{v['hold']:.1f}h 多{v['long']} 空{v['short']} {({a: c[2] for a, c in v['yr'].items()})}" if "pts" in v else str(v))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        for sd in range(int(sys.argv[2]), int(sys.argv[3])):
            pr = practice(prep(T.L.fake(T.L.load(), sd)))
            g = choose(pr)
            json.dump({str(s): [max((z["t"] for z in pr if z["r"][4] == s and z["n"] >= 150), default=0), sum(1 for z in g if z["r"][4] == s)] for s in (1, -1)}, open(os.path.join(HERE, "results", f"fake_{sd}.json"), "w"))
        sys.exit()
    cx, c2 = prep(T.L.load()), prep(X.load20())
    res = {"grow": {f"{tf}分{'順' if rel > 0 else '逆'}": grow(cx, tf, rel) for tf in (30, 15) for rel in (-1, 1)}}
    print(res["grow"])
    pr = practice(cx)
    pick = choose(pr)
    fix = [("60分", 30, "抱1小時", "日盤", 1), ("60分", 30, "抱1小時", "日盤", -1)]
    rs = fix + [z["r"] for z in pick if z["r"] not in fix]
    for z in sorted(pr, key=lambda z: -z["t"])[:8]:
        print("練習", name(z["r"]), z["n"], round(z["pts"], 1), round(z["win"], 2), "t", round(z["t"], 2), z["up"], round(z["long"]), round(z["short"]))
    print("逆最好", [(name(z["r"]), z["n"], round(z["pts"], 1), round(z["t"], 2), z["up"]) for z in sorted((z for z in pr if z["r"][4] < 0), key=lambda z: -z["t"])[:3]])
    res["practice"] = pr
    res["rules"] = [name(r) for r in rs]
    json.dump([list(r) for r in rs], open(os.path.join(HERE, "results", "final.json"), "w"), ensure_ascii=False)
    for nm, c, d0, d1 in (("2021-07～2024", cx, "2021-07-01", "2025-01-01"), ("2025～2026", cx, "2025-01-01", "2027"), ("2020", c2, "2020-05-20", "2021-01-01")):
        o = {name(r): stat(c, r, d0, d1) for r in rs}
        for v, q in zip(o.values(), X.bh([v.get("p", 1.) for v in o.values()])):
            v["q"] = float(q)
        res[nm] = o
        print("==", nm)
        for k, v in o.items():
            print(line(k, v))
    json.dump(res, open(os.path.join(HERE, "results", "res.json"), "w"), ensure_ascii=False, indent=1, default=float)
