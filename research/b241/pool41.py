"""B241 補充二：所有策略合起來挑一條共用做法（輪流驗）＋各賣法、各條件的平均。python pool41.py"""
import json
import os

import numpy as np
import pandas as pd

import run41 as Q
from pick41 import BL, Eval

G = pd.concat([pd.read_pickle(os.path.join(Q.DD, f"grid_{b}.pkl")) for b in ("exam", "seen")])
G = G[~G.k.isin(["ANY", "S1_10", "S1_20"]) & (G.n >= 100)]                                     # S1 只算一次，不然會重複計算
nb = G.groupby(["k", "f", "e"]).b.transform("size")
G = G[nb == 3]
P = G.groupby(["f", "e", "b"]).agg(m=("k", "size"), c=("cagr", "mean"), d=("d", "mean"), mdd=("mdd", "mean")).unstack("b")
P = P[P.m["甲"] >= 12]
print("可以比的組合", len(P))
C, D, M = P.c, P.d, P.mdd
ev = Eval()
ks = [k for k in Q.SG if k not in ("ANY", "S1_10", "S1_20")]
out = {"oos": {}}


def mean_acc(b, f, e, keep):
    ff = tuple(f.split("＋")) if f else ()
    r = [ev.acc(b, k, ff, [e], 100)[0] for k in keep]
    return float(np.mean([x[0] for x in r])), float(np.mean([x[1] for x in r])), {k: round(x[0] * 100, 1) for k, x in zip(keep, r)}


CF, CE = "離高點10%內", "停損15%、60天"
for b in BL + ["全部"]:
    tr = [x for x in BL if x != b]
    q = (D[tr].min(axis=1) > 0) & (M[tr].min(axis=1) >= -.45)
    a = C[tr].mean(axis=1)[q].sort_values(ascending=False)
    f, e = a.index[0]
    if b == "全部":
        out["final"] = dict(f=f, e=e, byb={x: round(C.loc[(f, e), x] * 100, 1) for x in BL}, mdd={x: round(M.loc[(f, e), x] * 100, 1) for x in BL}, top=[(*i, round(v * 100, 1), *[round(C.loc[i, x] * 100, 1) for x in BL]) for i, v in a.head(12).items()])
        print("三段一起挑", out["final"])
        break
    keep = sorted(set(G[(G.f == f) & (G.e == e)].k) & set(G[(G.f == CF) & (G.e == CE)].k))
    x, y = mean_acc(b, f, e, keep), mean_acc(b, CF, CE, keep)
    z = mean_acc(b, "", "停損8%、停利25%", keep)
    any_ = ev.acc(b, "ANY", tuple(f.split("＋")) if f else (), [e], 200)[0]
    out["oos"][b] = dict(f=f, e=e, n=len(keep), cagr=x[0] * 100, mdd=x[1] * 100, common=y[0] * 100, common_mdd=y[1] * 100, site=z[0] * 100, site_mdd=z[1] * 100, any=any_[0] * 100, train=a.iloc[0] * 100)
    print(b, "用另外兩段挑到", f, "×", e, out["oos"][b])
near = G[G.f == CF].groupby(["e", "b"]).cagr.mean().unstack("b")[BL] * 100
near["平均"] = near.mean(axis=1)
print("\n近高 10% 內，各種賣法（所有策略平均年報酬）\n", near.sort_values("平均", ascending=False).round(1))
s60 = G[(G.e == CE) & ~G.f.str.contains("＋")]
base = s60[s60.f == ""].set_index(["k", "b"]).cagr
s60 = s60.assign(up=s60.cagr - base.reindex(pd.MultiIndex.from_frame(s60[["k", "b"]])).to_numpy())
f1 = s60.groupby(["f", "b"]).up.mean().unstack("b")[BL] * 100
f1["平均"], f1["幾個策略"] = f1.mean(axis=1), s60.groupby("f").k.nunique()
print("\n停損 15%／60 天，加一個條件比不加多賺幾個百分點（所有策略平均）\n", f1.sort_values("平均", ascending=False).round(1))
out["exits"] = {k: {c: round(v, 1) for c, v in r.items()} for k, r in near.to_dict("index").items()}
out["filters"] = {k: {c: round(v, 1) for c, v in r.items()} for k, r in f1.to_dict("index").items()}
json.dump(out, open(os.path.join(Q.HERE, "results", "pool.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
