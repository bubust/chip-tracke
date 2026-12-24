"""B240：兩支台指期程式對不上，逐點查是誰沒照 PLAN。只讀。"""
import json, os, sqlite3, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np, pandas as pd
import fut as F
from wave import engine as E
import inspect
print(inspect.getsource(E.atr))
d = F.load5()
T = pd.read_csv("data/fut_trades.csv.gz")
q = T[(T.rule == "T1") & (T.ex == "梯")].copy()
q["k"], q["sess"], q["t"] = d.k.to_numpy()[q.i], d.sess.to_numpy()[q.i], d.t.to_numpy()[q.i]
print("T1 梯 進場在開盤 15 分內：", (q.k < 15).sum(), "；各規則：", {r: int((d.k.to_numpy()[g.i.astype(int)] < 15).sum()) for r, g in T[~T.rule.isin(["T7", "T8"])].groupby("rule")})
print("開盤後第幾分鐘進場（前幾個）", q.k.value_counts().sort_index().head(4).to_dict())
J = json.load(open("results/fut.json", encoding="utf-8"))
for r in J:
    if r["rule"] in ("T7", "T8"):
        print(r["rule"], {k: r[k] for k in ("n", "win", "y", "ctl", "d", "pts")})
z = T[T.rule == "T8"]
print(z.head(4)[["i", "y", "pts", "px", "ym"]])
c = sqlite3.connect("file:../../chip_data/wave.db?mode=ro", uri=True)
f = pd.read_sql("select date,contract,o,c from fut_daily where sess='day' and date<'2017-02-20' order by date", c)
print(f.drop_duplicates("date").head(14).to_string())
print("同一天有幾個合約", pd.read_sql("select n,count(*) k from (select date,count(*) n from fut_daily where sess='day' group by date) group by n", c).to_dict("records"))
R = json.load(open("audit/recheck_out.json", encoding="utf-8"))
print({k: len(v) for k, v in R.items()}, R["T8"][:3])
a = pd.DataFrame(R["T1_long"])
a["t"] = pd.to_datetime(a.entry_t, unit="s")
m = q[q.s == 1]
both = set(a.t) & set(pd.to_datetime(m.t))
print("多單 進場時間相同", len(both), "重算", len(a), "原本", len(m), "｜重算的時間差 8 小時的話相同", len(set(a.t + pd.Timedelta(hours=8)) & set(pd.to_datetime(m.t))))
