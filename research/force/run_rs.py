"""B186 比大盤稍強／稍弱 選股回測（規則 research/force/PLAN-rsbt.md，跑之前 commit 2a80d59；選股＝rs_scan 網站同一份）
python research/force/run_rs.py [資料夾] → research/force/REPORT-rs.md、results/rs_summary.json、results/rs_trades.csv.gz
資料：data/rs_stocks.csv.gz（sid,date,o,h,l,c(還原),craw,v(張)）、data/rs_twii.csv（GitHub Actions 抓）"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
import rs_scan as RS  # noqa: E402

DATA = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "data")
RES = os.path.join(HERE, "results")
START = sys.argv[2] if len(sys.argv) > 2 else "20160101"
COST, HOLD, STEP, NCTRL, N_BOOT, HALF = 0.00585, 20, 5, 5, 2000, "20210101"
HS = (5, 10, 20)
RNG = np.random.default_rng(20261214)


def load():
    ix_df = pd.read_csv(os.path.join(DATA, "rs_twii.csv"), dtype={"date": str})
    ix = RS._prep(ix_df)
    d = pd.read_csv(os.path.join(DATA, "rs_stocks.csv.gz"), dtype={"sid": str, "date": str})
    st = {}
    for sid, g in d.groupby("sid"):
        if sid.startswith("00"):
            continue
        g = g.sort_values("date")
        a = {"ds": g.date.to_numpy(), "o": g.o.to_numpy(float), "h": g.h.to_numpy(float), "l": g.l.to_numpy(float),
             "c": g.c.to_numpy(float), "craw": g.craw.to_numpy(float), "v": g.v.to_numpy(float)}
        a["v20"] = pd.Series(a["v"]).rolling(20, min_periods=20).mean().to_numpy()
        st[sid] = a
    return ix, st


def betas(ix, st, dates):
    """每檔每個評估日的近 60 天 beta（對加權每天漲跌）"""
    ic = pd.Series(ix["c"], index=ix["dates"])
    rm = ic.pct_change()
    out = {}
    for sid, a in st.items():
        rs = pd.Series(a["c"], index=a["ds"]).pct_change().reindex(ic.index)
        cov = (rs * rm).rolling(60, min_periods=40).mean() - rs.rolling(60, min_periods=40).mean() * rm.rolling(60, min_periods=40).mean()
        var = rm.rolling(60, min_periods=40).var(ddof=0)
        out[sid] = (cov / var).reindex(dates).to_numpy()
    return out


def ret(a, k, side, h):
    """t（位置 k）收盤後選到 → k+1 開盤進、k+h 收盤出；扣成本"""
    if k + h >= len(a["c"]):
        return None
    e, x = a["o"][k + 1], a["c"][k + h]
    if not (np.isfinite(e) and np.isfinite(x) and e > 0):
        return None
    return float(side * (x - e) / e - COST)


def main():
    t0 = time.time()
    os.makedirs(RES, exist_ok=True)
    ix, st = load()
    evd = [d for d in ix["dates"] if d >= START][::STEP]
    bet = betas(ix, st, evd)
    print("loaded", len(st), "stocks", len(evd), "eval dates", f"{time.time() - t0:.0f}s", flush=True)
    rows, busy = [], {}
    n_elig = []
    for j, d in enumerate(evd):
        legs = RS.index_legs(ix, d)
        if len(legs) < RS.N_LEGS:
            continue
        pool, picks = [], []
        for sid, a in st.items():
            k = int(np.searchsorted(a["ds"], d, side="right")) - 1
            if k < 120 or a["ds"][k] != d or k + 1 >= len(a["ds"]):
                continue
            if not (a["craw"][k] >= 10 and a["v20"][k] >= 500):
                continue
            cmp = RS.compare_arr(a["ds"][:k + 1], a["h"][:k + 1], a["l"][:k + 1], a["c"][:k + 1], legs)
            if cmp is None or cmp["split"]:
                continue
            b = bet[sid][j]
            if np.isfinite(b):
                pool.append((sid, k, b))
            cls = RS.classify(cmp)
            if cls:
                cr = RS.corr_arr(ix, a["ds"][:k + 1], a["c"][:k + 1])
                if cr is not None and cr >= RS.MIN_CORR and np.isfinite(b):
                    picks.append((sid, k, b, cls, cmp["excess"], cr))
        n_elig.append(len(pool))
        if not pool:
            continue
        bs = np.array([p[2] for p in pool])
        qs = np.quantile(bs, [0.2, 0.4, 0.6, 0.8])
        grp = np.searchsorted(qs, bs)
        for sid, k, b, cls, ex, cr in picks:
            if busy.get(sid, "") >= d:
                continue
            a = st[sid]
            side = 1 if cls == "strong" else -1
            r = {h: ret(a, k, side, h) for h in HS}
            if r[HOLD] is None:
                continue
            busy[sid] = a["ds"][min(k + HOLD, len(a["ds"]) - 1)]
            g = int(np.searchsorted(qs, b))
            same = [p for p, gg in zip(pool, grp) if gg == g and p[0] != sid]
            anyp = [p for p in pool if p[0] != sid]
            ctl = {}
            for tag, cand in (("beta", same), ("any", anyp)):
                pick = [cand[i] for i in RNG.choice(len(cand), size=min(NCTRL, len(cand)), replace=False)] if cand else []
                for h in HS:
                    v = [ret(st[c[0]], c[1], side, h) for c in pick]
                    v = [x for x in v if x is not None]
                    ctl[f"{tag}_{h}"] = float(np.mean(v)) if v else np.nan
            rows.append({"date": d, "sid": sid, "side": cls, "excess_legs": ex, "corr": cr, "beta": b,
                         **{f"r{h}": r[h] for h in HS}, **ctl})
        if j % 50 == 0:
            print(d, len(pool), "picks so far", len(rows), f"{time.time() - t0:.0f}s", flush=True)
    tr = pd.DataFrame(rows)
    tr.to_csv(os.path.join(RES, "rs_trades.csv.gz"), index=False, compression="gzip")
    res = analyze(tr)
    res["data"] = {"stocks": len(st), "eval_dates": len(evd), "first": evd[0], "last": evd[-1], "avg_pool": float(np.mean(n_elig)) if n_elig else 0}
    json.dump(res, open(os.path.join(RES, "rs_summary.json"), "w"), ensure_ascii=False, indent=1, default=float)
    report(res)
    print("done", f"{time.time() - t0:.0f}s")


def boot(diff, months):
    diff, months = np.asarray(diff, float), np.asarray(months)
    if len(diff) < 30:
        return None
    ug = np.unique(months)
    ii = {g: np.where(months == g)[0] for g in ug}
    vals = []
    for _ in range(N_BOOT):
        pk = RNG.choice(ug, size=len(ug), replace=True)
        a = np.concatenate([ii[g] for g in pk])
        vals.append(diff[a].mean())
    vals = np.array(vals)
    lo, hi = np.quantile(vals, [0.025, 0.975])
    return {"est": float(diff.mean()), "lo": float(lo), "hi": float(hi), "p": float(max(2 * min((vals <= 0).mean(), (vals >= 0).mean()), 1 / N_BOOT))}


def bh(pv):
    ks = [k for k, v in pv.items() if v is not None]
    ps = np.array([pv[k] for k in ks])
    if not len(ps):
        return {}
    order = np.argsort(ps)
    q, prev, m = np.empty(len(ps)), 1.0, len(ps)
    for rank, i in reversed(list(enumerate(order, 1))):
        prev = min(prev, ps[i] * m / rank)
        q[i] = prev
    return {k: float(q[j]) for j, k in enumerate(ks)}


def stat(t, h, ctl):
    t = t[np.isfinite(t[f"r{h}"]) & np.isfinite(t[f"{ctl}_{h}"])]
    if not len(t):
        return {"n": 0}, None
    diff = (t[f"r{h}"] - t[f"{ctl}_{h}"]).to_numpy()
    h1, h2 = t[t.date < HALF], t[t.date >= HALF]
    d1 = (h1[f"r{h}"] - h1[f"{ctl}_{h}"]).mean() if len(h1) else None
    d2 = (h2[f"r{h}"] - h2[f"{ctl}_{h}"]).mean() if len(h2) else None
    s = {"n": int(len(t)), "win": float((t[f"r{h}"] > 0).mean()), "beat": float((diff > 0).mean()), "avg": float(t[f"r{h}"].mean()),
         "ctl": float(t[f"{ctl}_{h}"].mean()), "d_h1": None if d1 is None else float(d1), "d_h2": None if d2 is None else float(d2),
         "n1": int(len(h1)), "n2": int(len(h2)),
         "by_year": {y: {"n": int(len(g)), "diff": float((g[f"r{h}"] - g[f"{ctl}_{h}"]).mean())} for y, g in t.groupby(t.date.str[:4])}}
    return s, boot(diff, t.date.str[:6].to_numpy())


def verdict(s, b, q):
    if not s.get("n") or s["n"] < 30 or not b:
        return "△"
    if b["hi"] < 0:
        return "✗"
    if b["est"] > 0 and b["lo"] > 0 and q is not None and q < 0.05 and s["avg"] > 0 and (s["d_h1"] or 0) > 0 and (s["d_h2"] or 0) > 0:
        return "✅"
    return "△"


def analyze(tr):
    res = {"plan": "research/force/PLAN-rsbt.md", "cost": COST, "tests": {}, "extra": {}}
    if not len(tr):
        return res
    pv, tmp = {}, {}
    for key, side in (("P1_strong", "strong"), ("P2_weak", "weak")):
        s, b = stat(tr[tr.side == side], HOLD, "beta")
        tmp[key], pv[key] = (s, b), (b["p"] if b else None)
    qs = bh(pv)
    for k, (s, b) in tmp.items():
        res["tests"][k] = {**s, "boot": b, "q": qs.get(k), "verdict": verdict(s, b, qs.get(k))}
    for side in ("strong", "weak"):
        for h in (5, 10):
            s, b = stat(tr[tr.side == side], h, "beta")
            res["extra"][f"{side}_{h}"] = {**s, "boot": b}
        s, b = stat(tr[tr.side == side], HOLD, "any")
        res["extra"][f"{side}_any"] = {**s, "boot": b}
    return res


def pct(v, nd=2):
    return "—" if v is None else f"{v * 100:+.{nd}f}%"


def row(name, s, b, q=None, vd=None):
    if not s.get("n"):
        return f"| {name} | 0 |" + " |" * 8
    ci = f"{pct(b['est'])}（{pct(b['lo'])}～{pct(b['hi'])}）" if b else "筆數太少"
    tail = f" | {'' if q is None else f'{q:.3f}'} | {vd} |" if vd is not None else " |"
    return (f"| {name} | {s['n']} | {s['win']:.0%} | {pct(s['avg'])} | {pct(s['ctl'])} | {ci} | {s['beat']:.0%} | {pct(s['d_h1'])}／{pct(s['d_h2'])}" + tail)


def report(res):
    dd = res.get("data", {})
    L = ["# 比大盤稍強／稍弱 選股回測報告（B186，程式產生）", "",
         f"股票 {dd.get('stocks')} 檔（上市櫃普通股、Yahoo 還原權息日 K）；評估日 {dd.get('first')}～{dd.get('last')} 每 5 個交易日一次（{dd.get('eval_dates')} 次），"
         f"平均每次股票池 {dd.get('avg_pool', 0):.0f} 檔。規則見 PLAN-rsbt.md、選股規則 PLAN-rs.md。",
         "報酬＝t+1 開盤進、抱 N 天收盤出，扣來回 0.585%；稍弱＝做空報酬。對照＝同一天、同一個波動組（beta 五分組）隨便挑 5 檔、同方向。", "",
         "## 主要檢定（抱 20 天）", "",
         "| 做法 | 筆數 | 賺錢的比例 | 每筆平均 | 對照平均 | 差（95% 區間） | 贏對照的比例 | 前／後半的差 | q | 判定 |", "|---|---|---|---|---|---|---|---|---|---|"]
    nm = {"P1_strong": "稍強做多", "P2_weak": "稍弱做空"}
    for k, t in res["tests"].items():
        L.append(row(nm[k], t, t["boot"], t["q"], t["verdict"]))
    L += ["", "## 非主要（只當線索）", "", "| 做法 | 筆數 | 賺錢的比例 | 每筆平均 | 對照平均 | 差（95% 區間） | 贏對照的比例 | 前／後半的差 |", "|---|---|---|---|---|---|---|---|"]
    for side, sn in (("strong", "稍強做多"), ("weak", "稍弱做空")):
        for h in (5, 10):
            t = res["extra"][f"{side}_{h}"]
            L.append(row(f"{sn}・抱 {h} 天", t, t["boot"]))
        t = res["extra"][f"{side}_any"]
        L.append(row(f"{sn}・抱 20 天・對照不分波動", t, t["boot"]))
    for k, t in res["tests"].items():
        if t.get("by_year"):
            L += ["", f"### {nm[k]} 每年（差＝真 − 對照）", "", "| 年 | 筆數 | 差 |", "|---|---|---|"]
            L += [f"| {y} | {v['n']} | {pct(v['diff'])} |" for y, v in t["by_year"].items()]
    open(os.path.join(HERE, "REPORT-rs.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
