"""B227 波浪標示穩不穩、有沒有用（規則見 PLAN.md）：python research/b227/waves.py → results/waves.json"""
import json
import os
import sys
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run as X  # noqa: E402
from wave import engine as E, intraday as I  # noqa: E402

G, N, W0 = {}, 300, 2300


def init():
    m15, daily, h60, k60, _ = X.DT.build()
    h, l, c = h60["h"], h60["l"], h60["c"]
    G.update(h=h, l=l, c=c, o=h60["o"], t=h60["t"], th=I.theta(h, l, c, E.deg_cfg("intra")))


def one(j):
    a = j + 1 - N
    h, l, c, o = (G[k][a:j + 1] for k in ("h", "l", "c", "o"))
    an = E.analyze(o, h, l, c, "intra", t=len(c) - 1, trend=0, piv=E.zigzag(h, l, G["th"][a:j + 1]))
    p, q = an.get("primary") or {}, an.get("alternate") or {}
    if not p:
        return None
    lab = (p.get("labels") or [{}])[-1].get("label") or (p.get("labels") or [{}])[-1].get("w")
    return {"j": j, "dir": p["dir"], "kind": p["kind"], "lab": lab, "inv": p.get("invalid"), "s": p["score"], "s2": q.get("score"), "d2": q.get("dir")}


def main():
    init()
    n = len(G["c"])
    with Pool(4, initializer=init) as p:
        r = p.map(one, range(W0, n - 1), chunksize=200)
    ok = [x for x in r if x]
    by = {x["j"]: x for x in ok}
    ch = dr = nb = pairs = 0
    for x in ok:
        y = by.get(x["j"] + 1)
        if not y:
            continue
        pairs += 1
        hit = x["inv"] is not None and ((x["dir"] > 0 and G["l"][x["j"] + 1] < x["inv"]) or (x["dir"] < 0 and G["h"][x["j"] + 1] > x["inv"]))
        if (x["dir"], x["kind"], x["lab"]) != (y["dir"], y["kind"], y["lab"]):
            ch += 1
            nb += not hit
        dr += x["dir"] != y["dir"]
    out = {"n": len(ok), "換浪名比例": ch / pairs, "換方向比例": dr / pairs, "失效價沒碰到就改口（佔改口）": nb / max(ch, 1),
           "主要替代分數差<0.05": float(np.mean([abs(x["s2"] - x["s"]) < 0.05 for x in ok if x["s2"] is not None])),
           "主要替代方向相反": float(np.mean([x["d2"] != x["dir"] for x in ok if x["d2"] is not None]))}
    c, mon, T = G["c"], np.array([str(t)[:7] for t in G["t"]]), {}
    rng = np.random.default_rng(2270)
    for nm, k in (("之後 19 根", 19), ("之後 95 根", 95)):
        xs = [x for x in ok[::19] if x["j"] + k < n]
        v = np.array([x["dir"] * (c[x["j"] + k] / c[x["j"]] - 1) * 100 for x in xs])
        mm = mon[[x["j"] for x in xs]]
        # 減掉「每次都同一個方向」賺到的大盤漂移：方向平均 × 報酬平均
        d_ = np.array([x["dir"] for x in xs], float)
        raw = v * d_
        ug = np.unique(mm)
        ix = {g: np.where(mm == g)[0] for g in ug}
        f = lambda s: float((d_[s] * raw[s]).mean() - d_[s].mean() * raw[s].mean())   # noqa: E731
        bs = np.array([f(np.concatenate([ix[g] for g in rng.choice(ug, len(ug))])) for _ in range(2000)])
        T[nm] = {"n": len(xs), "方向對的比例": float((v > 0).mean()), "扣漂移後平均%": f(np.arange(len(v))), "lo": float(np.quantile(bs, .025)), "hi": float(np.quantile(bs, .975)),
                 "p": float(max(2 * min((bs <= 0).mean(), (bs >= 0).mean()), 1 / 2000))}
    q = X.R.bh({k: v["p"] for k, v in T.items()})
    for k in T:
        T[k]["q"] = q[k]
    out["用處"] = T
    json.dump(out, open(os.path.join(HERE, "results", "waves.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
