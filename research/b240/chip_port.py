"""B240 考過的法人規則照做會怎樣（帳戶模擬，跟 port.py 同一套：10 檔、每檔 10%、隨機挑 30 次取中間）。python chip_port.py exam｜seen
考卷段從有法人資料的 2012-05-02 起算；大盤用含息的加權報酬指數。"""
import json
import os
import sys

import numpy as np
import pandas as pd

import port as PT
import run_stk as M
import stk as K

base = sys.argv[1]
Z, O, H, L, C, F, lup, ldn = PT.data(base)
P = dict(np.load(os.path.join(K.HERE, "data", f"{base}.npz")))
d, pool = [str(x) for x in Z["dates"]], Z["pool"]
dr = os.path.join(K.HERE, "data", "inst") if base == "exam" else os.path.join(K.SEEN, "b82", "data", "inst")
net, t2, have = M.trust(P, dr)
f3, _, _ = M.chips(P, dr)
a, b = ("20120502", "20210729") if base == "exam" else ("20211001", "20261020")
lo, hi = int(np.searchsorted(d, a)), int(np.searchsorted(d, b))
with np.errstate(invalid="ignore", divide="ignore"):
    t10 = (t2 >= 2) & (net / 1000 / P["V"] >= .10)
SG = {"投信連買 2 天＋佔成交量 ≥10%": (t10, ("戊 −15%/60天", "跌破月線")), "W底＋外資連買3＋投信連買2": (Z["sig_S2"] & (f3 >= 3) & (t2 >= 2), ("甲 −8%/+25%",)),
      "外資連買3＋投信連買2（隨便買）": ((f3 >= 3) & (t2 >= 2), ("甲 −8%/+25%",)), "隨便買": (pool, ("甲 −8%/+25%", "戊 −15%/60天", "跌破月線"))}
ma20 = np.column_stack([pd.Series(C[:, s]).dropna().rolling(20).mean().reindex(range(len(C))).to_numpy() for s in range(C.shape[1])])
tr = json.load(open(os.path.join(K.HERE, "results", "taiex_tr.json")))
TX = lambda i, j: ((tr[d[j]] / tr[d[i]]) ** (365.25 / (pd.Timestamp(d[j]) - pd.Timestamp(d[i])).days) - 1) * 100 if d[i] in tr and d[j] in tr else None
need = np.zeros(pool.shape, bool)
for q, _ in SG.values():
    need |= q & pool
RX, rows = {}, []
for nm, (q, es) in SG.items():
    for e in es:
        if e not in RX:
            stp, tgt, trl, mm, cap = PT.EXITS[e]
            RX[e] = PT.run(O, H, L, C, ma20, lup, ldn, need, stp, tgt, trl, mm > 0, cap)
        R, X = RX[e]
        v = np.array([PT.perf(PT.port(q & pool, R, X, O, F, lo, hi, 10, s)[0], (d[lo], d[hi])) for s in range(30)])
        rows.append(dict(sig=nm, ex=e, cagr=round(float(np.median(v[:, 0])), 1), mdd=round(float(np.median(v[:, 1])), 1), p10=round(float(np.quantile(v[:, 0], .1)), 1), p90=round(float(np.quantile(v[:, 0], .9)), 1)))
print(base, d[lo], d[hi], "大盤含息一年", TX(lo, hi))
print(pd.DataFrame(rows).to_string(index=False))
json.dump(dict(period=[d[lo], d[hi]], tr=TX(lo, hi), rows=rows), open(os.path.join(K.HERE, "results", f"chip_port_{base}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
