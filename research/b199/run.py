"""B200 回測：大盤解析「④ 怎麼做」風報比 1:2（wave/brief.py，B199）——規則見 PLAN.md（跑之前寫死）
python research/b199/run.py  → results/b200.json、REPORT.md"""
import json
import os
import sys
from collections import Counter, defaultdict

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "research", "b94"))
from wave import brief as BR, engine as E, intraday as I  # noqa: E402
from run60 import bh, boot  # noqa: E402

I.set_params(json.load(open(os.path.join(ROOT, "wave", "stats.json"), encoding="utf-8")))
COST = 0.0002
MAX_DAYS = 20
N_PLAC = 5
RNG = np.random.default_rng(200)
D_WIN, W60, W15 = 300, 200, 400


def load():
    m15 = pd.read_csv(os.path.join(HERE, "data", "twii_15m.csv"))
    m15["day"] = m15["date"].str[:10]
    d = pd.read_csv(os.path.join(ROOT, "research", "force", "data", "twii_d.csv"))
    d = d[d.date < m15.day.iloc[0]][["date", "o", "h", "l", "c"]]
    days = list(dict.fromkeys(m15.day))
    g = m15.groupby("day", sort=False)
    dd = pd.DataFrame({"date": days, "o": g.o.first().values, "h": g.h.max().values, "l": g.l.min().values, "c": g.c.last().values})
    daily = pd.concat([d, dd], ignore_index=True)
    # 60 分 K 自己從 15 分 K 拼（09:00、10:00、11:00、12:00 各 4 根、13:00 那根 2 根）
    m15["hr"] = m15["date"].str[11:13]
    b60, k60 = [], []                                                  # k60[j]＝這根 60 分 K 最後一根 15 分 K 的 index
    for (day, hr), x in m15.groupby(["day", "hr"], sort=False):
        b60.append((x.o.iloc[0], x.h.max(), x.l.min(), x.c.iloc[-1]))
        k60.append(int(x.index[-1]))
    return m15.reset_index(drop=True), daily.reset_index(drop=True), np.array(b60, float), np.array(k60)


def pivots(h, l, c, deg):
    th = I.theta(h, l, c, E.deg_cfg(deg))
    cf, tn = E.state_at(E.zigzag(h, l, th), h, l, len(c) - 1)
    return [{"p": float(q["p"]), "t": q["t"]} for q in cf + ([tn] if tn else [])]


def plan_at(i, m15, daily, b60, k60, dix, first_k):
    """第 i 根 15 分 K 收盤時網站會給的那一套"""
    day = m15.day[i]
    di = dix[day]
    k0 = first_k[day]
    part = m15.iloc[k0:i + 1]
    dh = np.r_[daily.h.values[max(0, di - D_WIN):di], part.h.max()]
    dl = np.r_[daily.l.values[max(0, di - D_WIN):di], part.l.min()]
    dc = np.r_[daily.c.values[max(0, di - D_WIN):di], part.c.iloc[-1]]
    done60 = np.where(k60 <= i)[0]
    j60 = done60[-W60:]
    p60 = pivots(b60[j60, 1], b60[j60, 2], b60[j60, 3], "intra") if len(j60) >= 40 else []
    a = max(0, i + 1 - W15)
    p15 = pivots(m15.h.values[a:i + 1], m15.l.values[a:i + 1], m15.c.values[a:i + 1], "intra15") if i + 1 - a >= 40 else []
    return BR.build(dh, dl, dc, float(m15.c[i]), p60, None, p15)


def rows_of(b):
    return {r["k"]: r for r in (b or {}).get("plan", {}).get("rows", [])} if b else {}


def simulate(m15, j0, side, entry, stop, target, fill_bar_stop_only, day_of):
    """從第 j0 根開始抱（j0 是成交那根）；回 (出場價, 原因, 出場那根, 同一根兩個都碰到)"""
    d0 = day_of[j0]
    n = len(m15)
    for j in range(j0, n):
        o, h, l, c = m15.o[j], m15.h[j], m15.l[j], m15.c[j]
        if j > j0 and day_of[j] - d0 >= MAX_DAYS:
            return float(m15.o[j]), "time", j, False
        hit_s = (l <= stop) if side > 0 else (h >= stop)
        hit_t = (h >= target) if side > 0 else (l <= target)
        if j == j0 and fill_bar_stop_only:
            hit_t = False
        if j > j0:                                                     # 跳空越過
            if (side > 0 and o <= stop) or (side < 0 and o >= stop):
                return float(o), "stop", j, False
            if (side > 0 and o >= target) or (side < 0 and o <= target):
                return float(o), "target", j, False
        if hit_s:
            return float(stop), "stop", j, bool(hit_t)
        if hit_t:
            return float(target), "target", j, False
    return float(m15.c[n - 1]), "open", n - 1, False


def r_of(side, entry, stop, exitp):
    risk = abs(entry - stop)
    return (side * (exitp - entry) - COST * entry) / risk, side * (exitp - entry) - COST * entry


def main():
    m15, daily, b60, k60 = load()
    dix = {d: i for i, d in enumerate(daily.date)}
    first_k = {}
    for k, d in enumerate(m15.day):
        first_k.setdefault(d, k)
    days = list(dict.fromkeys(m15.day))
    day_of = pd.Series(m15.day).map({d: n for n, d in enumerate(days)}).values
    last_of_day = set(m15.groupby("day").apply(lambda x: x.index[-1]).values)
    n = len(m15)
    trades = []
    i = 0
    prev = None
    start = first_k[days[60]] if len(days) > 60 else 0                 # 前 60 天讓分 K 轉折暖機
    i = start
    while i < n - 1:
        b = plan_at(i, m15, daily, b60, k60, dix, first_k)
        R = rows_of(b)
        e, s_, x_ = R.get("進場"), R.get("停損"), R.get("出場")
        side = (b or {}).get("plan", {}).get("side")
        order = None
        if e and s_ and x_ and e.get("p") is not None:
            order = {"how": e.get("how"), "p": e["p"], "stop": s_["p"], "target": x_["p"], "side": side, "tf": e.get("tf") or "日線"}
        # 「日線收盤站上 5 日線才進」：前一根還是 close 單、這根（當天最後一根）收盤後變成已確認 → 隔天開盤進
        go = None
        if i in last_of_day and prev and prev["how"] == "close" and order and order["side"] == prev["side"] and order["how"] == "limit":
            go = dict(order, how="open", tf="日線")
        prev = order
        if go is None and order and order["how"] in ("stop", "limit"):
            j = i + 1
            o, h, l = m15.o[j], m15.h[j], m15.l[j]
            sd, p = order["side"], order["p"]
            fill = None
            if order["how"] == "stop" and ((sd > 0 and h >= p) or (sd < 0 and l <= p)):
                fill = max(o, p) if sd > 0 else min(o, p)
            if order["how"] == "limit" and ((sd > 0 and l <= p) or (sd < 0 and h >= p)):
                fill = min(o, p) if sd > 0 else max(o, p)
            if fill is not None and (sd * (fill - order["stop"]) > 0) and (sd * (order["target"] - fill) > 0):
                ex, why, jx, both = simulate(m15, j, sd, fill, order["stop"], order["target"], True, day_of)
                rr, pts = r_of(sd, fill, order["stop"], ex)
                trades.append({"i": int(j), "date": m15.date[j], "side": sd, "how": order["how"], "tf": order["tf"], "entry": fill,
                               "stop": order["stop"], "target": order["target"], "exit": ex, "why": why, "both": both, "R": rr, "pts": pts,
                               "plan_rr": abs(order["target"] - order["p"]) / abs(order["p"] - order["stop"])})
                i = jx + 1
                prev = None
                continue
        if go is not None:
            j = i + 1
            fill, sd = float(m15.o[j]), go["side"]
            if sd * (fill - go["stop"]) > 0 and sd * (go["target"] - fill) > 0:
                ex, why, jx, both = simulate(m15, j, sd, fill, go["stop"], go["target"], False, day_of)
                rr, pts = r_of(sd, fill, go["stop"], ex)
                trades.append({"i": int(j), "date": m15.date[j], "side": sd, "how": "open", "tf": "日線", "entry": fill,
                               "stop": go["stop"], "target": go["target"], "exit": ex, "why": why, "both": both, "R": rr, "pts": pts,
                               "plan_rr": abs(go["target"] - go["p"]) / abs(go["p"] - go["stop"])})
                i = jx + 1
                prev = None
                continue
        i += 1
    # 對照：同一年、隨便挑一根，下一根開盤進，同方向、同樣停損／目標距離
    yr = m15.date.str[:4].values
    by_yr = defaultdict(list)
    for k in range(start, n - 2):
        by_yr[yr[k]].append(k)
    plac = []
    for t in trades:
        ks = by_yr[t["date"][:4]]
        dS, dT = abs(t["entry"] - t["stop"]), abs(t["target"] - t["entry"])
        for _ in range(N_PLAC):
            k = int(RNG.choice(ks))
            j = k + 1
            en = float(m15.o[j])
            st_, tg_ = en - t["side"] * dS, en + t["side"] * dT
            ex, why, jx, both = simulate(m15, j, t["side"], en, st_, tg_, False, day_of)
            rr, pts = r_of(t["side"], en, st_, ex)
            plac.append({"date": m15.date[j], "side": t["side"], "R": rr, "pts": pts, "why": why})
    return trades, plac


def summ(tr):
    if not tr:
        return {"n": 0}
    R = np.array([t["R"] for t in tr])
    P = np.array([t["pts"] for t in tr])
    eq = np.cumsum(P)
    mdd = float(np.max(np.maximum.accumulate(np.r_[0, eq]) - np.r_[0, eq]))
    streak = mx = 0
    for p in P:
        streak = streak + 1 if p <= 0 else 0
        mx = max(mx, streak)
    w = Counter(t["why"] for t in tr)
    return {"n": len(tr), "win": round(float((np.array([t["why"] for t in tr]) == "target").mean()), 4),
            "pos": round(float((P > 0).mean()), 4), "R_mean": round(float(R.mean()), 4), "pts_mean": round(float(P.mean()), 1),
            "pts_sum": round(float(P.sum()), 0), "mdd": round(mdd, 0), "max_lose_streak": mx, "why": dict(w),
            "both": int(sum(bool(t.get("both")) for t in tr)), "risk_pts_med": round(float(np.median([abs(t["entry"] - t["stop"]) for t in tr])), 0)}


if __name__ == "__main__":
    trades, plac = main()
    res = {"all": summ(trades), "long": summ([t for t in trades if t["side"] > 0]), "short": summ([t for t in trades if t["side"] < 0]),
           "placebo": summ([dict(p, entry=0, stop=0) for p in plac]) if plac else {}}
    for k in ("日線", "60 分", "15 分"):
        res[f"tf_{k}"] = summ([t for t in trades if t["tf"] == k])
    for y in sorted({t["date"][:4] for t in trades}):
        res[f"y{y}"] = summ([t for t in trades if t["date"][:4] == y])
    tests = {}
    for nm, f in (("A 全部", lambda t: True), ("B 只做多", lambda t: t["side"] > 0), ("C 只做空", lambda t: t["side"] < 0)):
        tr = [t for t in trades if f(t)]
        pl = [p for p in plac if f(p)]
        tests[nm] = boot([t["R"] for t in tr], [p["R"] for p in pl], np.array([t["date"][:7] for t in tr]), np.array([p["date"][:7] for p in pl]))
    q = bh({k: (v or {}).get("p") for k, v in tests.items()})
    for k in tests:
        if tests[k]:
            tests[k]["q"] = round(q.get(k, 1.0), 4)
            tests[k]["placebo_R"] = round(float(np.mean([p["R"] for p in plac if (k[0] == "A" or (p["side"] > 0) == (k[0] == "B"))])), 4)
    res["tests"] = tests
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    json.dump({"res": res, "trades": trades}, open(os.path.join(HERE, "results", "b200.json"), "w"), ensure_ascii=False, indent=1, default=float)
    print(json.dumps(res, ensure_ascii=False, indent=1, default=float))
