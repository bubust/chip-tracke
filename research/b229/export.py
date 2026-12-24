"""把固定規則的回測數字、每段波浪的長度比例表寫成網站用的 wave/turns_bt.json：python research/b229/export.py"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import turn as T  # noqa: E402

b = T.L.load()
cx = T.ctx(b)
s = T.signals(cx)["30分早抓1U"]
base = dict(cond="順60分＋日盤", st=1, tm=12, md=0)
out = {"src": "research/b229（台指期 5 分 K，2021-07～2026-12-22，點數以 37,800 計）"}
for k, tg in (("main", 99.), ("tp", .5)):
    v = T.score(cx, s, {**base, "tg": tg}, "2021-07-01", "2027", K=20, full=True)
    out[k] = {"n": v["n"], "win": round(v["win"], 2), "be": round(v["be"], 2), "pts": round(v["pts"], 1), "rand": round(v["pwin"], 2), "rand_pts": round(v["pret"] * 378, 1), "v": "△",
              "side": {str(q): [int((v["sd"] == q).sum()), round(float((v["x"][v["sd"] == q] > 0).mean()), 2), round(float(v["x"][v["sd"] == q].mean() * 37800), 1)] for q in (1, -1)}}
out["tp"]["u"] = .5
e = json.load(open(os.path.join(HERE, "results", "exam.json")))[0]      # 只看挑選之後的 2025～2026
out["oos"] = {"n": int(e["n"]), "win": round(e["win"], 2), "pts": round(e["pts"], 1), "lo": round(e["ci"][0]), "hi": round(e["ci"][1])}
e = json.load(open(os.path.join(HERE, "results", "exam_2020.json")))[0]  # 從沒看過的 2020 年
out["y2020"] = {"n": int(e["n"]), "win": round(e["win"], 2), "be": round(e["be"], 2), "pts": round(e["pts"], 1)}
legs = {}
for tf in (15, 30, 60):
    x = T.L.agg(b, tf)
    i, p, t, ci = T.L.zz(x.h, x.l, T.L.theta(x, T.L.DEG[tf]))
    sz = np.abs(p[1:] / p[:-1] - 1)
    r = np.array([sz[j] / np.median(sz[j - 40:j]) for j in range(40, len(sz))])
    tb = []
    for g in (.4, .6, .8, 1, 1.25, 1.5, 2, 2.5, 3, 4):
        k = r[r >= g]
        if len(k) >= 40:
            tb.append([g, round(float(np.median(k) - g), 2)])
    legs[str(tf)] = {"n": len(r), "left": tb}
out["legs"] = legs
json.dump(out, open(os.path.join(HERE, "..", "..", "wave", "turns_bt.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False))
