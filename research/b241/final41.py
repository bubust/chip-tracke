"""B241 最後總表：每個策略用幾條共用做法各跑 200 次，加風險（單筆最慘、賠超過三成的比例）和大盤含息。python final41.py"""
import json
import os

import numpy as np
import pandas as pd

import pick41 as P
import run41 as Q

RU = {"原本 −8%/+25%": ("", "停損8%、停利25%"), "近高10%＋停損15%＋60天": ("離高點10%內", "停損15%、60天"), "近高5%＋停損15%＋60天": ("離高點5%內", "停損15%、60天"), "近高5%＋停損15%＋回落15%走": ("離高點5%內", "停損15%、回落15%走"),
      "近高5%＋不停損＋60天": ("離高點5%內", "不停損、60天"), "近高5%＋大盤季線往上＋不停損＋60天": ("離高點5%內＋大盤季線往上", "不停損、60天")}
ev, rows = P.Eval(), []
for k in Q.SG:
    for nm, (f, e) in RU.items():
        ff = tuple(f.split("＋")) if f else ()
        T = pd.concat([ev.trades(b, k, ff, e) for b in P.BL])
        if len(T) < 100 or T.groupby("b").size().reindex(P.BL).fillna(0).min() < 100:
            continue
        a = {b: ev.acc(b, k, ff, [e], 200)[0] for b in P.BL}
        r = P.report(T)
        rows.append(dict(k=k, rule=nm, **{b: a[b][0] * 100 for b in P.BL}, avg=np.mean([a[b][0] for b in P.BL]) * 100, mdd=min(a[b][1] for b in P.BL) * 100, lo10=np.mean([a[b][2] for b in P.BL]) * 100, n=r["n"], win=r["win"], cwin=r["cwin"], y=r["y"], d=r["d"], lo=r["lo"],
                         allb=min(r["byb"].values()) > 0, worst=T.y.min() * 100, big=(T.y < -.3).mean() * 100, hold=r["hold"]))
D = pd.DataFrame(rows)
D.to_csv(os.path.join(Q.HERE, "results", "final.csv"), index=False, encoding="utf-8-sig")
pd.set_option("display.width", 300, "display.max_columns", 40, "display.max_rows", 300, "display.unicode.east_asian_width", True)
print(D[D.k != "ANY"].groupby("rule")[["甲", "乙", "丙", "avg", "mdd", "win", "cwin", "y", "d", "worst", "big"]].mean().loc[list(RU)].round(1).to_string(), "\n", D[D.k != "ANY"].groupby("rule").size().to_dict())
print(D.pivot(index="k", columns="rule", values="avg")[list(RU)].reindex(Q.SG).round(1).to_string())
x = D[D.rule == "近高5%＋停損15%＋60天"].drop(columns="rule").round(1).sort_values("avg", ascending=False)
print(x.to_string(index=False))
x = D[D.rule == "近高5%＋不停損＋60天"].drop(columns="rule").round(1).sort_values("avg", ascending=False)
print(x.to_string(index=False))
