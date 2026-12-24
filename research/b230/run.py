"""B230 轉折單＋突破單都做（PLAN.md）。python research/b230/run.py → results/res.json"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "b229"))
import exam as X  # noqa: E402
import turn as T  # noqa: E402

P0, K = T.L.P0, 20
R1 = {"tg": 99., "st": 1, "tm": 12, "md": 0}


def breakout(cx, tf=30):
    """每一段裡 5 分 K 收盤第一次越過前一個同類轉折（b229/chase.py 同一個算法）；ext＝這一段的起點"""
    b, p = cx["b"], cx["P"][tf]
    k = np.searchsorted(p["at"], np.arange(len(b.c)), side="right") - 1
    kk = np.maximum(k, 1)
    d = -p["t"][kk]
    m = np.where((k >= 8) & (d * (b.c - p["p"][kk - 1]) > 0))[0]
    _, f = np.unique(k[m], return_index=True)
    q = np.sort(m[f])
    return pack(cx, q, d[q], p["U"][q], p["p"][k[q]])


def pack(cx, i, sd, u, ext):
    i, sd = np.asarray(i, np.int64), np.asarray(sd, np.int64)
    return dict(i=i, sd=sd, u=np.asarray(u, float), ext=np.asarray(ext, float), ok=(cx["leg60"][i] * sd > 0) & (cx["b"].sess[i] == 1), F={})


def sub(s, m):
    return {k: (v[m] if k != "F" else {}) for k, v in s.items()}


def merge(cx, a, z):
    o = np.argsort(np.r_[a["i"], z["i"]], kind="stable")
    return pack(cx, *(np.r_[a[k], z[k]][o] for k in ("i", "sd", "u", "ext")))


def run1(cx, s, d0, d1, r=R1, seed=11):
    """一次一筆 → dict(x, p, i, ex, sd)（x 已扣成本）"""
    v = T.score(cx, s, r, d0, d1, K=K, seed=seed, full=True, mask=np.ones(len(s["i"]), bool))
    return {k: v[k] for k in ("x", "p", "i", "sd", "ex")} if "x" in v else None


def cat(*vs):
    vs = [v for v in vs if v is not None]
    o = np.argsort(np.concatenate([v["ex"] for v in vs]), kind="stable")
    return {k: np.concatenate([v[k] for v in vs])[o] for k in vs[0]}


def extend(cx, t, a, br):
    """G：手上的轉折單碰到突破 → 從突破那根的下一根起再抱 12 根；停損不動。對照：別天同時刻、抱一樣久"""
    b, x, ex, tm = cx["b"], [], [], []
    U = {int(i): float(u) for i, u in zip(t["i"], t["u"])}
    busy, keep = -1, []
    for n, (i, s) in enumerate(zip(a["i"], a["sd"])):
        if i < busy:
            continue
        w = br["i"][(br["i"] > i) & (br["i"] < a["ex"][n]) & (br["sd"] == s)]
        m = 12 if not len(w) else int(w[0]) + 12 - int(i)
        r, e = T.walk(b.o, b.h, b.l, b.c, min(i + m, len(b.c) - 1), i + 1, s, U[int(i)], 99., 0., 0.)
        x.append(r - T.COST); ex.append(e); tm.append(m); keep.append(n); busy = e
    rng = np.random.default_rng(5)
    key, yr = b.slot * 2 + b.sess, np.array([z[:4] for z in b.date])
    P = np.empty((len(x), K))
    for n, z in enumerate(keep):
        i, s = int(a["i"][z]), int(a["sd"][z])
        for q, j in enumerate(rng.choice(np.where((key == key[i]) & (yr == yr[i]))[0], K)):
            P[n, q] = np.nan if j + tm[n] >= len(b.c) else T.walk(b.o, b.h, b.l, b.c, j + tm[n], j + 1, s, U[i], 99., 0., 0.)[0] - T.COST
    return dict(x=np.array(x), p=P, i=a["i"][keep], sd=a["sd"][keep], ex=np.array(ex)), sum(m > 12 for m in tm)


def stat(cx, v, yrs):
    b, x = cx["b"], v["x"]
    d, ci, p = X.boot(x, v["p"], np.array([z[:7] for z in b.date[v["i"]]]))
    w, q = x[x > 0], x[x <= 0]
    eq = np.r_[0, np.cumsum(x)]
    ev = sorted([(i + 1, 1) for i in v["i"]] + [(e + .5, -1) for e in v["ex"]])
    y = np.array([z[:4] for z in b.date[v["i"]]])
    return dict(n=len(x), win=float((x > 0).mean()), be=float(-q.mean() / (w.mean() - q.mean())), pts=float(x.mean() * P0), rand=float(np.nanmean(v["p"]) * P0), rwin=float(np.nanmean(v["p"] > 0)), diff=float(d * P0),
                ci=[float(z * P0) for z in ci], p=float(p), year=float(x.sum() * P0 / yrs), dd=float((np.maximum.accumulate(eq) - eq).max() * P0), lots=int(np.max(np.cumsum([e[1] for e in ev]))),
                yr={k: [int((y == k).sum()), float(x[y == k].mean() * P0)] for k in np.unique(y)})


def period(cx, d0, d1, yrs):
    t0 = T.signals(cx)["30分早抓1U"]
    t = pack(cx, *(t0[k] for k in ("i", "sd", "u", "ext")))
    b0 = breakout(cx)
    t, br = sub(t, t["ok"]), sub(b0, b0["ok"])
    a, z = run1(cx, t, d0, d1), run1(cx, br, d0, d1)
    hold = np.array([any((a["i"] < i) & (i < a["ex"]) & (a["sd"] == s)) for i, s in zip(br["i"], br["sd"])])
    add = run1(cx, sub(br, hold), d0, d1)
    g, nx = extend(cx, t, a, br)
    out = {"A 只做轉折單": stat(cx, a, yrs), "B 只做突破單": stat(cx, z, yrs), "C 兩種各做各的": stat(cx, cat(a, z), yrs), "D 一次一筆先到先做": stat(cx, run1(cx, merge(cx, t, br), d0, d1), yrs),
           "E 轉折單＋突破加碼": stat(cx, cat(a, add), yrs) if add else {"n": 0}, "E 只看加的那口": stat(cx, add, yrs) if add else {"n": int(hold.sum())}, "G 突破就多抱 1 小時": {**stat(cx, g, yrs), "ext": nx}}
    var = {}
    for nm, s, r in (("停損放轉折點外", br, {**R1, "st": 0}), ("抱 2 小時", br, {**R1, "tm": 24}), ("抱 4 小時", br, {**R1, "tm": 48}), ("抱到收盤", br, {**R1, "tm": -1}), ("轉折點外停損＋抱到收盤", br, {**R1, "st": 0, "tm": -1}),
                     ("不看 60 分方向", sub(b0, cx["b"].sess[b0["i"]] == 1), R1), ("日夜都做", sub(b0, cx["leg60"][b0["i"]] * b0["sd"] > 0), R1)):
        v = run1(cx, s, d0, d1, r)
        if v:
            var[nm] = stat(cx, v, yrs)
    return out, var


if __name__ == "__main__":
    cx = T.ctx(T.L.load())
    c20 = T.ctx(X.load20())
    res = {}
    for nm, c, d0, d1, y in (("2021-07～2024", cx, "2021-07-01", "2025-01-01", 3.5), ("2025～2026", cx, "2025-01-01", "2027", 1.98), ("2020", c20, "2020-05-20", "2021-01-01", .62)):
        m, var = period(c, d0, d1, y)
        ks = [k for k in m if k[0] in "BCDG" or k.startswith("E 轉")]
        for k, q in zip(ks, X.bh([m[k].get("p", 1.) for k in ks])):
            m[k]["q"] = float(q)
        res[nm] = {"main": m, "var": var}
        print("==", nm)
        for k, v in [*m.items(), *(("  突破單 " + k, v) for k, v in var.items())]:
            print(k, "沒有" if "pts" not in v else f"{v['n']} 筆 勝 {v['win']:.0%}（打平 {v['be']:.0%} 隨便 {v['rwin']:.0%}） 每筆 {v['pts']:+.1f}（隨便 {v['rand']:+.1f}） 差 [{v['ci'][0]:+.0f},{v['ci'][1]:+.0f}] q{v.get('q', 9):.2f} 一年 {v['year']:+.0f} 最大回落 {v['dd']:.0f} 最多 {v['lots']} 口 {v.get('ext', '')} " + str({a: (c[0], round(c[1])) for a, c in v["yr"].items()}))
    json.dump(res, open(os.path.join(HERE, "results", "res.json"), "w"), ensure_ascii=False, indent=1)
