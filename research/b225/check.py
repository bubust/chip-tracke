"""B225 檢查：加權 09:00 開盤價接近昨收，跳空日會用買不到的價成交 → 換掉再跑（PLAN.md 補充）。python research/b225/check.py → results/check.json"""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run as X  # noqa: E402

Q, R = X.Q, X.R


def go(m15, sim, ma5, start, day_of, seed, no_first=None):
    B = X.orders_b(m15)
    if no_first is not None:                                          # 下一根是當天第一根 → 不掛單
        B = [({} if i + 1 < len(B) and no_first[i + 1] else o) for i, o in enumerate(B)]
    rng, out = np.random.default_rng(seed), {}
    for k in "BC":
        for st in ("150", "300", "結構"):
            tr = X.book(k, st, False, B, sim, day_of, start, ma5)
            out[f"{k}｜停損{st}"] = {"all": X.pk(tr, Q.placebo(tr, sim, day_of, start, rng)), "long": X.pk([t for t in tr if t["side"] > 0]),
                                   "short": X.pk([t for t in tr if t["side"] < 0]), "front": X.pk([t for t in tr if t["date"] < X.CUT]), "back": X.pk([t for t in tr if t["date"] >= X.CUT])}
    q = R.bh({k: (v["all"].get("test") or {}).get("p") for k, v in out.items()})
    for k in q:
        out[k]["all"]["test"]["q"] = round(q[k], 4)
    return out


def show(t, o):
    print("==", t)
    for k, v in o.items():
        a = v["all"]
        print(k, {x: a.get(x) for x in ("n", "win", "be", "rand", "R", "rand_R", "pts", "sum", "mdd", "yr")}, a.get("test"), "| 多", [v["long"].get(x) for x in ("n", "win", "R")],
              "空", [v["short"].get(x) for x in ("n", "win", "R")], "| 前", [v["front"].get(x) for x in ("n", "win", "R")], "後", [v["back"].get(x) for x in ("n", "win", "R")])


def tx_bars():
    """台指期 5 分 K → 15 分 K（日盤＋夜盤照時間連起來）"""
    d = pd.read_csv(os.path.join(X.ROOT, "research", "b131", "data", "tx_5m.csv"))
    d["k"] = d.ts // 900
    g = d.groupby("k")
    b = pd.DataFrame({"o": g.o.first(), "h": g.h.max(), "l": g.l.min(), "c": g.c.last(), "ts": g.ts.first()}).reset_index(drop=True)
    b["date"] = pd.to_datetime(b.ts + 8 * 3600, unit="s").dt.strftime("%Y-%m-%d %H:%M")
    # 交易日：15:00 以後算下一個交易日 → 用「離上一根超過 60 分鐘而且是 08:45」切
    hm = b.date.str[11:]
    b["day_of"] = ((hm >= "08:45") & (hm.shift(1, fill_value="00:00") < "08:45") | (b.index == 0)).cumsum()
    return b


def main():
    Q.init()
    m15 = Q.G["m15"]
    days = list(dict.fromkeys(m15.day))
    start = Q.G["fk"][days[60]]
    day_of = pd.Series(m15.day).map({d: n for n, d in enumerate(days)}).values
    d = Q.G["daily"]
    ma5 = m15.day.map(dict(zip(d.date, d.c.rolling(5).mean().shift(1)))).values
    first = np.r_[True, day_of[1:] != day_of[:-1]]
    sim = m15.copy()
    for k in "ohl":
        sim.loc[first, k] = sim.loc[first, "c"]
    gap = (m15.o - m15.c.shift(1))[first].abs()
    print("第一根：開盤離昨收中位", round(float(gap.median()), 1), "點；第一根收盤離昨收中位", round(float((m15.c - m15.c.shift(1))[first].abs().median()), 1), "點")
    o = {"第一根換成收盤": go(m15, sim, ma5, start, day_of, 1), "不在第一根進場": go(m15, sim, ma5, start, day_of, 2, first)}
    b = tx_bars()
    dc = b.groupby("day_of").c.last().rolling(5).mean().shift(1)
    print("台指期 15 分 K", len(b), b.date.iloc[0], b.date.iloc[-1])
    o["台指期"] = go(b, b, b.day_of.map(dc).fillna(np.inf).values, 60, b.day_of.values, 3)
    for k, v in o.items():
        show(k, v)
    json.dump(o, open(os.path.join(HERE, "results", "check.json"), "w"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()
