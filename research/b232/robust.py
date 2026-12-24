"""B232 補做：入選規則的參數、滑價、分年（看完第一輪才加）。python research/b232/robust.py"""
import json
import os

import numpy as np
import grid as G
import trail as W

P0 = W.P0
cx, c2 = W.prep(W.T.L.load()), W.prep(W.X.load20())
PER = (("21-24", cx, "2021-07-01", "2025-01-01"), ("25-26", cx, "2025-01-01", "2027"), ("2020", c2, "2020-05-20", "2021-01-01"))
out = {}
for rel, nm in ((-1, "逆"), (1, "順")):
    S = [(p, c, W.entries(c, rel, a, z)) for p, c, a, z in PER]
    B = [W.go(c, v, W.end_of(c, v, "1小時"), {})[0] for _, c, v in S]
    GR = [G.groups(c, v) for _, c, v in S]

    def row(e, r):
        X = [W.go(c, v, W.end_of(c, v, e), r)[0] for _, c, v in S]
        q = [G.look(x, v["u"], g)[0] for x, (_, _, v), g in zip(X, S, GR)]
        n = [len(x) for x in X]
        return [round(float(x.mean() * P0), 1) for x in X] + [round(float(sum(x.sum() for x in X) / sum(n) * P0), 1)] + [round(z, 2) for z in q], X

    T = {"抱1小時": row("1小時", {})[0]}
    for a in (.3, .5, .7, 1.):
        for f in (.1, .2, .3, .4, .5, .6):
            T[f"60分反轉 賺過{a}U留{f:.0%}"] = row("抱到60分反轉", dict(a=a, f=f))[0]
    for e in G.ENDS:
        T[f"{e} 賺過0.5U留30%"] = row(e, dict(a=.5, f=.3))[0]
        T[f"{e} 不管"] = row(e, {})[0]
        T[f"{e} 0.7U出一半保本"] = row(e, dict(half=.7, a=.7, be=.05))[0]
        T[f"{e} 賺過1U回撤.382"] = row(e, dict(a=1, rt=.382))[0]
    out[nm] = T
    print(f"\n### {nm}：每筆 21-24／25-26／2020／合計，吐光率 三段")
    for k, z in T.items():
        print(k, z)
    for r, lab in ((dict(a=.5, f=.3), "留30%"), (dict(half=.7, a=.7, be=.05), "出一半"), (dict(a=1, rt=.382), "回撤.382")):
        _, X = row("抱到60分反轉", r)
        x, b, y, s, ym = (np.concatenate(z) for z in (X, B, [v["yr"] for _, _, v in S], [v["sd"] for _, _, v in S], [v["ym"] for _, _, v in S]))
        lo, hi, p = G.boot(x - b, ym)
        eq = np.sort(x)[:-10].mean() * P0
        u = np.concatenate([v["u"] for _, _, v in S])
        out[nm + lab] = dict(all=[len(x), float(x.mean() * P0), float((x > 0).mean()), float((x - b).mean() * P0), lo, hi, p], yr={int(k): [int((y == k).sum()), round(float(x[y == k].mean() * P0), 1), round(float(b[y == k].mean() * P0), 1)] for k in np.unique(y)}, long=float(x[s > 0].mean() * P0), short=float(x[s < 0].mean() * P0), cut10=float(eq), slip={k: float(x.mean() * P0 - k) for k in (2, 5)}, w=float(x[x > 0].mean() * P0), l=float(x[x <= 0].mean() * P0))
        z = out[nm + lab]
        print(lab, "三段合計", [round(q, 3) for q in z["all"]], "多", round(z["long"]), "空", round(z["short"]), "去10大", round(eq, 1), "賺", round(z["w"]), "賠", round(z["l"]), z["yr"])
json.dump(out, open(os.path.join(W.HERE, "results", "robust.json"), "w"), ensure_ascii=False)
