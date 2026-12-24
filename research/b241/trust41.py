"""B241 補充三：投信兩個策略用沒看過的 2012-05～2021-07 考一次。python chip41.py exam → python trust41.py"""
import json
import os
import sys

import numpy as np
import pandas as pd

import run41 as Q
import explore as XP
import port as PT
from pick41 import report
from run_fut import bh

NEAR, EXIT = "離高點5%內", "停損15%、回落15%走"


def main():
    B, _, F, M = Q.load("exam")
    R, X, A = (np.asarray(m) for m in M)
    N, W, d = np.load(os.path.join(Q.DD, "sig_chip_exam.npz")), np.load(os.path.join(Q.DD, "W_exam.npy"), mmap_mode="r"), B["dates"]
    at = lambda x: int(np.searchsorted(d, x))
    lo, mid, hi = at("20120502"), at("20160101"), at("20210729")
    inst = os.path.join(Q.HERE, "..", "b240", "data", "inst")
    miss = {m: [x for x in d[lo:hi + 1] if not os.path.exists(os.path.join(inst, f"{x}.{m}.csv.gz"))] for m in ("tw", "tp")}
    print("缺的交易日", {k: (len(v), v[:8]) for k, v in miss.items()}, "全部", hi - lo + 1)
    if max(map(len, miss.values())) > .02 * (hi - lo + 1):
        sys.exit("缺太多，不考")
    seg = lambda t: np.where(t < mid, "2012～2015", "2016～2021")
    i, pool = Q.EN.index(EXIT), B["pool"]
    m = N["S_TRUST5"] & pool & F[NEAR]
    t, s = np.where(XP.pick(m, R[i], X[i], lo, hi) & np.isfinite(A[i]))
    a = report(pd.DataFrame(dict(b=seg(t), ym=[int(x[:6]) for x in d[t]], y=R[i][t, s].astype(float), c=A[i][t, s].astype(float), w=W[i][t, s].astype(float), hold=X[i][t, s] - t)))
    acc = lambda q, x, y: [round(float(np.median(v)) * 100, 1) for v in Q.accounts(*Q.csr(q), R, X, B["O"], B["F"], np.array([i]), x, y, Q.years(d, x, y), 200, 10)]
    a["acc"] = {"全段": acc(m, lo, hi), "2012～2015": acc(m, lo, mid - 1), "2016～2021": acc(m, mid, hi)}
    a["acc_any"] = {"全段": acc(pool & F[NEAR], lo, hi), "2012～2015": acc(pool & F[NEAR], lo, mid - 1), "2016～2021": acc(pool & F[NEAR], mid, hi)}
    Z, O, H, L, C, _, lup, ldn = PT.data("exam")
    q = N["S_TRUST_DUMP"] & Z["pool"]
    r60, x60 = PT.run(O, H, L, C, C, lup, ldn, Z["pool"], 9, 1e9, 9, False, 60)
    a60, w60 = Q.ctl(r60.astype(np.float32), Z["pool"], Z["sd"], q, 20, 77)
    t, s = np.where(XP.pick(q, r60, x60, lo, hi) & np.isfinite(a60))
    b = report(pd.DataFrame(dict(b=seg(t), ym=[int(x[:6]) for x in d[t]], y=r60[t, s], c=a60[t, s].astype(float), w=w60[t, s].astype(float), hold=x60[t, s] - t)))
    for r, v in zip((a, b), bh(np.array([a["p"], b["p"]]))):
        r["q"] = float(v)
    a["ok"] = bool(a["n"] >= 300 and a["lo"] > 0 and a["q"] < .05 and min(a["byb"].values()) > 0 and a["y"] > 0 and a["acc"]["全段"][0] > 0)
    b["v"] = "ok" if b["hi"] < 0 and max(b["byb"].values()) < 0 else "bad" if b["lo"] > 0 and min(b["byb"].values()) > 0 else "no"
    json.dump({"S_TRUST5": a, "S_TRUST_DUMP": b, "miss": {k: len(v) for k, v in miss.items()}}, open(os.path.join(Q.HERE, "results", "trust.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)
    for k, r in (("投信連買", a), ("投信高檔連賣", b)):
        print(k, {x: round(v, 3) if isinstance(v, float) else v for x, v in r.items()})


if __name__ == "__main__":
    main()
