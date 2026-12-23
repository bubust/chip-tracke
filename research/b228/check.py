"""核對：用另一份最直白的寫法重算成績（不共用 search.sim），並檢查訊號只用到當時看得到的資料"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib as L  # noqa: E402
import search as S  # noqa: E402


def plain(b, i, side, u, tg, st, tm):
    j = i + 1
    e = b.o[j]
    stop, tgt = e * (1 - side * st * u), e * (1 + side * tg * u)
    if tm < 0:
        end = j
        while end + 1 < len(b.c) and b.td[end + 1] == b.td[j] and b.sess[end + 1] == b.sess[j]:
            end += 1
    else:
        end = min(j + tm - 1, len(b.c) - 1)
    for q in range(j, end + 1):
        bad, good = (b.l[q], b.h[q]) if side > 0 else (b.h[q], b.l[q])
        if q > j and (b.o[q] - stop) * side <= 0:
            return side * (b.o[q] / e - 1), q
        if q > j and (b.o[q] - tgt) * side > 0:
            return side * (b.o[q] / e - 1), q
        if (bad - stop) * side <= 0:
            return side * (stop / e - 1), q
        if (good - tgt) * side > 0:
            return side * (tgt / e - 1), q
    return side * (b.c[end] / e - 1), end


b = L.load()
cx = S.ctx(b)
sg = S.signals(cx)
rng = np.random.default_rng(5)
bad = tot = 0
for nm in ("站上前高60", "走2.5倍順向15", "確認順向30", "拉回0.5接15", "12:30開盤起>0.5U順"):
    _, i, sd, u, ref = sg[nm]
    for tg, st, tm in ((.25, 1.5, 48), (2, 2, -1), (99, 2, 228)):
        r, x = S.sim(b.o, b.h, b.l, b.c, cx["send"], i.astype(np.int64), sd.astype(np.int64), u, ref, tg, st, tm, False)
        for k in rng.choice(np.where(~np.isnan(r))[0], 150):
            a, q = plain(b, int(i[k]), int(sd[k]), u[k], tg, st, tm)
            tot += 1
            bad += abs(a - r[k]) > 1e-12 or q != x[k]
print("逐筆重算", tot, "筆，不一樣", bad)
# 偷看檢查：把資料切到某一根為止重算，之前的訊號要一模一樣
cut = 200000
z = L.B(**b.__dict__)
for k in ("ts", "o", "h", "l", "c", "v", "hm", "td", "sess", "slot", "date", "ny"):
    setattr(z, k, getattr(b, k)[:cut])
s2 = S.signals(S.ctx(z))
diff = {}
for n in sg:
    a, c = sg[n], s2[n]
    m, w = a[1] < cut - 300, c[1] < cut - 300
    same = m.sum() == w.sum() and np.array_equal(a[1][m], c[1][w]) and np.array_equal(a[2][m], c[2][w]) and np.allclose(a[3][m], c[3][w]) and np.allclose(a[4][m], c[4][w], equal_nan=True)
    if not same:
        diff[n] = (int(m.sum()), int(w.sum()))
print("切掉後面的資料重算，訊號不一樣的：", len(diff), "／", len(sg), dict(list(diff.items())[:5]))
