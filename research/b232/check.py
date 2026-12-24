"""B232 核對：①純 Python 另外寫一次出場逐筆比 ②砍掉後面的資料，訊號和已出場的單不能變。python research/b232/check.py"""
import types

import numpy as np
import trail as W

cx = W.prep(W.T.L.load())
b, bad, n = cx["b"], 0, 0
x60 = W.T.L.agg(b, 60)
i, p, t, ci = W.T.L.zz(x60.h, x60.l, W.T.L.theta(x60, "intra"))
conf = [(int(x60.end[c]), int(q)) for c, q in zip(ci, t)]              # (確認在第幾根 5 分 K, 1 高點／-1 低點)
for rel in (-1, 1):
    v = W.entries(cx, rel, "2021-07-01", "2027")
    E = W.end_of(cx, v, "抱到60分反轉")
    for r in (dict(a=.5, f=.3), dict(half=.7, a=.7, be=.05), dict(a=1, rt=.382)):
        X = W.go(cx, v, E, r)[0]
        for z in range(0, len(X), 3):
            j, s, u, ext = int(v["i"][z]) + 1, int(v["sd"][z]), v["u"][z], v["ext"][z]
            e = b.o[j]
            stop, seen, w, got, q, res = e - s * e * u, 0., 1., 0., j, None
            last = next((a for a, d in conf if a > j - 1 and d == s), len(b.c) - 1)
            last = max(last, j + 11)
            while res is None:
                hi, lo = (b.h[q], b.l[q]) if s > 0 else (b.l[q], b.h[q])
                if q > j and s * (b.o[q] - stop) <= 0:
                    res = b.o[q]
                elif s * (lo - stop) <= 0:
                    res = stop
                else:
                    if "half" in r and w == 1 and s * (hi - e) / e >= r["half"] * u:
                        w, got = .5, .5 * r["half"] * u
                    seen = max(seen, s * (hi - e) / e)
                    if q == last:
                        res = b.c[q]
                    elif seen >= r["a"] * u:
                        c = [stop]
                        if "f" in r:
                            c.append(e * (1 + s * r["f"] * seen))
                        if "be" in r:
                            c.append(e * (1 + s * r["be"] * u))
                        if "rt" in r:
                            top = e * (1 + s * seen)
                            c.append(top - r["rt"] * (top - ext))
                        stop = max(c) if s > 0 else min(c)
                        if s * (b.c[q] - stop) <= 0:
                            res = b.o[q + 1]
                q += 1
            n += 1
            bad += abs(got + w * s * (res / e - 1) - W.C - X[z]) > 1e-9
print("獨立重算", n, "筆，不一致", bad)
full = {rel: (lambda v: dict(zip(v["i"], zip(v["sd"], W.go(cx, v, W.end_of(cx, v, "抱到60分反轉"), dict(a=.5, f=.3))[0], W.go(cx, v, W.end_of(cx, v, "抱到60分反轉"), dict(a=.5, f=.3))[1]))))(W.entries(cx, rel, "2021-07-01", "2027", every=True)) for rel in (1, -1)}
raw, tot, dif = W.T.L.load(), 0, 0
for cut in (150000, 220000, 300000):
    cut = min(cut, len(raw.c) - 500)
    k = types.SimpleNamespace(**{a: (z[:cut] if isinstance(z, np.ndarray) and len(z) == len(raw.c) else z) for a, z in vars(raw).items()})
    c = W.prep(k)
    for rel in (1, -1):
        v = W.entries(c, rel, "2021-07-01", "2027", every=True)
        x, ex, _ = W.go(c, v, W.end_of(c, v, "抱到60分反轉"), dict(a=.5, f=.3))
        for a, s, r, q in zip(v["i"], v["sd"], x, ex):
            if q >= cut - 400:
                continue
            tot += 1
            f = full[rel].get(a)
            dif += f is None or f[0] != s or abs(f[1] - r) > 1e-9
print("砍掉後面的資料：已出場", tot, "筆，不一致", dif)
