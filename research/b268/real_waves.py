"""B268 波浪教學用的真資料：python research/b268/real_waves.py 加權日K.csv（date,o,h,l,c，2000 年起）→ results/real_waves.json
轉折用網站自己的 wave/engine.py 抓，不手挑價位：
- good：中級轉折裡唯一一段「五步守住三條規則、第 5 步有創新高、接著三步也完整」→ 換成週 K
- bad：2026-11-23 起的小級轉折，數到第 4 步踩到第 1 步的頭 → 日 K
每個轉折都帶「哪一根才確認」，教學頁照這個時間才寫編號，不先露出後面的。"""
import csv
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from wave import engine as E   # noqa: E402

R = list(csv.reader(open(sys.argv[1], encoding="utf-8")))[1:]
D = [r[0] for r in R]
o, h, l, c = (np.array([float(r[i]) for r in R]) for i in (1, 2, 3, 4))


def full(p, i):
    """從第 i 個轉折（低點）起：(五步合格, 再退三步也完整)"""
    x = [q["p"] for q in p[i:i + 9]]
    s = [abs(b - a) for a, b in zip(x, x[1:])]
    five = x[2] > x[0] and x[4] > x[1] and x[5] > x[3] and not (s[2] < s[0] and s[2] < s[4])
    return five, five and x[7] < x[5] and x[8] < x[6]


def bars(a, z, week):
    g = {}
    for i, d in enumerate(D):
        if a <= d <= z:
            g.setdefault(dt.date.fromisoformat(d).isocalendar()[:2] if week else d, []).append(i)
    v = list(g.values())
    at = {D[i]: k for k, w in enumerate(v) for i in w}
    return [[round(o[w[0]]), round(max(h[w])), round(min(l[w])), round(c[w[-1]])] for w in v], [D[w[0]] for w in v], at


def pack(p, i, n, names, a, z, week):
    b, days, at = bars(a, z, week)
    return {"b": b, "days": days, "p": [[at[D[q["i"]]], round(q["p"]), nm, at[D[q["ci"]]], D[q["i"]]] for q, nm in zip(p[i:i + n], names)]}


mid, small = (E.zigzag(h, l, E.thresholds(h, l, c, k)) for k in ("mid", "small"))
lows = [i for i in range(len(mid) - 8) if mid[i]["t"] == "L"]
ok = [full(mid, i) for i in lows]
hit = [i for i, q in zip(lows, ok) if q[1]]
assert len(hit) == 1
k = next(i for i, q in enumerate(small) if D[q["i"]] == "2026-11-23")
out = {"from": D[0], "to": D[-1], "starts": len(lows), "five": sum(q[0] for q in ok), "full": len(hit),
       "good": pack(mid, hit[0], 9, ["起點", *"12345ABC"], "2009-05-25", "2010-07-02", True),
       "bad": pack(small, k, 4, ["起點", *"123"], "2026-11-16", "2026-12-24", False)}
(HERE / "results" / "real_waves.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
print({k: v for k, v in out.items() if k not in ("good", "bad")}, out["good"]["p"], len(out["good"]["b"]), out["bad"]["p"], len(out["bad"]["b"]), out["bad"]["days"], out["good"]["days"])
