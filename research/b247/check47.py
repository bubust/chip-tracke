"""B247 檢查：①不共用程式重算（直接讀每天的官方原始檔，一筆一筆慢慢算）②改掉未來股價訊號不變 ③下市股 ④多扣 1% 成本 ⑤處置天數"""
import glob
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bt47 as B  # noqa: E402

T = pd.read_csv(os.path.join(HERE, "data", "trades.csv"), dtype={"sid": str, "date": str, "peer": str, "start": str})
P = B.prices()
dates = [str(x) for x in P["dates"]]
files = {os.path.basename(f)[:8]: [] for f in glob.glob(os.path.join(B.BASE, "chip-tracker-b81/research/b82/data/best/2*.csv.gz"))}
for f in glob.glob(os.path.join(B.BASE, "chip-tracker-b81/research/b82/data/best/2*.csv.gz")) + glob.glob(os.path.join(B.B240, "data/px/2*.csv.gz")):
    files.setdefault(os.path.basename(f)[:8], []).append(f)
EV = pd.read_csv(os.path.join(HERE, "data", "events.csv"), dtype={"date": str, "stock_id": str})
memo = {}


def day(d):
    if d not in memo:
        memo[d] = pd.concat([pd.read_csv(f, dtype={"stock_id": str}) for f in files[d]]).drop_duplicates("stock_id").set_index("stock_id")
    return memo[d]


def adj(sid, a, b):
    """a 日之後到 b 日（含）的除權息倍數"""
    e = EV[(EV.stock_id == sid) & (EV.date > a) & (EV.date <= b)]
    return float((e.prev_close / e.ref).prod())


bad = n = skip = 0
for rule, k in (("B", 44), ("C", 60), ("A1", 25), ("A2", 25)):
    g = T[T.rule == rule]
    for r in g.sample(min(k, len(g)), random_state=3).itertuples():
        d0, d1 = dates[r.i], dates[r.x]
        a, b = day(d0).loc[r.sid], day(d1).loc[r.sid]
        f = adj(r.sid, d0, d1)
        if rule == "B":
            x = b.open * f / a.open - 1
            if r.out == "c":                                            # 漲 10% 當場賣：當天最高真的有到
                x = max(b.open * f / a.open, 1.1) - 1
                bad += b.high * f / a.open < 1.1 - 1e-6
            net = x - .00785
        elif rule == "C":
            p, q = day(d0).loc[r.peer], day(d1).loc[r.peer]
            net = .6 * (b.open * f / a.open - 1) - .4 * (q.open * adj(r.peer, d0, d1) / p.open - 1) - .00785 - .4 * .002
        else:
            net = 1 - b.close * f / a.open - .00985
        n += 1
        if abs(net - r.net) > 5e-4:
            bad += 1
            print("不一致", rule, r.sid, d0, d1, round(net, 4), round(r.net, 4))
        # 進場那天真的在處置中（用公告日期直接比）
        if rule in "BC" and not r.start < d0:
            bad += 1
print(f"① 重算 {n} 筆，不一致 {bad}")

m = B.M(P)
c2 = {k: v.copy() for k, v in P.items()}
t0 = 1100
for k in "OHLCV":
    c2[k][t0 + 1:] *= np.random.default_rng(5).uniform(.5, 1.5, c2[k][t0 + 1:].shape)
m2 = B.M(c2)
same = all(np.allclose(getattr(m, k)[:t0 + 1], getattr(m2, k)[:t0 + 1], equal_nan=True) for k in ("pos", "slope", "pool", "R"))
s, p = 100, 200
print("② 改掉未來股價，之前的位階、斜率、股票池一樣：", same, "；偏差一樣：", np.isclose(B.dev(m, s, p, t0), B.dev(m2, s, p, t0), equal_nan=True))

col = {s: i for i, s in enumerate(m.sids)}
ev = B.events(m.dates, col)
sec = set(pd.read_csv(os.path.join(B.OLD, "sectors.csv"), dtype=str).stock_id)
for r in ev.itertuples():
    m.disp[r.i0:r.i1 + 1, r.s] = True
free = np.full((m.T + 1, m.S), m.T)
for t in range(m.T - 1, -1, -1):
    free[t] = np.where(m.disp[t], free[t + 1], t)
out, lost = {True: [], False: []}, 0
for r in ev.itertuples():
    if r.i0 < 66 or not m.pool[r.i0 - 1, r.s] or r.i0 + 2 > r.i1:
        continue
    q = B.long_trade(m, r.s, r.i0 + 2, int(free[r.i0, r.s]))
    if q:
        out[r.stock_id in sec].append(q["net"])
    elif not m.up_open[min(r.i0 + 2, m.T - 1), r.s]:
        lost += 1
print("③ 不挑、第 2 天收盤後買：", {("有產業" if k else "沒產業（下市等）"): (len(v), round(float(np.mean(v)), 4) if v else None) for k, v in out.items()}, "算不出來的", lost)
for k in ("B", "C", "B4_只看偏差", "B0_第2天就買"):
    x = T[T.rule == k].net
    print(f"④ {k} 多扣 1%：{(x - .01).mean():+.2%}，勝率 {(x > .01).mean():.1%}；去掉最賺 5%：{x.sort_values()[:int(len(x) * .95)].mean():+.2%}")
ev["len"] = ev.i1 - ev.i0 + 1
print("⑤ 處置幾天（中位）", ev.groupby([ev.start.str[:4], "repeat"]).len.median().unstack().to_dict())
c = T[T.rule == "C"]
print("⑥ 雙刀：拿掉重複月份看，賺的月份", (c.groupby(c.date.str[:6]).net.mean() > 0).mean().round(3), "共", c.date.str[:6].nunique(), "個月；同一檔最多", c.sid.value_counts().iloc[0], "筆")
