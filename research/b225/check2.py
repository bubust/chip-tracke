"""B225 檢查 4：同期間加權 vs 台指期。python research/b225/check2.py"""
import json
import os

import numpy as np
import pandas as pd

import check as K
from run import HERE, Q, book, orders_b, pk

Q.init()
m15 = Q.G["m15"]
d = Q.G["daily"]
days = list(dict.fromkeys(m15.day))
day_of = pd.Series(m15.day).map({x: n for n, x in enumerate(days)}).values
ma5 = m15.day.map(dict(zip(d.date, d.c.rolling(5).mean().shift(1)))).values
first = np.r_[True, day_of[1:] != day_of[:-1]]
sim = m15.copy()
for k in "ohl":
    sim.loc[first, k] = sim.loc[first, "c"]
s0 = int(np.argmax(m15.date.values >= "2026-11-03 15:00"))
B = orders_b(m15)
tx = K.tx_bars()
hm = tx.date.str[11:]
dy = tx[(hm >= "08:45") & (hm < "13:45")].reset_index(drop=True)
out = {}
for k in "BC":
    for st in ("150", "300", "結構"):
        r = {"加權": pk([t for t in book(k, st, False, B, sim, day_of, s0, ma5) if t["date"] < "2026-12-16"])}
        for nm, b in (("台指期全部", tx), ("台指期日盤", dy)):
            g = b.groupby("day_of").c.last().rolling(5).mean().shift(1)
            r[nm] = pk(book(k, st, False, orders_b(b), b, b.day_of.values, 40, b.day_of.map(g).fillna(np.inf).values))
        out[f"{k}｜停損{st}"] = {a: {x: v.get(x) for x in ("n", "win", "be", "R", "pts", "sum")} for a, v in r.items()}
        print(f"{k}｜停損{st}", out[f"{k}｜停損{st}"])


def ac(b, day):
    r = np.diff(np.log(b.c.values))
    ok = (day[1:] == day[:-1])
    a, c = r[:-1][ok[1:] & ok[:-1]], r[1:][ok[1:] & ok[:-1]]
    return round(float(np.corrcoef(a, c)[0, 1]), 3), len(a)


w = m15[s0:].reset_index(drop=True)
out["前後相關"] = {"加權全期間": ac(m15, day_of), "加權同期間": ac(w, day_of[s0:]), "台指期日盤": ac(dy, dy.day_of.values), "台指期全部": ac(tx, tx.day_of.values)}
print(out["前後相關"])
json.dump(out, open(os.path.join(HERE, "results", "check2.json"), "w"), ensure_ascii=False, indent=1, default=float)
