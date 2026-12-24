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
ACC = {"S1": "S1", "S2": "S2", "S_BIAS": "負乖離", "S_STRONG": "強勢股"}                                   # 帳戶模擬裡的名字（沒加近高）
ACN = {"S1": "S1＋近高", "S2": "S2＋近高", "S10": "S10＋近高", "S_RSI_HOT": "RSI鈍化＋近高", "S_FBD": "假跌破＋近高", "ANY": "離高點10%內（隨便買）"}
EXP = {v: k for k, v in {"甲 −8%/+25%": EX["甲"], "乙 −15%/+25%/60天": EX["乙"], "丙 60天": EX["丙"], "跌破10日線": EX["丁"], "戊 −15%/60天": EX2["戊 −15%/60天"], "回落20%走": EX2["回落20%走"]}.items()}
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
    k, _, e = "負乖離＋止跌確認×乙".partition("×")                              # 第一組就登記的加條件版，跟負乖離放在一起
    S["S_BIAS"].append(dict(next(x for x in other if x["name"] == k + "×" + e), need="有止跌確認（長下影線不破低，或向上跳空）"))
    for r in load("opt2", base):
        a = r["name"].replace("＋近高", "")
        S.setdefault(KEY[a], []).append(row(r, 1, EX2[r["exit"]], near=a != r["name"] or a.startswith("離")) | dict(vs=round(r["vs_near"], 2), vlo=round(r["vs_lo"], 2), vhi=round(r["vs_hi"], 2)))
    teach = [dict(name=r["name"], **row(r, 1, EX2[r["exit"]])) for r in load("opt3", base) + load("opt3", base + "_inst")]
    pt = pd.read_csv(os.path.join(K.HERE, "results", f"port_{base}.csv"), encoding="utf-8-sig")
    port = [dict(sig=r.sig, ex=r.ex, cagr=round(r.cagr, 1), mdd=round(r.mdd, 1)) for r in pt.itertuples()]
    ac = {(x["sig"], x["ex"]): x for x in port}
    warn = []
    for k, xs in S.items():
        for x in xs:
            nm = ACN.get(k) if x["near"] else "負乖離＋止跌確認" if x.get("need") else ACC.get(k)
            a = ac.get((nm, EXP[x["ex"]]))
            if a:
                x["cagr"], x["mdd"] = a["cagr"], a["mdd"]
        ok = [x for x in xs if x["ok"]]
        if ok and all(x.get("cagr") is not None and x["cagr"] <= 0 for x in ok):      # 單筆有過、照做帳戶卻沒賺 → 不放進 ✅
            warn.append(k)
    dates = [str(d) for d in M.K.np.load(os.path.join(K.HERE, "data", f"{base}_prep.npz"))["dates"]]
    ix = M.index(base, dates).to_numpy()
    lo, hi = PERIOD(dates, base)
    tx = perf(ix[lo:hi + 1] / ix[lo], (dates[lo], dates[hi]))
    tr = json.load(open(os.path.join(K.HERE, "results", "taiex_tr.json")))
    yrs = (pd.Timestamp(dates[hi]) - pd.Timestamp(dates[lo])).days / 365.25
    d0, d1 = max(x for x in tr if x <= dates[lo]), max(x for x in tr if x <= dates[hi])
    note = {"S1": "考的是「60 天內不破前低」。如果 ⚙️ 設成 10 天，股票會多很多、一樣有過，但照做一年約 +7%（60 天版約 +14%）。"} if base == "exam" else {}     # audit/s1_days.py
    out = dict(base=base, warn=warn, note=note, tr=round(((tr[d1] / tr[d0]) ** (1 / yrs) - 1) * 100, 1), period=f"{dates[lo if base == 'seen' else 0][:4]}-{dates[lo if base == 'seen' else 0][4:6]}～{dates[hi][:4]}-{dates[hi][4:6]}", strategies=S, other=other, teach=teach, port=port, taiex=dict(cagr=round(tx[0], 1), mdd=round(tx[1], 1)))
    json.dump(out, open(os.path.join(K.HERE, "results", "site.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(out["period"], out["taiex"], "含息", out["tr"], "照做沒賺", warn, {k: [x["ok"] for x in v] for k, v in S.items()}, len(other), len(teach), len(port))


def PERIOD(dates, base):
    import numpy as np
    return (np.searchsorted(dates, "20211001"), np.searchsorted(dates, "20261020")) if base == "seen" else (250, len(dates) - 2)


if __name__ == "__main__":
    main(sys.argv[1])
