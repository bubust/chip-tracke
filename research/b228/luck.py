"""運氣檢查：真行情跟 20 份假行情（search.py 0 20 先跑）走同一套挑法，比最後挑到多少 → results/luck.json"""
import glob
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def ok(v):
    return "ret" in v and v["ret"] > 0 and v["win"] > v["be"] and v["edge"] > 0


def summ(f):
    o = json.load(open(f))
    v = [x for x in o["val"] if "ret" in x]
    return dict(passed=o["passed"], sm=round(o["rows"][0]["sm"], 2), t=round(max(r["t"] for r in o["rows"]), 2), cand=len(o["pick"]), ok=sum(ok(x) for x in o["val"]),
                vmean=round(float(np.mean([x["ret"] for x in v])) * 378, 1), vt=round(max(x["t"] for x in v), 2))


R = summ(os.path.join(HERE, "results", "train.json"))
F = [summ(f) for f in sorted(glob.glob(os.path.join(HERE, "data", "fake_*.json")))]
for k in R:
    a = np.array([f[k] for f in F])
    print(k, "真", R[k], "假 中位", round(float(np.median(a)), 2), "範圍", a.min(), a.max(), "假的≥真的", int((a >= R[k]).sum()), "/", len(F))
json.dump({"real": R, "fake": F}, open(os.path.join(HERE, "results", "luck.json"), "w"), ensure_ascii=False)
