"""B248 檢查：網站的記錄規則（wave/bigday.py）跟 B246 考試的 K6 逐筆比對，順便算找的那段＋切掉未來資料
python research/b248/check.py <5 分 K csv.gz> <wave.db> <B246 trades.csv>（資料都在本機，不進 repo）"""
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from wave import bigday as B  # noqa: E402

q = pd.read_csv(sys.argv[1])
bars = [tuple(r) for r in q[["ts", "o", "h", "l", "c", "v"]].itertuples(index=False)]
TS = np.array([b[0] for b in bars])
con = sqlite3.connect(f"file:{Path(sys.argv[2]).as_posix()}?mode=ro", uri=True)
con.row_factory = sqlite3.Row
days = B.daily([dict(r) for r in con.execute("SELECT date,sess,contract,h,l,c,ref_close FROM fut_daily WHERE date>='2020-01-01' ORDER BY date")])
cut = lambda a, z: bars[np.searchsorted(TS, a):np.searchsorted(TS, z)]                 # noqa: E731
have = {x["date"] for x in days}
add = []                                                                              # 本機資料庫少的那幾天，用 5 分 K 拼
for d in sorted(set((pd.to_datetime(TS + 28800, unit="s")).strftime("%Y-%m-%d"))):
    if d not in have and len(cut(B._at(d, 8, 45), B._at(d, 13, 45))) >= 50:
        p = max(x for x in have | {a["date"] for a in add} if x < d)
        z = cut(B._at(p, 15), B._at(d, 13, 45))
        add.append({"date": d, "h": max(b[2] for b in z), "l": min(b[3] for b in z), "c": z[-1][4], "con": "", "ref": None})
print("本機日資料補了", len(add), "天", [a["date"] for a in add][:3], "…")
days = sorted(days + add, key=lambda x: x["date"])


def run(d, k, till=None):
    b = [x for x in cut(B._at(days[k]["date"], 8), B._at(d, 14)) if till is None or x[0] < till]
    return B.day_info(d, days[:k + 1], k, b, days[k + 1] if till is None else None), b


out = []
for k in range(20, len(days) - 1):
    d = days[k + 1]["date"]
    if d < "2020-06-01":
        continue
    x, b = run(d, k)
    if not x or x["lk"]:
        if x:
            print("鎖住不記", d, round(x["mv"], 2))
        continue
    r = {"date": d, "side": x["side"], "mv": x["mv"], "e": x["e"], "atr": x["atr"], "path": [[z[j] / x["e"] for z in b if x["t0"] <= z[0] < x["end_ts"]] for j in (2, 3, 4)]}
    for s in (1, -1):
        w = B.walk(b, s, x["atr"], x["t0"], x["end_ts"], x["e"], True)
        r[s] = B.ret(s, x["e"], w[0]) if w else np.nan
        r[f"t{s}"] = w[2] if w else 0
    out.append(r)
T = pd.DataFrame(out)
S = T[T.side != 0].copy()
S["net"] = [r[r["side"]] for _, r in S.iterrows()]
e = pd.read_csv(sys.argv[3])
e = e[e.rule == "K6"].assign(date=lambda z: z["in"].str[:10])
m = S[(S.date >= "2024-01-01") & (S.date <= "2026-12-22")].merge(e, on="date", how="outer", suffixes=("", "_r"), indicator="src")
both = m[m.src == "both"]
print(f"考試那段：網站 {len(S[(S.date >= '2024-01-01') & (S.date <= '2026-12-22')])} 筆、研究 {len(e)} 筆，同一天 {len(both)}，方向不同 {(both.side != both.side_r).sum()}，成績差超過 0.05% {(abs(both.net - both.net_r) > 5e-4).sum()}")
print("只有一邊有的（離門檻多近）：", [(r.date, r.src, None if pd.isna(r.mv) else round(r.mv, 3)) for r in m[m.src != "both"].itertuples()] if len(m) > len(both) else "沒有")
only = [r.date for r in m[m.src == "right_only"].itertuples()]
print("  研究有、網站沒有的那幾天，網站算的走勢：", T[T.date.isin(only)][["date", "mv"]].round(3).values.tolist())
print("  成績差比較多的：", both[abs(both.net - both.net_r) > 5e-4][["date", "net", "net_r", "mv"]].round(4).values.tolist())
for a, z, nm in (("2020-06-01", "2023-12-31", "找的那段"), ("2024-01-01", "2026-12-22", "考試那段"), ("2026-12-23", "2027-12-31", "之後")):
    v, al = S[(S.date >= a) & (S.date <= z)], T[(T.date >= a) & (T.date <= z)]
    if len(v):
        G = {y: list(w.path) for y, w in al.groupby(al.date.str[:4])}
        cw = np.array([np.mean([B._wins(p, r["side"], r["atr"]) for p in G[r["date"][:4]]]) for _, r in v.iterrows()])   # 跟考試一樣：同一年每一天、同方向、同樣停損停利
        ctl, dw = cw.mean(), (v.net > 0).to_numpy() - cw
        ym = v.date.str[:7].to_numpy()
        u = np.unique(ym)
        G = [dw[ym == i] for i in u]
        g = np.random.default_rng(248)
        bs = [np.concatenate([G[i] for i in g.integers(0, len(u), len(u))]).mean() for _ in range(2000)]
        yr = {y: (len(w), f"{(w.net > 0).mean():.0%}", f"{w.net.mean():+.2%}") for y, w in v.groupby(v.date.str[:4])}
        print(f"{nm} {a}～{z}：{len(al)} 天、{len(v)} 筆，勝率 {(v.net > 0).mean():.1%}，隨便一天同方向 {ctl:.1%}，每筆 {v.net.mean():+.3%}")
        print(f"  勝率差的 95% 範圍 {np.quantile(bs, .025):+.1%}～{np.quantile(bs, .975):+.1%}，p={np.mean(np.array(bs) <= 0):.3f}，最慘 {v.net.min():.2%}，每年 {yr}")
g = np.random.default_rng(1)
bad = n = 0
roll = 0
for k in g.choice(np.arange(20, len(days) - 1), 300, replace=False):                 # 只給到 10:45:00 收完的 K 棒＋那根開盤
    d = days[k + 1]["date"]
    if d < "2020-06-01":
        continue
    a, _ = run(d, k)
    t = B._at(d, 10, 45)
    b, _ = run(d, k, t + 1)
    if a and b:
        n += 1
        z = (a["side"], round(a["mv"], 9), a["e"]) != (b["side"], round(b["mv"], 9), b["e"])
        r = B.is_settle(days[k]["date"], [x["date"] for x in days[max(0, k - 25):k]])
        roll += z and r
        bad += z and not r
print(f"切掉 10:45 以後的資料：{n} 天，{bad} 天不一樣；另外結算日隔天 {roll} 天換月基準不同（盤中改用報價帶的昨日結算價）")
