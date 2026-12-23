"""補充（看完考試後才加，只能當參考）：年線上隨便哪天買、抱 20 天 vs 年線下，三個時代各自的勝率。每隔 20 天一筆不重疊，起點輪 20 種取平均"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import daily_pick as DP  # noqa: E402

o, c, yr, s = DP.x.o.to_numpy(float), DP.c, DP.yr, DP.side200
n = len(c)
out = []
for a, z in ((1999, 2012), (2013, 2019), (2020, 2026)):
    for side, nm in ((1, "年線上買"), (-1, "年線下買")):
        for h in (1, 5, 20):
            i = np.where((yr >= a) & (yr <= z) & (s == side) & (np.arange(n) > 210) & (np.arange(n) + h < n))[0]
            r = c[i + h] / o[i + 1] - 1 - .0002
            out.append([f"{a}-{z}", nm, h, len(i), round(float(r.mean() * 100), 2), round(float((r > 0).mean()), 3), round(float(np.percentile(r, 5) * 100), 1), round(float(r.min() * 100), 1)])
            print(out[-1])
json.dump(out, open(os.path.join(HERE, "results", "trend.json"), "w"), ensure_ascii=False)
