"""B228 第 7 類：浪名當篩選。每次轉折確認、每次「走 1.5／2 倍順向」時，用網站 engine.count_waves 數到第幾浪 → data/names.json"""
import json
import os
import sys
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib as L  # noqa: E402
import search as S  # noqa: E402
from wave import engine as E  # noqa: E402

G = {}


def init():
    b = L.load()
    G["cx"] = S.ctx(b)
    G["b"] = b


def one(a):
    tf, q = a
    p, b = G["cx"]["P"][tf], G["b"]
    k = int(np.searchsorted(p["at"], q, side="right")) - 1
    if k < 10:
        return None
    pts = [{"i": int(p["i"][j]), "p": float(p["p"][j]), "t": "H" if p["t"][j] > 0 else "L", "ci": 0} for j in range(k - 10, k + 1)]
    a0 = int(p["tail"][k]) + 1
    d = -int(p["t"][k])
    if a0 <= q:
        e = float(b.h[a0:q + 1].max()) if d > 0 else float(b.l[a0:q + 1].min())
        pts.append({"i": pts[-1]["i"] + 1, "p": e, "t": "H" if d > 0 else "L", "ci": None})
    pr, al = E.primary_alternate(E.count_waves(pts, trend=0))
    if not pr:
        return None
    return [pr["dir"], pr["kind"], str(pr["labels"][-1]["label"]), pr["score"], (al or {}).get("score"), (al or {}).get("dir")]


if __name__ == "__main__":
    init()
    sg = S.signals(G["cx"])
    names = [n for n in sg if n.startswith(("確認順向", "走1.5倍順向", "走2.0倍順向", "站上前高")) and "墊高" not in n and "破底" not in n]
    out = {}
    with Pool(4, initializer=init) as p:
        for n in names:
            tf = int(n[-2:])
            out[n] = p.map(one, [(tf, int(q)) for q in sg[n][1]], chunksize=50)
    json.dump(out, open(os.path.join(HERE, "data", "names.json"), "w"))
    print({n: len(v) for n, v in out.items()})
