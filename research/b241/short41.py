"""B241 做空、出場訊號（規則見 PLAN.md）：①看到訊號之後 20／60 天是不是真的比較弱 ②放空會不會賺。python short41.py"""
import itertools
import json
import os
import sys
import time

import run41 as Q
import numpy as np
import pandas as pd
import port as PT
import stk as K
from numba import njit, prange

import explore as XP
from run_fut import bh, boot

SG = ["S1_SHORT", "S_RS_WEAK", "S_DBREAK", "S_W60_BREAK", "S_MA_ALLDOWN", "S_DANGER", "S_KDJ_HIGH", "S_KDJ_DIV"]
CH = ["S_SHORT_EBB", "S_TRUST_DUMP"]
EX = {f"停損{a}%、{n}": (a / 100, tr, cap) for a in (8, 15) for n, tr, cap in (("10天", 9, 10), ("20天", 9, 20), ("60天", 9, 60), ("反彈15%回補", .15, 120))}
FS = [(), ("大盤在季線下",), ("離高點20%以上",), ("大盤在季線下", "離高點20%以上")]
BL = ["甲", "乙", "丙"]


@njit(parallel=True, cache=True)
def run_short(O, H, C, lup, ldn, need, stp, trail, cap):
    """隔天開盤空；盤中漲到停損價回補；收盤從最低收盤反彈 trail 或抱滿 → 隔天開盤回補；開盤漲停補不到就等下一天"""
    T, S = C.shape
    R, Xt = np.full((T, S), np.nan), np.zeros((T, S), np.int32)
    for s in prange(S):
        for t in range(T - 1):
            e = t + 1
            if not need[t, s] or not np.isfinite(C[e, s]) or ldn[e, s]:
                continue
            p, k, pend, out, last, x, lw = O[e, s], 0, False, np.nan, np.nan, e, 1e18
            for j in range(e, T):
                if not np.isfinite(C[j, s]):
                    continue
                k += 1
                last, x = C[j, s], j
                if pend or k > cap:
                    pend = True
                    if not lup[j, s]:
                        out = O[j, s]
                        break
                    continue
                if H[j, s] >= p * (1 + stp):
                    if lup[j, s] and j > e:
                        pend = True
                        continue
                    out = p * (1 + stp) if j == e or O[j, s] < p * (1 + stp) else O[j, s]
                    break
                lw = min(lw, C[j, s])
                if C[j, s] >= lw * (1 + trail):
                    pend = True
            if not np.isfinite(out):
                out = last
            R[t, s] = (p * (1 - K.SELL) - out * (1 + K.BUY)) / p - .001
            Xt[t, s] = x
    return R, Xt


def main():
    t0 = time.time()
    D, rows, ref = {}, [], []
    for base in ("exam", "seen"):
        Z, O, H, L, C, F, lup, ldn = PT.data(base)
        pool, sd = Z["pool"], Z["sd"]
        N = np.load(os.path.join(Q.DD, f"sig_{base}.npz"))
        sig = {k: N[k] & pool for k in SG}
        if base == "seen":
            q = np.load(os.path.join(Q.DD, "sig_chip.npz"))
            sig.update({k: q[k] & pool for k in CH})
        need = np.logical_or.reduce(list(sig.values()))
        h = pd.DataFrame(H).ffill().rolling(250, min_periods=120).max().to_numpy()
        with np.errstate(invalid="ignore"):
            fl = {"大盤在季線下": Z["F_大盤在季線下"], "離高點20%以上": C < h * .8}
        raw = {}
        for n in (20, 60):                                                         # 出場參考：不停損抱 n 天
            R, X = PT.run(O, H, L, C, C, lup, ldn, pool, 9, 1e9, 9, False, n)
            raw[n] = (R, X, *Q.ctl(R.astype(np.float32), pool, sd, need, 20, 77))
        sh = {}
        for e, a in EX.items():
            R, X = run_short(O, H, C, lup, ldn, pool, *a)
            sh[e] = (R, X, *Q.ctl(R.astype(np.float32), pool, sd, need, 20, 78))
        ym = np.array([int(x[:6]) for x in Z["dates"]])
        for b, lo, hi in Q.blocks(base, Z["dates"]):
            for k, m in sig.items():
                for n, (R, X, A, W) in raw.items():
                    t, s = np.where(XP.pick(m, R, X, lo, hi) & np.isfinite(A))
                    ref.append(pd.DataFrame(dict(k=k, n=n, b=b, ym=ym[t], y=R[t, s], c=A[t, s].astype(float), w=W[t, s])))
                for f in FS:
                    q = m
                    for x in f:
                        q = q & fl[x]
                    for e, (R, X, A, W) in sh.items():
                        t, s = np.where(XP.pick(q, R, X, lo, hi) & np.isfinite(A))
                        rows.append(pd.DataFrame(dict(k=k, f="＋".join(f), e=e, b=b, ym=ym[t], y=R[t, s], c=A[t, s].astype(float), w=W[t, s])))
        print(base, round(time.time() - t0), flush=True)
    ref, T = pd.concat(ref), pd.concat(rows)
    out = {"ref": [], "short": []}
    for (k, n), g in ref.groupby(["k", "n"]):
        m, l, h, p = boot((g.y - g.c).to_numpy(), g.ym.to_numpy())
        bb = (g.y - g.c).groupby(g.b).mean() * 100
        out["ref"].append(dict(k=k, n=int(n), cnt=len(g), y=g.y.mean() * 100, c=g.c.mean() * 100, up=(g.y > 0).mean() * 100, cup=g.w.mean() * 100, d=m * 100, lo=l * 100, hi=h * 100, p=p, byb=bb.round(2).to_dict(), chip=k in CH))
    q = bh(np.array([r["p"] for r in out["ref"]]))
    for r, x in zip(out["ref"], q):
        r["q"], r["ok"] = float(x), bool(r["hi"] < 0 and x < .05 and max(r["byb"].values()) < 0 and not r["chip"])
    S = T.assign(d=T.y - T.c).groupby(["k", "f", "e", "b"]).agg(n=("y", "size"), y=("y", "mean"), d=("d", "mean"), win=("y", lambda v: (v > 0).mean())).reset_index()
    for k in SG:
        oos = {}
        for b in BL:
            tr = [x for x in BL if x != b]
            g = S[(S.k == k) & S.b.isin(tr) & (S.n >= 100) & (S.d > 0)]
            a = g.groupby(["f", "e"]).agg(y=("y", "mean"), nb=("b", "size")).query("nb == 2").sort_values("y", ascending=False)
            if not len(a) or a.y.iloc[0] <= 0:
                oos[b] = None                                                      # 訓練段連賺都沒有 → 空手
                continue
            f, e = a.index[0]
            z = S[(S.k == k) & (S.f == f) & (S.e == e) & (S.b == b)].iloc[0]
            oos[b] = dict(f=f, e=e, train=a.y.iloc[0] * 100, n=int(z.n), y=z.y * 100, d=z.d * 100, win=z.win * 100)
        al = S[S.k == k].groupby(["f", "e"]).agg(y=("y", "mean"), mn=("y", "min"), n=("n", "sum")).sort_values("y", ascending=False)
        out["short"].append(dict(k=k, oos=oos, best=dict(f=al.index[0][0], e=al.index[0][1], y=al.y.iloc[0] * 100, worst=al.mn.iloc[0] * 100, n=int(al.n.iloc[0])), npos=int((al.mn > 0).sum()), total=len(al)))
    json.dump(out, open(os.path.join(Q.HERE, "results", "short.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)
    pd.set_option("display.width", 250, "display.max_columns", 40, "display.unicode.east_asian_width", True)
    print(pd.DataFrame(out["ref"]).drop(columns=["p"]).round(2).to_string(index=False))
    for r in out["short"]:
        print(r["k"], "三段都賺的做法", r["npos"], "/", r["total"], "最好", r["best"], "\n   輪流驗", {b: (x and (x["f"], x["e"], x["n"], round(x["y"], 2), round(x["d"], 2))) for b, x in r["oos"].items()})
    print(round(time.time() - t0), "秒")


if __name__ == "__main__":
    main()
