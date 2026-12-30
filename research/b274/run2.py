"""B274 第二部分：規則見 PLAN2.md。python research/b274/run2.py → results/b274_2.json"""
import json, os, sys
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [ROOT, os.path.join(ROOT, "research", "b94")]
from run60 import bh, boot  # noqa: E402
from wave.bigday import is_settle  # noqa: E402
COST, HOLD, RNG = 0.0002, 276, np.random.default_rng(2742)


def signals(h, l, c, o):
    """做多寫法（做空把價格乘 -1 傳進來）→ 甲、乙兩份單 [(進場第幾根, 進場價, 停損, H, H+0.38A, 碰價嗎, H 是新高嗎)]"""
    n = len(h); a, b, used = [], [], None
    H = pd.Series(h).rolling(60).max().values; h4 = pd.Series(h).rolling(4).max().values; h288 = pd.Series(h).rolling(348).max().values
    for i in range(400, n - 1):
        top = H[i]
        if top == used:
            continue
        k = i - 59 + int(np.flatnonzero(h[i - 59:i + 1] == top)[-1]); A = top - l[k - 95:k + 1].min()
        if A < .015 * abs(top):
            continue
        P = top - .38 * A; u = abs(P)
        if h4[i] - P < .006 * u or c[i] <= P or l[i + 1] > P:
            continue
        used = top; new, t2 = bool(top >= h288[i]), top + .38 * A
        a.append((i + 1, min(P, o[i + 1]), P - .0035 * u, top, t2, True, new))
        j = next((q for q in range(i + 1, min(n - 1, i + 7)) if c[q] > P), None)
        if j is not None:
            e, s = o[j + 1], l[i + 1:j + 1].min() - .0005 * u
            if e < top and e - s <= .01 * u:
                b.append((j + 1, e, s, top, t2, False, new))
    return a, b


def walk(o, h, l, c, i, e, s, t1, t2, touch):
    """→ 每筆 %（扣成本前），兩半各一"""
    u, got, st, be = abs(e), [], s, False
    for j in range(i, min(len(o), i + HOLD)):
        if j > i and o[j] <= st:
            got += [o[j]] * (2 - len(got)); break
        if l[j] <= st:
            got += [st] * (2 - len(got)); break
        if not (touch and j == i):
            for t in (t1, t2)[len(got):]:
                if h[j] >= t:
                    got.append(max(t, o[j]) if j > i else t)
            if len(got) == 2:
                break
        if not be and (got or h[j] >= e + .005 * u) and not (touch and j == i):
            be, st = True, max(st, e)
    got += [c[min(len(o) - 1, i + HOLD - 1)]] * (2 - len(got))
    return (sum(got) / 2 - e) / u - COST


def main():
    d = pd.read_csv(os.path.join(ROOT, "research", "b227", "data", "tx5.csv.gz")).reset_index(drop=True)
    dt = pd.to_datetime(d.ts + 28800, unit="s"); X = {1: [d[k].values.astype(float) for k in "ohlc"]}
    dy, hm = dt.dt.strftime("%Y-%m-%d").values, dt.dt.strftime("%H:%M").values
    ds = sorted({a for a, b in zip(dy, hm) if b == "09:00"}); st = {a for i, a in enumerate(ds) if is_settle(a, ds[max(0, i - 25):i])}
    ro = [i for i in range(1, len(d)) if hm[i] == "13:30" and dy[i] in st]; f = np.ones(len(d))
    for i in ro: f[:i] *= X[1][0][i] / X[1][3][i - 1]                       # 換月接平
    print("換月", len(ro), "最早的倍數", round(f[0], 3)); X[1] = [a * f for a in X[1]]
    o, h, l, c = X[1]; X[-1] = [-o, -l, -h, -c]
    MO, YR, HM = dt.dt.strftime("%Y-%m").values, dt.dt.year.values, (dt.dt.hour * 60 + dt.dt.minute).values
    ok = np.arange(len(d)); ok = ok[(ok > 500) & (ok < len(d) - HOLD - 2)]; by = {y: ok[YR[ok] == y] for y in set(YR)}
    R = {}

    def go(key, s, v, st=None):
        O, Hh, Ll, Cc = X[s]; x, y, m, my, yr, gap = [], [], [], [], [], 0
        for i, e, sl, t1, t2, tch, _ in v:
            if i >= len(O) - HOLD: continue
            u = abs(e); sl = e - st * u if st else sl
            if sl >= e:                                                # 開盤就跌破停損：進場馬上出，只賠成本
                gap += 1; x.append(-COST); m.append(MO[i]); yr.append(YR[i]); y += [-COST] * 5; my += [MO[i]] * 5; continue
            x.append(walk(O, Hh, Ll, Cc, i, e, sl, t1, t2, tch)); m.append(MO[i]); yr.append(YR[i])
            for j in RNG.choice(by[YR[i]], 5):
                f = O[j]; g = abs(f) / u; y.append(walk(O, Hh, Ll, Cc, int(j), f, f - (e - sl) * g, f + (t1 - e) * g, f + (t2 - e) * g, False)); my.append(MO[j])
        x, y, yr = np.array(x) * 100, np.array(y) * 100, np.array(yr)
        R[key] = {"n": len(x), "gap": gap, "win": round(float((x > 0).mean()), 3), "pct": round(float(x.mean()), 4), "rand_win": round(float((y > 0).mean()), 3), "rand": round(float(y.mean()), 4),
                  "yr": {int(k): [int((yr == k).sum()), round(float(x[yr == k].mean()), 3)] for k in sorted(set(yr))}, "test": boot(x, y, np.array(m), np.array(my))} if len(x) else {"n": 0}

    for s, nm in ((1, "多"), (-1, "空")):
        O, Hh, Ll, Cc = X[s]; A, B = signals(Hh, Ll, Cc, O)
        go("甲" + nm, s, A); go("乙" + nm, s, B)
        for k, v in (("甲", A), ("乙", B)):
            go(f"參考 {k}{nm} 開盤20分", s, [q for q in v if 525 <= HM[q[0]] < 545])
            go(f"參考 {k}{nm} 新高", s, [q for q in v if q[6]]); go(f"參考 {k}{nm} 非新高", s, [q for q in v if not q[6]])
            go(f"參考 {k}{nm} 2026-11後", s, [q for q in v if MO[q[0]] >= "2026-11"])
        for st in (.0023, .01): go(f"參考 甲{nm} 停損{st:.2%}", s, A, st)
    q = bh({k: R[k]["test"]["p"] for k in ("甲多", "甲空", "乙多", "乙空")})
    for k, v in R.items():
        if k in q: v["q"] = round(q[k], 4)
        print(k, json.dumps(v, ensure_ascii=False, default=float))
    json.dump(R, open(os.path.join(HERE, "results", "b274_2.json"), "w"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()
