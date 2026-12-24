"""把考試結果整理成網站讀的一個小檔 results/site.json。python make_site.py exam（seen 只給本機看排版）"""
import json
import os
import sys

import pandas as pd

import run_stk as M
import stk as K
from port import perf

EX = {"甲": "停損 8%、停利 25%", "乙": "停損 15%、停利 25%、最多 60 天", "丙": "不設停損，抱 60 天", "丁": "停損 8%、跌破 10 日線走"}
EX2 = {"戊 −15%/60天": "停損 15%、最多 60 天", "回落20%走": "停損 15%、從最高回落 20% 走", "跌破月線": "停損 15%、跌破月線走"}
KEY = {"離高點10%內，隨便買": "ANY", "S1": "S1", "S2": "S2", "S10": "S10", "RSI鈍化": "S_RSI_HOT", "假跌破": "S_FBD"}


def load(nm, base):
    f = os.path.join(K.HERE, "results", f"{nm}_{base}.json")
    return json.load(open(f, encoding="utf-8")) if os.path.exists(f) else []


def row(r, k, ex, near=False):
    """k：報酬欄位要乘多少才是 %"""
    return dict(ex=ex, near=near, n=int(r["n"]), win=round(r["win"] * (100 if k == 100 else 1), 1), cwin=round(r["cwin"] * (100 if k == 100 else 1), 1), y=round(r["y"] * k, 2),
                c=round((r["y"] - r["d"]) * k, 2), d=round(r["d"] * k, 2), lo=round(r["lo"] * k, 2), hi=round(r["hi"] * k, 2), h1=round(r["h1"] * k, 2), h2=round(r["h2"] * k, 2), hold=round(r["hold"]), ok=bool(r["ok"]))


def main(base):
    S, other = {}, []
    for r in load("stk", base):
        if not r.get("main"):
            continue
        a, _, e = r["name"].partition("×")
        if a.startswith("S") and e in EX:
            S.setdefault(a, []).append(row(r, 100, EX[e]))
        else:
            other.append(dict(name=r["name"], **row(r, 100, EX.get(e, "他自己的出場"))))
    for r in load("opt2", base):
        a = r["name"].replace("＋近高", "")
        S.setdefault(KEY[a], []).append(row(r, 1, EX2[r["exit"]], near=a != r["name"] or a.startswith("離")) | dict(vs=round(r["vs_near"], 2), vlo=round(r["vs_lo"], 2), vhi=round(r["vs_hi"], 2)))
    teach = [dict(name=r["name"], **row(r, 1, EX2[r["exit"]])) for r in load("opt3", base) + load("opt3", base + "_inst")]
    pt = pd.read_csv(os.path.join(K.HERE, "results", f"port_{base}.csv"), encoding="utf-8-sig")
    port = [dict(sig=r.sig, ex=r.ex, cagr=round(r.cagr, 1), mdd=round(r.mdd, 1)) for r in pt.itertuples()]
    dates = [str(d) for d in M.K.np.load(os.path.join(K.HERE, "data", f"{base}_prep.npz"))["dates"]]
    ix = M.index(base, dates).to_numpy()
    lo, hi = PERIOD(dates, base)
    tx = perf(ix[lo:hi + 1] / ix[lo], (dates[lo], dates[hi]))
    out = dict(base=base, period=f"{dates[lo][:4]}-{dates[lo][4:6]}～{dates[hi][:4]}-{dates[hi][4:6]}", strategies=S, other=other, teach=teach, port=port, taiex=dict(cagr=round(tx[0], 1), mdd=round(tx[1], 1)))
    json.dump(out, open(os.path.join(K.HERE, "results", "site.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(out["period"], out["taiex"], {k: [x["ok"] for x in v] for k, v in S.items()}, len(other), len(teach), len(port))


def PERIOD(dates, base):
    import numpy as np
    return (np.searchsorted(dates, "20211001"), np.searchsorted(dates, "20261020")) if base == "seen" else (250, len(dates) - 2)


if __name__ == "__main__":
    main(sys.argv[1])
