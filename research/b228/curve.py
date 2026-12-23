"""勝率跟目標距離的關係（只是說明，不挑方法）：轉折確認順著進，停損固定 1 倍門檻，目標由近到遠 → results/curve.json
另外：確認之後「先漲 X 點還是先跌 X 點」"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib as L  # noqa: E402
import search as S  # noqa: E402

b = L.load()
cx = S.ctx(b)
sg = S.signals(cx)
out = {}
for nm in ("確認順向15", "確認順向30", "確認順向60", "站上前高60", "拉回0.5接60"):
    _, i, sd, u, ref = sg[nm]
    m = b.date[i] >= "2021-07-01"
    i, sd, u, ref = i[m].astype(np.int64), sd[m].astype(np.int64), u[m], ref[m]
    rows = []
    for st in (1, 2, 3):
        for tg in (.25, .5, .75, 1, 1.5, 2, 3):
            r, x = S.sim(b.o, b.h, b.l, b.c, cx["send"], i, sd, u, ref, float(tg), float(st), 228, True)
            k = ~np.isnan(r)
            y = r[k] - S.COST
            rows.append([st, tg, int(k.sum()), round(float((y > 0).mean()), 3), round(float(-y[y <= 0].mean() / (y[y > 0].mean() - y[y <= 0].mean())), 3), round(float(y.mean() * L.P0), 1), round(float(np.median(u) * tg * L.P0)), round(float(np.median(u) * st * L.P0))])
    out[nm] = rows
    print("==", nm)
    for r in rows:
        print(f"  停損 {r[7]} 點 目標 {r[6]} 點｜{r[2]} 筆 勝率 {r[3]:.0%} 打平要 {r[4]:.0%} 平均每筆 {r[5]} 點")
json.dump(out, open(os.path.join(HERE, "results", "curve.json"), "w"), ensure_ascii=False, indent=1)
