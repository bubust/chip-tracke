"""浪名篩選：只看練習段。每個訊號 × 浪名分組，用幾組固定出場看平均"""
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
N = json.load(open(os.path.join(HERE, "data", "names.json")))
res = []
for n, v in N.items():
    cat, i, sd, u, ref = sg[n]
    tr = (b.date[i] >= "2021-07-01") & (b.date[i] < "2024")
    grp = np.array([("順浪" if x[0] == s else "逆浪") + x[2] if x else "無" for x, s in zip(v, sd)])
    sim_ = np.array([("並列" if x and x[4] is not None and x[4] - x[3] < .05 else "分得出") for x in v])
    kind = np.where(np.char.startswith(grp, "順浪"), "順浪", "逆浪")
    for g in list(np.unique(grp)) + ["順浪", "逆浪", "並列", "分得出"]:
        m = tr & ((grp == g) | (kind == g) | (sim_ == g))
        if m.sum() < 80:
            continue
        ts = []
        for tg, st, tm in ((1, 1, 96), (1.5, 1, 96), (2, 1.5, 228), (3, 2, 228), (99, 2, 228), (.5, 1.5, 96)):
            r, _ = S.sim(b.o, b.h, b.l, b.c, cx["send"], i[m].astype(np.int64), sd[m].astype(np.int64), u[m], ref[m], tg, st, tm, True)
            r = r[~np.isnan(r)] - S.COST
            ts.append((r.mean() * 100, r.mean() / r.std() * np.sqrt(len(r)), len(r), (r > 0).mean()))
        a = np.array(ts)
        res.append((float(a[:, 1].mean()), n, g, int(a[0, 2]), a[:, 0].mean().round(4), [round(float(x), 2) for x in a[:, 1]]))
res.sort(reverse=True)
print("組數", len(res))
for r in res[:14] + res[-6:]:
    print(r)
