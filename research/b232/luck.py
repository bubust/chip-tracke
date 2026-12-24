"""20 份假行情（grid.py fake）跟真的比最好的 t 值。python research/b232/luck.py"""
import glob
import json
import os

import grid as G
import numpy as np

D = os.path.join(G.HERE, "results")
F = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(D, "fake_*.json")))]
r, out = json.load(open(os.path.join(D, "res.json"))), {}
for k, nm in (("1", "順"), ("-1", "逆")):
    real, a = G.choose(r[nm]["base"], r[nm]["practice"])[0]["t"], [f[k][0] for f in F]
    out[nm] = dict(n=len(F), real=real, fake=a, ge=int(sum(z >= real for z in a)), got=sum(z > 0 for z in a))
    print(nm, len(F), "份　真", round(real, 2), "假的中位", round(float(np.median(a)), 2), "最大", round(max(a), 2), "贏過真的", out[nm]["ge"], "選得出來的", out[nm]["got"])
json.dump(out, open(os.path.join(D, "luck.json"), "w"), ensure_ascii=False)
