"""B186 第四版：回檔 0.3～0.9 倍（用戶 12/14：0.3 以下看盤整），出場同第二版（規則 research/force/PLAN-sig.md「第四版」，跑之前 commit 2e63bf2）
python research/force/run_sig4.py index            → results/sig4_index.json（本機；要 data/twii_d.csv、tx_d.csv）
python research/force/run_sig4.py stocks [資料夾] [起日] → results/sig4_stocks.json、sig4_stocks_trades.csv.gz（GitHub Actions）
python research/force/run_sig4.py report           → BH → REPORT-sig4.md、results/sig4_summary.json"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
import rs_scan as RS  # noqa: E402
import run_sig as S  # noqa: E402
import run_sig2 as S2  # noqa: E402
from wave import force as F  # noqa: E402

RES = S.RES
NCTRL = S.NCTRL
COST_IX, COST_ST = S.COST_IX, S.COST_ST
RNG = np.random.default_rng(20261217)
VARS = {"r30": (0.3, 0.9), "r30_50": (0.3, 0.5), "r50_90": (0.5, 0.9)}   # 回檔是前一段的幾倍（含下限、不含上限）；r30＝主要
VN = {"r30": "回檔 0.3～0.9 倍（主要）", "r30_50": "回檔 0.3～0.5 倍", "r50_90": "回檔 0.5～0.9 倍"}


def scan(x: dict, lo: float, hi: float) -> dict:
    o, h, l, c, v = x["o"], x["h"], x["l"], x["c"], x["v"]
    piv = F.pivots(h, l, c)
    out = {}
    for t in range(60, x["n"] - 1):
        st = F.setup_at(piv, h, l, t, lo=lo, hi=hi)
        if st:
            out[t] = (st, F.signals(o, h, l, c, v, t, st["s"]))
    return out


# ── 大盤 ───────────────────────────────────────────────────────────────────
def run_index():
    import run as R
    os.makedirs(RES, exist_ok=True)
    out = {"plan": "research/force/PLAN-sig.md（第四版）", "cost": COST_IX}
    for mk, fn in (("twii", "twii_d.csv"), ("tx", "tx_d.csv")):
        x = R.load(fn)
        o, h, l, c = x["o"], x["h"], x["l"], x["c"]
        th = F.theta(h, l, c)
        dates, n = x["dates"], x["n"]
        years = np.array([d[:4] for d in dates])
        out.setdefault("data", {})[mk] = {"first": dates[0], "last": dates[-1], "bars": int(n)}
        for var, (lo, hi) in VARS.items():
            cand = scan(x, lo, hi)
            for side in (-1, 1):
                so = F.hers_arr(o, h, l, c, -side)
                rows, busy = [], -1
                for t in sorted(cand):
                    st, sg = cand[t]
                    if t < busy or st["s"] != side or not R.hers(sg):
                        continue
                    r = S2.rb_exit(o, h, l, c, th, so, t, side, st["B"], "sig")
                    if r is None:
                        continue
                    e = float(o[t + 1])
                    va = S2.rb_exit(o, h, l, c, th, so, t, side, st["B"], "top", top=st["L"])
                    rows.append({"t": t, "date": dates[t], "s": side, "entry": e, "exit": r[0], "hold": r[1], "cap": r[2], "broke": r[4],
                                 "ratio": st["ratio"], "ret": S2.pr(side, e, r[0], COST_IX), "gross": S2.pr(side, e, r[0], 0), "pts": side * (r[0] - e),
                                 "a_px": va[0] if va else np.nan, "a_hold": va[1] if va else np.nan, "a_cap": va[2] if va else False})
                    busy = r[3] if r[3] > t else t + 1
                tr = pd.DataFrame(rows)
                key = f"{var}_{mk}_{'short' if side < 0 else 'long'}"
                if not len(tr):
                    out[key] = {"n": 0}
                    continue
                tr["year"], tr["month"] = tr.date.str[:4], tr.date.str[:7]
                tr["a_ret"] = np.where(tr.a_px.notna(), side * (tr.a_px - tr.entry) / tr.entry - COST_IX, np.nan)
                tr["a_pts"] = side * (tr.a_px - tr.entry)
                ctl = {k: [] for k in ("sig", "dur", "a_dur")}
                for _, r in tr.iterrows():
                    pool = np.where((years == r.year) & (np.arange(n) >= R.START) & (np.arange(n) < n - 2))[0]
                    for t0 in RNG.choice(pool, size=NCTRL, replace=True):
                        t0 = int(t0)
                        e = float(o[t0 + 1])
                        mo = dates[t0][:7]
                        v = S2.rb_exit(o, h, l, c, th, so, t0, side, float(l[t0] if side > 0 else h[t0]), "sig")
                        if v is not None:
                            ctl["sig"].append({"ret": S2.pr(side, e, v[0], COST_IX), "month": mo, "hold": v[1]})
                        dd = S.dur_exit(o, c, t0, int(r.hold), bool(r.cap))
                        if dd is not None:
                            ctl["dur"].append({"ret": S2.pr(side, e, dd, COST_IX), "month": mo})
                        if np.isfinite(r.a_px):
                            da = S.dur_exit(o, c, t0, int(r.a_hold), bool(r.a_cap))
                            if da is not None:
                                ctl["a_dur"].append({"ret": S2.pr(side, e, da, COST_IX), "month": mo})
                ctl = {k: pd.DataFrame(v) for k, v in ctl.items()}
                s = R.summ(tr)
                cs = ctl["sig"]
                c1, c2 = cs[cs.month < R.HALF[:7]], cs[cs.month >= R.HALF[:7]]
                s.update(S.hold_stats(tr), gross=float(tr.gross.mean()), rand=float(cs.ret.mean()), rand_hold=float(cs.hold.mean()),
                         n_broke=int(tr.broke.sum()), ratio_med=float(tr.ratio.median()),
                         d_h1=(s["h1"] - float(c1.ret.mean())) if s.get("h1") is not None and len(c1) else None,
                         d_h2=(s["h2"] - float(c2.ret.mean())) if s.get("h2") is not None and len(c2) else None,
                         by_year={y: {"n": int(len(g)), "avg": float(g.ret.mean()), "pts": float(g.pts.sum())} for y, g in tr.groupby("year")})
                b = R.boot(tr.ret.to_numpy(), cs.ret.to_numpy(), tr.month.to_numpy(), cs.month.to_numpy())
                u = tr[tr.a_ret.notna()].assign(ret=lambda d_: d_.a_ret, pts=lambda d_: d_.a_pts)
                sa = R.summ(u)
                ca = ctl["a_dur"]
                sa.update(rand=float(ca.ret.mean()) if len(ca) else None, hold_mean=float(u.a_hold.mean()) if len(u) else None,
                          hold_med=float(u.a_hold.median()) if len(u) else None, n_cap=int(u.a_cap.sum()) if len(u) else 0)
                ex = {"dur": {"rand": float(ctl["dur"].ret.mean()),
                              "boot": R.boot(tr.ret.to_numpy(), ctl["dur"].ret.to_numpy(), tr.month.to_numpy(), ctl["dur"].month.to_numpy())},
                      "a": {**sa, "boot": R.boot(u.ret.to_numpy(), ca.ret.to_numpy(), u.month.to_numpy(), ca.month.to_numpy()) if len(u) and len(ca) else None}}
                out[key] = {**s, "boot": b, "extra": ex}
                print(key, s["n"], f"avg {s['avg']:+.4%}", f"rand {s['rand']:+.4%}", f"hold {s['hold_med']}/{s['hold_mean']:.1f}", b, flush=True)
    json.dump(out, open(os.path.join(RES, "sig4_index.json"), "w"), ensure_ascii=False, indent=1, default=float)


# ── 個股 ───────────────────────────────────────────────────────────────────
def run_stocks(data, start):
    t0 = time.time()
    os.makedirs(RES, exist_ok=True)
    ix, st = S.load_stocks(data)
    for a in st.values():
        a["th"] = F.theta(a["h"], a["l"], a["c"])
    evd = [d for d in ix["dates"] if d >= start]
    bet = S.betas(ix, st, evd)
    print("loaded", len(st), "stocks", len(evd), "days", f"{time.time() - t0:.0f}s", flush=True)
    lmin, hmax = min(v[0] for v in VARS.values()), max(v[1] for v in VARS.values())
    rows, busy, n_pool = [], {v: {} for v in VARS}, []
    for j, d in enumerate(evd):
        legs = RS.index_legs(ix, d)
        if len(legs) < RS.N_LEGS:
            continue
        pool, cands = [], []
        for sid, a in st.items():
            k = int(np.searchsorted(a["ds"], d, side="right")) - 1
            if k < 120 or a["ds"][k] != d or k + 2 >= len(a["ds"]):
                continue
            if not (a["craw"][k] >= 10 and a["v20"][k] >= 500):
                continue
            b = bet[sid][j]
            if not np.isfinite(b):
                continue
            pool.append((sid, k, b))
            sl, ss = a["sig"][1][k], a["sig"][-1][k]
            if not (sl or ss):
                continue
            su = F.setup_at(a["piv"], a["h"], a["l"], k, lo=lmin, hi=hmax)     # 先用最寬的找，下面再分 0.3～0.5／0.5～0.9
            if su is None or not ((su["s"] > 0 and sl) or (su["s"] < 0 and ss)):
                continue
            cmp = RS.compare_arr(a["ds"][:k + 1], a["h"][:k + 1], a["l"][:k + 1], a["c"][:k + 1], legs)
            if cmp is None or cmp["split"]:
                continue
            cls = RS.classify(cmp)
            if not ((cls == "strong" and su["s"] > 0) or (cls == "weak" and su["s"] < 0)):
                continue
            cr = RS.corr_arr(ix, a["ds"][:k + 1], a["c"][:k + 1])
            if cr is None or cr < RS.MIN_CORR:
                continue
            cands.append((sid, k, b, cls, su["s"], su))
        n_pool.append(len(pool))
        if not pool or not cands:
            continue
        bs = np.array([p[2] for p in pool])
        qs = np.quantile(bs, [0.2, 0.4, 0.6, 0.8])
        grp = np.searchsorted(qs, bs)
        for sid, k, b, cls, side, su in cands:
            a = st[sid]
            var = [v for v, (lo, hi) in VARS.items() if lo <= su["ratio"] < hi and busy[v].get(sid, "") <= d]
            if not var:
                continue
            r = S2.st_one(a, k, side, su["B"])
            if r is None:
                continue
            ra = S2.st_one(a, k, side, su["B"], "top", top=su["L"])
            for v in var:
                busy[v][sid] = a["ds"][r["exit_k"]] if r["exit_k"] < len(a["ds"]) else "99999999"
            g = int(np.searchsorted(qs, b))
            same = [p for p, gg in zip(pool, grp) if gg == g and p[0] != sid]
            pick = [same[i] for i in RNG.choice(len(same), size=min(NCTRL, len(same)), replace=False)] if same else []
            cs, cd, cad = [], [], []
            for csid, ck, _ in pick:
                ca = st[csid]
                x = S2.st_one(ca, ck, side, float(ca["l"][ck] if side > 0 else ca["h"][ck]))
                if x is not None:
                    cs.append(x["net"])
                e = ca["o"][ck + 1]
                if not (np.isfinite(e) and e > 0):
                    continue
                dd = S.dur_exit(ca["o"], ca["c"], ck, r["hold"], r["cap"])
                if dd is not None and np.isfinite(dd):
                    cd.append(side * (dd - e) / e - COST_ST)
                if ra is not None:
                    da = S.dur_exit(ca["o"], ca["c"], ck, ra["hold"], ra["cap"])
                    if da is not None and np.isfinite(da):
                        cad.append(side * (da - e) / e - COST_ST)
            base = {"date": d, "sid": sid, "side": cls, "beta": b, "ratio": su["ratio"], **{x: r[x] for x in ("net", "gross", "hold", "cap", "broke")},
                    "ctl": float(np.mean(cs)) if cs else np.nan, "ctl_dur": float(np.mean(cd)) if cd else np.nan,
                    "a_net": ra["net"] if ra else np.nan, "a_hold": ra["hold"] if ra else np.nan, "a_ctl": float(np.mean(cad)) if cad else np.nan}
            for v in var:
                rows.append({"var": v, **base})
        if j % 100 == 0:
            print(d, "pool", len(pool), "cands", len(cands), "trades", len(rows), f"{time.time() - t0:.0f}s", flush=True)
    tr = pd.DataFrame(rows)
    tr.to_csv(os.path.join(RES, "sig4_stocks_trades.csv.gz"), index=False, compression="gzip")
    out = {"plan": "research/force/PLAN-sig.md（第四版）", "cost": COST_ST,
           "data": {"stocks": len(st), "days": len(evd), "first": evd[0], "last": evd[-1], "avg_pool": float(np.mean(n_pool)) if n_pool else 0}}
    for v in VARS:
        for side in ("strong", "weak"):
            t = tr[(tr["var"] == v) & (tr.side == side)] if len(tr) else tr
            out[f"{v}_{side}"] = st_stat(t)
    json.dump(out, open(os.path.join(RES, "sig4_stocks.json"), "w"), ensure_ascii=False, indent=1, default=float)
    print("done", f"{time.time() - t0:.0f}s")


def st_stat(t: pd.DataFrame) -> dict:
    if not len(t):
        return {"n": 0}
    out = {}
    for tag, rc, cc in (("main", "net", "ctl"), ("dur", "net", "ctl_dur"), ("a", "a_net", "a_ctl")):
        u = t[np.isfinite(t[rc]) & np.isfinite(t[cc])]
        diff = (u[rc] - u[cc]).to_numpy()
        h1, h2 = u[u.date < "20210101"], u[u.date >= "20210101"]
        out[tag] = {"n": int(len(u)), "win": float((u[rc] > 0).mean()) if len(u) else None, "avg": float(u[rc].mean()) if len(u) else None,
                    "ctl": float(u[cc].mean()) if len(u) else None, "beat": float((diff > 0).mean()) if len(u) else None,
                    "d_h1": float((h1[rc] - h1[cc]).mean()) if len(h1) else None, "d_h2": float((h2[rc] - h2[cc]).mean()) if len(h2) else None,
                    "boot": S.st_boot(diff, u.date.str[:6].to_numpy())}
    m = out["main"]
    u = t[np.isfinite(t.ctl)]
    m.update(gross=float(u.gross.mean()), **S.hold_stats(t), n_broke=int(t.broke.sum()), ratio_med=float(t.ratio.median()),
             by_year={y: {"n": int(len(g)), "diff": float((g.net - g.ctl).mean()), "avg": float(g.net.mean())} for y, g in u.groupby(u.date.str[:4])})
    out["a"]["hold_mean"] = float(t.a_hold.mean())
    return out


# ── 報告 ───────────────────────────────────────────────────────────────────
def report():
    ld = lambda f: json.load(open(os.path.join(RES, f))) if os.path.exists(os.path.join(RES, f)) else {}   # noqa: E731
    I, St = ld("sig4_index.json"), ld("sig4_stocks.json")
    tests = {"K1": ("加權做空", I.get("r30_twii_short")), "K2": ("加權做多", I.get("r30_twii_long")),
             "K3": ("股票稍強做多", (St.get("r30_strong") or {}).get("main")), "K4": ("股票稍弱做空", (St.get("r30_weak") or {}).get("main"))}
    qs = S.bh({k: (v[1]["boot"]["p"] if v[1] and v[1].get("boot") else None) for k, v in tests.items()})
    pct, ci = S.pct, S.ci
    summ = {"plan": "research/force/PLAN-sig.md（第四版）", "tests": {}}
    L = ["# 回檔 0.3～0.9 倍出訊號進場、反彈出一段以後出反向訊號才出場 回測報告（B186 第四版，程式產生）", "",
         "規則見 PLAN-sig.md「第四版」（跑之前 commit）。進場＝前一段是漲段、回檔是前一段的 0.3～0.9 倍（用戶：0.3 以下看盤整；0.9 以上＝力道相等＝盤整）、在回檔低點附近出現多方訊號"
         "（跳空、長紅、錘子線任一），隔天開盤買（股票再加：在比大盤稍強清單上）；出場＝收盤比進場後最低點高出一段（θ，跟著波動變）以後第一個空方訊號，隔天開盤賣。做空反過來。",
         "沒有停損、沒有固定天數、沒有固定 % 目標（防呆上限 60 天）。對照＝隨便進場（大盤：同一年隨便一天；股票：同一天、同波動組隨便一檔）、出場規則一樣，每筆配 5 筆。", ""]
    L += ["## 主要檢定（4 個一起 BH）", "",
          "| 代號 | 做法 | 筆數 | 賺錢的比例 | 每筆平均（扣成本） | 不扣成本 | 隨便進場 | 差（95% 區間） | 前／後半的差 | 抱幾天（中位數／平均） | 回檔幾倍（中位數） | q | 判定 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, (nm, t) in tests.items():
        if not t or not t.get("n"):
            L.append(f"| {k} | {nm} | （還沒跑） |" + " |" * 10)
            continue
        q = qs.get(k)
        rnd = t["rand"] if k in ("K1", "K2") else t["ctl"]
        vd = S.verdict(t["n"], t["boot"], t["avg"], t["d_h1"], t["d_h2"], q)
        pts = f"（{t['avg_pts']:+,.0f} 點、總 {t['sum_pts']:+,.0f} 點）" if "avg_pts" in t else ""
        L.append(f"| {k} | {nm} | {t['n']} | {t['win']:.0%} | {pct(t['avg'], 3)}{pts} | {pct(t['gross'], 3)} | {pct(rnd, 3)} | {ci(t['boot'])} "
                 f"| {pct(t['d_h1'])}／{pct(t['d_h2'])} | {t['hold_med']:.0f}／{t['hold_mean']:.1f} 天 | {t['ratio_med']:.2f} | {'' if q is None else f'{q:.3f}'} | {vd} |")
        summ["tests"][k] = {"name": nm, "q": q, "verdict": vd, "n": t["n"]}
    if I:
        L += ["", "## 大盤細節（非主要）", "",
              "| 做法 | 筆數 | 賺錢的比例 | 每筆平均 | 每筆點數 | 總點數 | 最大回落（點） | 對照 | 差（95% 區間） | 抱幾天（中位數／平均） |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for mk, mn in (("twii", "加權"), ("tx", "台指期")):
            for sd, sn in (("short", "做空"), ("long", "做多")):
                for var in VARS:
                    t = I.get(f"{var}_{mk}_{sd}")
                    if not t or not t.get("n"):
                        L.append(f"| {mn}{sn}・{VN[var]} | 0 |" + " |" * 8)
                        continue
                    L.append(f"| {mn}{sn}・{VN[var]} | {t['n']} | {t['win']:.0%} | {pct(t['avg'], 3)} | {t['avg_pts']:+,.0f} | {t['sum_pts']:+,.0f} | {t['mdd_pts']:,.0f} "
                             f"| {pct(t['rand'], 3)} | {ci(t['boot'])} | {t['hold_med']:.0f}／{t['hold_mean']:.1f} |")
                    if var == "r30":
                        d_ = t["extra"]["dur"]
                        L.append(f"| {mn}{sn}・回檔 0.3～0.9 倍・對照改成隨便進場抱一樣多天 | {t['n']} | | {pct(t['avg'], 3)} | | | | {pct(d_['rand'], 3)} | {ci(d_['boot'])} | |")
                        u = t["extra"]["a"]
                        if u.get("n"):
                            L.append(f"| {mn}{sn}・回檔 0.3～0.9 倍・過前高才看訊號（對照抱一樣多天） | {u['n']} | {u['win']:.0%} | {pct(u['avg'], 3)} | {u['avg_pts']:+,.0f} "
                                     f"| {u['sum_pts']:+,.0f} | {u['mdd_pts']:,.0f} | {pct(u['rand'], 3)} | {ci(u['boot'])} | {u['hold_med']:.0f}／{u['hold_mean']:.1f} |")
        L += ["", "### 加權每年（回檔 0.3～0.9 倍，扣成本）", "", "| 年 | 做空筆數 | 做空每筆 | 做空總點數 | 做多筆數 | 做多每筆 | 做多總點數 |", "|---|---|---|---|---|---|---|"]
        a_, b_ = I.get("r30_twii_short", {}).get("by_year", {}), I.get("r30_twii_long", {}).get("by_year", {})
        for y in sorted(set(a_) | set(b_)):
            a, b = a_.get(y, {}), b_.get(y, {})
            L.append(f"| {y} | {a.get('n', 0)} | {pct(a.get('avg'), 3)} | {a.get('pts', 0):+,.0f} | {b.get('n', 0)} | {pct(b.get('avg'), 3)} | {b.get('pts', 0):+,.0f} |")
    if St:
        dd = St["data"]
        L += ["", f"## 股票細節（非主要；{dd['stocks']} 檔、{dd['first']}～{dd['last']} 每天看、平均每天股票池 {dd['avg_pool']:.0f} 檔、扣來回 0.585%）", "",
              "| 做法 | 筆數 | 賺錢的比例 | 每筆平均（扣成本） | 對照 | 差（95% 區間） | 贏對照的比例 | 前／後半的差 |", "|---|---|---|---|---|---|---|---|"]
        tn = {"main": "", "dur": "・對照改成隨便進場抱一樣多天", "a": "・過前高才看訊號（對照抱一樣多天）"}
        for sd, sn in (("strong", "稍強做多"), ("weak", "稍弱做空")):
            for var in VARS:
                t = St.get(f"{var}_{sd}") or {}
                for tag in (("main", "dur", "a") if var == "r30" else ("main",)):
                    u = t.get(tag)
                    if not u or not u.get("n"):
                        continue
                    L.append(f"| {sn}・{VN[var]}{tn[tag]} | {u['n']} | {u['win']:.0%} | {pct(u['avg'], 3)} | {pct(u['ctl'], 3)} | {ci(u['boot'])} | {u['beat']:.0%} "
                             f"| {pct(u['d_h1'])}／{pct(u['d_h2'])} |")
        for sd, sn in (("strong", "稍強做多"), ("weak", "稍弱做空")):
            m = (St.get(f"r30_{sd}") or {}).get("main") or {}
            if m.get("by_year"):
                L += ["", f"### 股票{sn}（回檔 0.3～0.9 倍）每年", "", "| 年 | 筆數 | 每筆（扣成本） | 差（真 − 隨便進場） |", "|---|---|---|---|"]
                L += [f"| {y} | {v['n']} | {pct(v['avg'], 3)} | {pct(v['diff'], 3)} |" for y, v in m["by_year"].items()]
    open(os.path.join(HERE, "REPORT-sig4.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    json.dump(summ, open(os.path.join(RES, "sig4_summary.json"), "w"), ensure_ascii=False, indent=1, default=float)
    print("\n".join(L))


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "report"
    if mode == "index":
        run_index()
    elif mode == "stocks":
        run_stocks(sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "data"), sys.argv[3] if len(sys.argv) > 3 else "20160101")
    report()
