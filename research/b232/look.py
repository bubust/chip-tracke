"""B232 先看現況（只用練習段 2021-07～2024）：同樣的進場，最多賺到幾 U、什麼時候賺到、最後吐回多少。python research/b232/look.py"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "b231"))
import run as R  # noqa: E402

cx = R.prep(R.T.L.load())
b, P0 = cx["b"], R.P0
out = {}
for rel, nm in ((1, "順"), (-1, "逆")):
    v = R.trades(cx, ("60分", 30, "抱1小時", "日盤", rel), "2021-07-01", "2025-01-01")
    row = []
    for x, i, s, u in zip(v["x"], v["i"], v["sd"], v["u"]):
        j, e = i + 1, b.o[i + 1]
        r = {"h1": x / u}
        for lab, end in (("1h", i + 12), ("收盤", cx["send"][i + 1])):
            best, bt, stop = 0., 0, False
            for q in range(j, min(end, len(b.c) - 1) + 1):
                if s * ((b.l[q] if s > 0 else b.h[q]) / e - 1) <= -u:
                    stop = True
                    break
                g = s * ((b.h[q] if s > 0 else b.l[q]) / e - 1) / u
                if g > best:
                    best, bt = g, q - i
            r[lab] = (best, bt * 5, -1. if stop else s * (b.c[min(end, len(b.c) - 1)] / e - 1) / u)
        r["u"] = u
        row.append(r)
    o = {"n": len(row), "1U點": round(float(np.median([r["u"] for r in row]) * P0))}
    for lab in ("1h", "收盤"):
        m, t, f = (np.array([r[lab][k] for r in row]) for k in range(3))
        o[lab] = {"最多賺到U_四分位": [round(float(z), 2) for z in np.percentile(m, [25, 50, 75, 90])], "最高點在第幾分鐘_中位": float(np.median(t[m > 0])), "平均最多賺U": round(float(m.mean()), 2), "平均最後U": round(float(f.mean()), 3), "停損%": round(float((f == -1).mean()), 2),
                  **{f"賺過{k}U": {"佔": round(float((m >= k).mean()), 2), "最後不賺": round(float((f[m >= k] <= 0).mean()), 2), "最後平均U": round(float(f[m >= k].mean()), 2), "最多平均U": round(float(m[m >= k].mean()), 2)} for k in (.5, 1, 1.5, 2)}}
    out[nm] = o
json.dump(out, open(os.path.join(HERE, "results", "look.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False, indent=1))
