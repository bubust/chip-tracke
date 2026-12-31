"""把 B241 結果整理成網站讀的 results/site41.json（/api/b240/exam 的 b241 欄位）。python make_site41.py"""
import json
import os

import numpy as np
import pandas as pd

import run41 as Q
from pick41 import BL, report

RES = os.path.join(Q.HERE, "results")
REC = "近高5%＋停損15%＋回落15%走"
NM = {"原本 −8%/+25%": "什麼都不加，停損 8%、停利 25%（網站原本）", "近高10%＋停損15%＋60天": "離高點 10% 內，停損 15%、抱 60 天", "近高5%＋停損15%＋60天": "離高點 5% 內，停損 15%、抱 60 天", REC: "離高點 5% 內，停損 15%、從最高回落 15% 走",
      "近高5%＋不停損＋60天": "離高點 5% 內，不停損、抱 60 天"}
TR = {"甲": 2.0, "乙": 19.1, "丙": 26.4}                                             # 加權含息，每段一年（證交所報酬指數）
r1 = lambda v, n=1: None if v is None or not np.isfinite(v) else round(float(v), n)


def chip():
    """籌碼兩個：只有 2021-10～2026-10，對半看"""
    import explore as XP
    B, _, F, M = Q.load("seen")
    R, X, A = (np.asarray(m) for m in M)
    N, W = np.load(os.path.join(Q.DD, "sig_chip.npz")), np.load(os.path.join(Q.DD, "W_seen.npy"), mmap_mode="r")
    d, i, out = B["dates"], Q.EN.index("停損15%、回落15%走"), {}
    lo, mid, hi = (int(np.searchsorted(d, x)) for x in ("20211001", "20240401", "20261020"))
    for k in ("S_TRUST5", "S_SHORT_UP"):
        m = N[k] & B["pool"] & F["離高點5%內"]
        t, s = np.where(XP.pick(m, R[i], X[i], lo, hi) & np.isfinite(A[i]))
        r = report(pd.DataFrame(dict(b=np.where(t < mid, "前", "後"), ym=[int(x[:6]) for x in d[t]], y=R[i][t, s].astype(float), c=A[i][t, s].astype(float), w=W[i][t, s].astype(float), hold=X[i][t, s] - t)))
        g, dd = Q.accounts(*Q.csr(m), R, X, B["O"], B["F"], np.array([i]), lo, hi, Q.years(d, lo, hi), 200, 10)
        out[k] = dict(ok=False, short=True, n=r["n"], win=r1(r["win"]), cwin=r1(r["cwin"]), y=r1(r["y"]), c=r1(r["c"]), d=r1(r["d"], 2), lo=r1(r["lo"], 2), good=bool(r["lo"] > 0 and min(r["byb"].values()) > 0), cagr=r1(np.median(g) * 100), mdd=r1(np.median(dd) * 100), hold=r1(r["hold"], 0))
    return out


def trust(best, rules, ex):
    """補充三：投信兩個用沒看過的 2012-05～2021-07 考過了 → 跟 2021-10 以後的合起來寫（trust41.py）"""
    J, seen = json.load(open(os.path.join(RES, "trust.json"), encoding="utf-8")), best["S_TRUST5"]
    a, w = J["S_TRUST5"], J["S_TRUST_DUMP"]
    tr = json.load(open(os.path.join(Q.HERE, "..", "b240", "results", "taiex_tr.json")))
    first = ((tr["20151231"] / tr["20120502"]) ** (365.25 / (pd.Timestamp("20151231") - pd.Timestamp("20120502")).days) - 1) * 100
    mk = [r1(first), TR["乙"], TR["丙"]]
    by = [a["acc"]["2012～2015"][0], a["acc"]["2016～2021"][0], seen["cagr"]]
    n, mix = a["n"] + seen["n"], lambda k: (a[k] * a["n"] + seen[k] * seen["n"]) / (a["n"] + seen["n"])
    mdd = min(a["acc"]["全段"][1], seen["mdd"])
    best["S_TRUST5"] = dict(ok=bool(a["ok"] and seen["good"] and min(by) > 0), n=n, win=r1(mix("win")), cwin=r1(mix("cwin")), y=r1(mix("y")), c=r1(mix("c")), d=r1(mix("d"), 2), lo=r1(min(a["lo"], seen["lo"]), 2), cagr=r1(np.mean(by)), mdd=r1(mdd), by=by, hold=r1(mix("hold"), 0))
    rules["S_TRUST5"] = [dict(name=NM[REC], rec=True, by=by, avg=r1(np.mean(by)), mdd=r1(mdd, 0), win=r1(mix("win"), 0), cwin=r1(mix("cwin"), 0), y=r1(mix("y")), n=n)]
    e = ex["S_TRUST_DUMP"]
    m, two = w["n"] + e["n"], lambda k: (w[k] * w["n"] + e[k] * e["n"]) / (w["n"] + e["n"])
    ex["S_TRUST_DUMP"] = dict(e, d=r1(two("d")), y=r1(two("y")), c=r1(two("c")), n=m, v=e["v"] if e["v"] == w["v"] else "no", years=14)
    return {"S_TRUST5": dict(since="2012", period=["2012～2015", "2016～2021", "2021～2026"], tr=mk, tra=r1(np.mean(mk)))}


def main():
    D = pd.read_csv(os.path.join(RES, "final.csv"), encoding="utf-8-sig")
    D["k"] = D.k.replace({"S1_10": "S1"})                                            # 網站的 S1 現在設 10 天不破前低
    best, rules = {}, {}
    for k, g in D[~D.k.isin(["S1_20", "S1_60"])].groupby("k"):
        g = g.set_index("rule")
        rules[k] = [dict(name=NM[x], rec=x == REC, by=[r1(g.loc[x, b]) for b in BL], avg=r1(g.loc[x, "avg"]), mdd=r1(g.loc[x, "mdd"], 0), win=r1(g.loc[x, "win"], 0), cwin=r1(g.loc[x, "cwin"], 0), y=r1(g.loc[x, "y"]), n=int(g.loc[x, "n"])) for x in NM if x in g.index]
        if REC in g.index:
            z = g.loc[REC]
            best[k] = dict(ok=bool(z.lo > 0 and z.allb and z.avg > 0 and z.n >= 300), n=int(z.n), win=r1(z.win), cwin=r1(z.cwin), y=r1(z.y), c=r1(z.y - z.d), d=r1(z.d, 2), lo=r1(z.lo, 2), cagr=r1(z.avg), mdd=r1(z.mdd), by=[r1(z[b]) for b in BL], hold=r1(z.hold, 0))
    fail = {}
    for r in json.load(open(os.path.join(RES, "long.json"), encoding="utf-8")):
        if r["k"] in best or r["k"].startswith("S1_"):
            continue
        s = r["oos_stat"] or {}
        fail["S_BIAS2" if r["k"] == "BIAS_OK" else r["k"]] = dict(cagr=r1(np.mean([r["oos"][b]["cagr"] for b in BL]) * 100), by=[r1(r["oos"][b]["cagr"] * 100) for b in BL], d=r1(s.get("d", np.nan), 2), lo=r1(s.get("lo", np.nan), 2), mdd=r1(min(r["oos"][b]["mdd"] for b in BL) * 100, 0))
    J = json.load(open(os.path.join(RES, "short.json"), encoding="utf-8"))
    ex, sh = {}, {r["k"]: r["npos"] for r in J["short"]}
    for r in J["ref"]:
        if r["n"] == 60:
            ex[r["k"]] = dict(d=r1(r["d"]), y=r1(r["y"]), c=r1(r["c"]), n=r["cnt"], v="ok" if r["ok"] else "bad" if r["lo"] > 0 and min(r["byb"].values()) > 0 else "no", years=5 if r["chip"] else 15, short0=sh.get(r["k"]) == 0)
    best.update(chip())
    own = trust(best, rules, ex)
    out = dict(own=own, rule=dict(near=5, buy="離一年高點 5% 以內才買", sell="跌 15% 停損；賺的抱著，從最高收盤回落 15% 再賣"), period=["2011～2015", "2016～2021", "2021～2026"], tr=[TR[b] for b in BL], tra=r1(np.mean(list(TR.values()))), best=best, rules=rules, fail=fail, exit=ex, none=["S_BIGHOLD", "S_WARRANT_TOP", "S_MAINT_LOW", "S_GAP_UP", "S_GAP_DN"],
               note={"S1": "「幾天內不破前低」設 10、20、60 天結果差不多，10 天選到的股票比較多，維持 10 天就好。", "S5": "這招另一種做法更好：加權季線往上＋近 120 天漲幅前 20% 才買、抱滿 60 天（換年份驗一年 +15.3%）。", "S_TRUST5": "投信買賣超 2012 年 5 月才有資料。",
                     "S2": "加「外資連買 3 天＋投信連買 2 天」，拿沒看過的 2012～2021 年考也有過；但加分的是外資投信一起買，不是 W 底本身。", "S_FBD": "⚠ 12/31 改了定義（4 天內才跌破又站回的才算），這裡的回測數字是舊定義，還沒重考。加「外資、投信買超」沒有比較好（拿沒看過的 2012～2021 年考過）。"})
    json.dump(out, open(os.path.join(RES, "site41.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), default=float)
    print("✅", [k for k, v in best.items() if v["ok"]], "\n沒過", fail, "\n籌碼", {k: out["best"][k] for k in ("S_TRUST5", "S_SHORT_UP")}, "\n出場", {k: (v["v"], v["d"]) for k, v in ex.items()})


if __name__ == "__main__":
    main()
