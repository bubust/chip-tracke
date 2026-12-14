"""B186 第六版：第五版＋中間反彈不能超過前高（規則 research/force/PLAN-sig.md「第六版」，跑之前 commit 82f01ae）
python research/force/run_sig6.py index            → results/sig6_index.json、sig6_index_trades.csv（本機；要 data/twii_d.csv、tx_d.csv）
python research/force/run_sig6.py stocks [資料夾] [起日] → results/sig6_stocks.json、sig6_stocks_trades.csv.gz（GitHub Actions）
python research/force/run_sig6.py report           → BH → REPORT-sig6.md、results/sig6_summary.json"""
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
from wave import force as F  # noqa: E402

RES = S.RES
CAP, NCTRL = S.CAP, S.NCTRL
COST_IX, COST_ST = S.COST_IX, S.COST_ST
RNG = np.random.default_rng(20261219)
LO, HI, LO2 = 0.3, 0.9, 0.3


def conf_next(o, h, l, c, t: int, side: int, strict: bool = False) -> bool:
    """第 t 天的訊號隔天（t+1）確認：做多＝隔天最低不破第 t 天最低（strict：隔天收盤站上第 t 天最高）；做空反過來"""
    if t + 1 >= len(c):
        return False
    if strict:
        return bool(c[t + 1] > h[t]) if side > 0 else bool(c[t + 1] < l[t])
    return bool(l[t + 1] >= l[t]) if side > 0 else bool(h[t + 1] <= h[t])


def exit_c(o, h, l, c, th, sigopp, t: int, side: int, ext: float, confirm: bool = True, stop=None):
    """第 t 天收盤後決定（t+1 開盤進）。收盤離進場後最低點 ≥ θ（反彈出一段）以後，出現反向訊號：
    confirm＝隔天確認（做多：隔天最高不超過訊號那天最高）→ 確認那天的隔天開盤出；不確認＝訊號隔天開盤出。
    stop＝收盤跌破這個價（做空＝站上）隔天開盤出。60 天上限 t+60 收盤出。回 (出場價, 抱幾天, 上限, 出場位置, 破過 ext, 怎麼出) 或 None"""
    n = len(c)
    m, q, broke = ext, False, False
    last = min(t + CAP, n - 3)
    for j in range(t + 1, last + 1):
        if side > 0:
            broke = broke or l[j] < ext
            m = min(m, l[j])
        else:
            broke = broke or h[j] > ext
            m = max(m, h[j])
        if stop is not None and side * (c[j] - stop) < 0:
            return float(o[j + 1]), j - t, False, j + 1, broke, "stop"
        if not q:
            q = bool(c[j] >= m * (1 + th[j])) if side > 0 else bool(c[j] <= m * (1 - th[j]))
        if q and sigopp[j]:
            if not confirm:
                return float(o[j + 1]), j - t, False, j + 1, broke, "sig"
            if (h[j + 1] <= h[j]) if side > 0 else (l[j + 1] >= l[j]):
                return float(o[j + 2]), j + 1 - t, False, j + 2, broke, "sigc"
    e = t + CAP
    if e < n and last == e:
        return float(c[e]), CAP, True, e, broke, "cap"
    return None


def pr(side, e, px, cost):
    return side * (px - e) / e - cost


# ── 大盤 ───────────────────────────────────────────────────────────────────
def find(x: dict, side: int, piv, mpiv, sig, kind: str = "retest", strict: bool = False) -> list:
    """回 [(訊號那天 t, 決定那天 t+1, 起算點 ext, B1 或 None, setup)]（只用到 t+1 收盤為止的資料）"""
    o, h, l, c = x["o"], x["h"], x["l"], x["c"]
    out = []
    for t in range(60, x["n"] - 3):
        if not sig[t] or not conf_next(o, h, l, c, t, side, strict):
            continue
        if kind == "retest":
            st = F.retest_at(piv, h, l, t, side, lo=LO, hi=HI, lo2=LO2, mpiv=mpiv, cap_h2=True)
            if st:
                out.append((t, t + 1, st["B2"], st["B1"], st))
        else:                                                        # (b) 不要二次確認：第四版的位置
            st = F.setup_at(piv, h, l, t, lo=LO, hi=HI)
            if st and st["s"] == side:
                out.append((t, t + 1, st["B"], None, st))
    return out


def run_index():
    import run as R
    os.makedirs(RES, exist_ok=True)
    out, all_tr = {"plan": "research/force/PLAN-sig.md（第六版）", "cost": COST_IX}, []
    for mk, fn in (("twii", "twii_d.csv"), ("tx", "tx_d.csv")):
        x = R.load(fn)
        o, h, l, c = x["o"], x["h"], x["l"], x["c"]
        th = F.theta(h, l, c)
        piv = F.pivots(h, l, c)
        mpiv = F.mirror(piv)
        dates, n = x["dates"], x["n"]
        years = np.array([d[:4] for d in dates])
        out.setdefault("data", {})[mk] = {"first": dates[0], "last": dates[-1], "bars": int(n)}
        for side in (-1, 1):
            sig = F.hers_arr(o, h, l, c, side)
            so = F.hers_arr(o, h, l, c, -side)
            sk = "short" if side < 0 else "long"
            # 變化：main＝主要；a＝隔天確認改嚴；b＝不要二次確認；c＝出場不用隔天確認；d＝加停損（收盤破 B1）
            specs = {"main": ("retest", False, True, False), "a": ("retest", True, True, False), "b": ("setup", False, True, False),
                     "c": ("retest", False, False, False), "d": ("retest", False, True, True)}
            for var, (kind, strict, confirm, use_stop) in specs.items():
                cand = find(x, side, piv, mpiv, sig, kind, strict)
                rows, busy = [], -1
                for t, td, ext, b1, st in cand:
                    if t < busy:
                        continue
                    r = exit_c(o, h, l, c, th, so, td, side, ext, confirm, stop=b1 if use_stop else None)
                    if r is None:
                        continue
                    e = float(o[td + 1])
                    rows.append({"t": t, "date": dates[t], "s": side, "entry": e, "exit": r[0], "hold": r[1], "cap": r[2], "broke": r[4], "how": r[5],
                                 "ret": pr(side, e, r[0], COST_IX), "gross": pr(side, e, r[0], 0), "pts": side * (r[0] - e),
                                 "r1": st.get("r1", st.get("ratio")), "r2": st.get("r2")})
                    busy = r[3] if r[3] > td else td + 1
                tr = pd.DataFrame(rows)
                key = f"{var}_{mk}_{sk}"
                if not len(tr):
                    out[key] = {"n": 0}
                    continue
                tr["year"], tr["month"] = tr.date.str[:4], tr.date.str[:7]
                cs, cd = [], []
                for _, r in tr.iterrows():
                    pool = np.where((years == r.year) & (np.arange(n) >= R.START) & (np.arange(n) < n - 3))[0]
                    for t0 in RNG.choice(pool, size=NCTRL, replace=True):
                        t0 = int(t0)
                        e = float(o[t0 + 1])
                        ext = float(l[t0] if side > 0 else h[t0])
                        v = exit_c(o, h, l, c, th, so, t0, side, ext, confirm, stop=ext if use_stop else None)
                        if v is not None:
                            cs.append({"ret": pr(side, e, v[0], COST_IX), "month": dates[t0][:7], "hold": v[1]})
                        if var == "main":
                            dd = S.dur_exit(o, c, t0, int(r.hold), bool(r.cap))
                            if dd is not None:
                                cd.append({"ret": pr(side, e, dd, COST_IX), "month": dates[t0][:7]})
                cs = pd.DataFrame(cs)
                s = R.summ(tr)
                c1, c2 = cs[cs.month < R.HALF[:7]], cs[cs.month >= R.HALF[:7]]
                s.update(S.hold_stats(tr), gross=float(tr.gross.mean()), rand=float(cs.ret.mean()), rand_hold=float(cs.hold.mean()),
                         n_broke=int(tr.broke.sum()), how={k: int(v) for k, v in tr.how.value_counts().items()},
                         d_h1=(s["h1"] - float(c1.ret.mean())) if s.get("h1") is not None and len(c1) else None,
                         d_h2=(s["h2"] - float(c2.ret.mean())) if s.get("h2") is not None and len(c2) else None,
                         by_year={y: {"n": int(len(g)), "avg": float(g.ret.mean()), "pts": float(g.pts.sum())} for y, g in tr.groupby("year")})
                s["boot"] = R.boot(tr.ret.to_numpy(), cs.ret.to_numpy(), tr.month.to_numpy(), cs.month.to_numpy())
                if var == "main":
                    cd = pd.DataFrame(cd)
                    s["dur"] = {"rand": float(cd.ret.mean()), "boot": R.boot(tr.ret.to_numpy(), cd.ret.to_numpy(), tr.month.to_numpy(), cd.month.to_numpy())}
                    all_tr.append(tr.assign(market=mk))
                out[key] = s
                print(key, s["n"], f"avg {s['avg']:+.4%}", f"rand {s['rand']:+.4%}", f"hold {s['hold_med']}/{s['hold_mean']:.1f}", s["boot"], flush=True)
    if all_tr:
        pd.concat(all_tr).to_csv(os.path.join(RES, "sig6_index_trades.csv"), index=False)
    json.dump(out, open(os.path.join(RES, "sig6_index.json"), "w"), ensure_ascii=False, indent=1, default=float)


# ── 個股 ───────────────────────────────────────────────────────────────────
def st_one(a, td, side, ext, confirm=True, stop=None):
    r = exit_c(a["o"], a["h"], a["l"], a["c"], a["th"], a["sig"][-side], td, side, ext, confirm, stop)
    if r is None:
        return None
    e = a["o"][td + 1]
    if not (np.isfinite(e) and e > 0 and np.isfinite(r[0])):
        return None
    g = side * (r[0] - e) / e
    return {"net": float(g - COST_ST), "gross": float(g), "hold": int(r[1]), "cap": bool(r[2]), "exit_k": int(r[3]), "broke": bool(r[4])}


def run_stocks(data, start):
    t0 = time.time()
    os.makedirs(RES, exist_ok=True)
    ix, st = S.load_stocks(data)
    for a in st.values():
        a["th"] = F.theta(a["h"], a["l"], a["c"])
        a["mpiv"] = F.mirror(a["piv"])
    evd = [d for d in ix["dates"] if d >= start]
    bet = S.betas(ix, st, evd)
    print("loaded", len(st), "stocks", len(evd), "days", f"{time.time() - t0:.0f}s", flush=True)
    rows, busy, n_pool = [], {"main": {}, "a": {}, "noRT": {}}, []
    for j, d in enumerate(evd):
        legs = RS.index_legs(ix, d)
        if len(legs) < RS.N_LEGS:
            continue
        pool, cands = [], []
        for sid, a in st.items():
            k = int(np.searchsorted(a["ds"], d, side="right")) - 1
            if k < 120 or a["ds"][k] != d or k + 3 >= len(a["ds"]):
                continue
            if not (a["craw"][k] >= 10 and a["v20"][k] >= 500):
                continue
            b = bet[sid][j]
            if not np.isfinite(b):
                continue
            pool.append((sid, k, b))
            found = []
            for side in (1, -1):
                if not a["sig"][side][k] or not conf_next(a["o"], a["h"], a["l"], a["c"], k, side):
                    continue
                rt = F.retest_at(a["piv"], a["h"], a["l"], k, side, lo=LO, hi=HI, lo2=LO2, mpiv=a["mpiv"], cap_h2=True)
                su = F.setup_at(a["piv"], a["h"], a["l"], k, lo=LO, hi=HI)
                su = su if (su and su["s"] == side) else None
                if rt or su:
                    found.append((side, rt, su, conf_next(a["o"], a["h"], a["l"], a["c"], k, side, strict=True)))
            if not found:
                continue
            cmp = RS.compare_arr(a["ds"][:k + 1], a["h"][:k + 1], a["l"][:k + 1], a["c"][:k + 1], legs)
            if cmp is None or cmp["split"]:
                continue
            cls = RS.classify(cmp)
            want = 1 if cls == "strong" else -1 if cls == "weak" else 0
            found = [f for f in found if f[0] == want]
            if not found:
                continue
            cr = RS.corr_arr(ix, a["ds"][:k + 1], a["c"][:k + 1])
            if cr is None or cr < RS.MIN_CORR:
                continue
            cands.append((sid, k, b, cls, *found[0]))
        n_pool.append(len(pool))
        if not pool or not cands:
            continue
        bs = np.array([p[2] for p in pool])
        qs = np.quantile(bs, [0.2, 0.4, 0.6, 0.8])
        grp = np.searchsorted(qs, bs)
        for sid, k, b, cls, side, rt, su, strict_ok in cands:
            a = st[sid]
            g = int(np.searchsorted(qs, b))
            same = [p for p, gg in zip(pool, grp) if gg == g and p[0] != sid]
            pick = [same[i] for i in RNG.choice(len(same), size=min(NCTRL, len(same)), replace=False)] if same else []
            for v, setup, ext in (("main", rt, rt["B2"] if rt else None), ("a", rt if strict_ok else None, rt["B2"] if rt else None),
                                  ("noRT", su, su["B"] if su else None)):
                if setup is None or busy[v].get(sid, "") > d:
                    continue
                r = st_one(a, k + 1, side, ext)
                if r is None:
                    continue
                busy[v][sid] = a["ds"][r["exit_k"]] if r["exit_k"] < len(a["ds"]) else "99999999"
                row = {"var": v, "date": d, "sid": sid, "side": cls, "beta": b, **{x: r[x] for x in ("net", "gross", "hold", "cap", "broke")}}
                cs, cd, cc, cst = [], [], [], []
                for csid, ck, _ in pick:
                    ca = st[csid]
                    cx = float(ca["l"][ck + 1] if side > 0 else ca["h"][ck + 1])
                    x = st_one(ca, ck + 1, side, cx)
                    if x is not None:
                        cs.append(x["net"])
                    if v == "main":
                        e = ca["o"][ck + 2]
                        dd = S.dur_exit(ca["o"], ca["c"], ck + 1, r["hold"], r["cap"])
                        if dd is not None and np.isfinite(dd) and np.isfinite(e) and e > 0:
                            cd.append(side * (dd - e) / e - COST_ST)
                        x = st_one(ca, ck + 1, side, cx, confirm=False)
                        if x is not None:
                            cc.append(x["net"])
                        x = st_one(ca, ck + 1, side, cx, stop=cx)
                        if x is not None:
                            cst.append(x["net"])
                row.update(ctl=float(np.mean(cs)) if cs else np.nan, ctl_dur=float(np.mean(cd)) if cd else np.nan)
                if v == "main":                                       # (c) 出場不用隔天確認、(d) 加停損：收盤破 B1
                    rc = st_one(a, k + 1, side, ext, confirm=False)
                    rd = st_one(a, k + 1, side, ext, stop=rt["B1"])
                    row.update(c_net=rc["net"] if rc else np.nan, c_ctl=float(np.mean(cc)) if cc else np.nan,
                               d_net=rd["net"] if rd else np.nan, d_ctl=float(np.mean(cst)) if cst else np.nan)
                rows.append(row)
        if j % 100 == 0:
            print(d, "pool", len(pool), "cands", len(cands), "trades", len(rows), f"{time.time() - t0:.0f}s", flush=True)
    tr = pd.DataFrame(rows)
    tr.to_csv(os.path.join(RES, "sig6_stocks_trades.csv.gz"), index=False, compression="gzip")
    out = {"plan": "research/force/PLAN-sig.md（第六版）", "cost": COST_ST,
           "data": {"stocks": len(st), "days": len(evd), "first": evd[0], "last": evd[-1], "avg_pool": float(np.mean(n_pool)) if n_pool else 0}}
    for v in ("main", "a", "noRT"):
        for side in ("strong", "weak"):
            t = tr[(tr["var"] == v) & (tr.side == side)] if len(tr) else tr
            out[f"{v}_{side}"] = st_stat(t, v == "main")
    json.dump(out, open(os.path.join(RES, "sig6_stocks.json"), "w"), ensure_ascii=False, indent=1, default=float)
    print("done", f"{time.time() - t0:.0f}s")


def st_stat(t: pd.DataFrame, extra: bool) -> dict:
    if not len(t):
        return {"n": 0}
    out = {}
    tags = [("main", "net", "ctl")] + ([("dur", "net", "ctl_dur"), ("c", "c_net", "c_ctl"), ("d", "d_net", "d_ctl")] if extra else [])
    for tag, rc, cc in tags:
        u = t[np.isfinite(t[rc]) & np.isfinite(t[cc])]
        diff = (u[rc] - u[cc]).to_numpy()
        h1, h2 = u[u.date < "20210101"], u[u.date >= "20210101"]
        out[tag] = {"n": int(len(u)), "win": float((u[rc] > 0).mean()) if len(u) else None, "avg": float(u[rc].mean()) if len(u) else None,
                    "ctl": float(u[cc].mean()) if len(u) else None, "beat": float((diff > 0).mean()) if len(u) else None,
                    "d_h1": float((h1[rc] - h1[cc]).mean()) if len(h1) else None, "d_h2": float((h2[rc] - h2[cc]).mean()) if len(h2) else None,
                    "boot": S.st_boot(diff, u.date.str[:6].to_numpy())}
    m = out["main"]
    u = t[np.isfinite(t.ctl)]
    m.update(gross=float(u.gross.mean()), **S.hold_stats(t), n_broke=int(t.broke.sum()),
             by_year={y: {"n": int(len(g)), "diff": float((g.net - g.ctl).mean()), "avg": float(g.net.mean())} for y, g in u.groupby(u.date.str[:4])})
    return out


# ── 報告 ───────────────────────────────────────────────────────────────────
def report():
    ld = lambda f: json.load(open(os.path.join(RES, f))) if os.path.exists(os.path.join(RES, f)) else {}   # noqa: E731
    I, St = ld("sig6_index.json"), ld("sig6_stocks.json")
    tests = {"N1": ("加權做空", I.get("main_twii_short")), "N2": ("加權做多", I.get("main_twii_long")),
             "N3": ("股票稍強做多", (St.get("main_strong") or {}).get("main")), "N4": ("股票稍弱做空", (St.get("main_weak") or {}).get("main"))}
    qs = S.bh({k: (v[1]["boot"]["p"] if v[1] and v[1].get("boot") else None) for k, v in tests.items()})
    pct, ci = S.pct, S.ci
    summ = {"plan": "research/force/PLAN-sig.md（第六版）", "tests": {}}
    L = ["# 隔天確認＋二次確認（低不破低）＋中間反彈不過前高 回測報告（B186 第六版，程式產生）", "",
         "規則見 PLAN-sig.md「第六版」（跑之前 commit）。做多：漲一段 → 第一次回檔（0.3～0.9 倍）→ 反彈（不能超過前高）→ 第二次回檔不破第一個低點（低不破低）、"
         "在第二個低點附近出多方訊號（跳空、長紅、錘子線任一）→ 隔天最低不破訊號那天最低＝確認 → 再隔天開盤買（股票再加：在比大盤稍強清單上）。",
         "出場：收盤比進場後最低點高出一段（θ）以後出空方訊號，隔天最高不超過訊號那天最高＝確認 → 再隔天開盤賣。做空完全反過來。沒有停損、沒有固定天數、沒有固定 % 目標（防呆上限 60 天）。",
         "對照＝隨便進場（大盤：同一年隨便一天；股票：同一天、同波動組隨便一檔，同一天進場）、出場規則一樣，每筆配 5 筆。", ""]
    L += ["## 主要檢定（4 個一起 BH）", "",
          "| 代號 | 做法 | 筆數 | 賺錢的比例 | 每筆平均（扣成本） | 不扣成本 | 隨便進場 | 差（95% 區間） | 前／後半的差 | 抱幾天（中位數／平均） | 出場前破過第二個低點 | q | 判定 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, (nm, t) in tests.items():
        if not t or not t.get("n"):
            L.append(f"| {k} | {nm} | （還沒跑） |" + " |" * 10)
            continue
        q = qs.get(k)
        rnd = t["rand"] if k in ("N1", "N2") else t["ctl"]
        vd = S.verdict(t["n"], t["boot"], t["avg"], t["d_h1"], t["d_h2"], q)
        pts = f"（{t['avg_pts']:+,.0f} 點、總 {t['sum_pts']:+,.0f} 點）" if "avg_pts" in t else ""
        L.append(f"| {k} | {nm} | {t['n']} | {t['win']:.0%} | {pct(t['avg'], 3)}{pts} | {pct(t['gross'], 3)} | {pct(rnd, 3)} | {ci(t['boot'])} "
                 f"| {pct(t['d_h1'])}／{pct(t['d_h2'])} | {t['hold_med']:.0f}／{t['hold_mean']:.1f} 天 | {t['n_broke']} 筆 | {'' if q is None else f'{q:.3f}'} | {vd} |")
        summ["tests"][k] = {"name": nm, "q": q, "verdict": vd, "n": t["n"]}
    VN = {"main": "主要", "a": "(a) 隔天確認改嚴（收盤過訊號那天最高）", "b": "(b) 不要二次確認（第一次回檔就進，也隔天確認）",
          "c": "(c) 出場訊號不用隔天確認", "d": "(d) 加停損：收盤破第一個低點"}
    if I:
        L += ["", "## 大盤細節（非主要）", "",
              "| 做法 | 筆數 | 賺錢的比例 | 每筆平均 | 每筆點數 | 總點數 | 最大回落（點） | 隨便進場 | 差（95% 區間） | 抱幾天（中位數／平均） |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for mk, mn in (("twii", "加權"), ("tx", "台指期")):
            for sd, sn in (("short", "做空"), ("long", "做多")):
                for var in VN:
                    t = I.get(f"{var}_{mk}_{sd}")
                    if not t or not t.get("n"):
                        L.append(f"| {mn}{sn}・{VN[var]} | 0 |" + " |" * 8)
                        continue
                    L.append(f"| {mn}{sn}・{VN[var]} | {t['n']} | {t['win']:.0%} | {pct(t['avg'], 3)} | {t['avg_pts']:+,.0f} | {t['sum_pts']:+,.0f} | {t['mdd_pts']:,.0f} "
                             f"| {pct(t['rand'], 3)} | {ci(t['boot'])} | {t['hold_med']:.0f}／{t['hold_mean']:.1f} |")
                    if var == "main":
                        d_ = t["dur"]
                        L.append(f"| {mn}{sn}・主要・對照改成隨便進場抱一樣多天 | {t['n']} | | {pct(t['avg'], 3)} | | | | {pct(d_['rand'], 3)} | {ci(d_['boot'])} | |")
        L += ["", "### 加權每年（主要，扣成本）", "", "| 年 | 做空筆數 | 做空每筆 | 做空總點數 | 做多筆數 | 做多每筆 | 做多總點數 |", "|---|---|---|---|---|---|---|"]
        a_, b_ = I.get("main_twii_short", {}).get("by_year", {}), I.get("main_twii_long", {}).get("by_year", {})
        for y in sorted(set(a_) | set(b_)):
            a, b = a_.get(y, {}), b_.get(y, {})
            L.append(f"| {y} | {a.get('n', 0)} | {pct(a.get('avg'), 3)} | {a.get('pts', 0):+,.0f} | {b.get('n', 0)} | {pct(b.get('avg'), 3)} | {b.get('pts', 0):+,.0f} |")
    if St:
        dd = St["data"]
        L += ["", f"## 股票細節（非主要；{dd['stocks']} 檔、{dd['first']}～{dd['last']} 每天看、平均每天股票池 {dd['avg_pool']:.0f} 檔、扣來回 0.585%）", "",
              "| 做法 | 筆數 | 賺錢的比例 | 每筆平均（扣成本） | 對照 | 差（95% 區間） | 贏對照的比例 | 前／後半的差 |", "|---|---|---|---|---|---|---|---|"]
        tn = {"main": "", "dur": "・對照改成隨便進場抱一樣多天", "c": "・(c) 出場訊號不用隔天確認", "d": "・(d) 加停損：收盤破第一個低點"}
        vv = {"main": "主要", "a": "(a) 隔天確認改嚴", "noRT": "(b) 不要二次確認"}
        for sd, sn in (("strong", "稍強做多"), ("weak", "稍弱做空")):
            for v in ("main", "a", "noRT"):
                t = St.get(f"{v}_{sd}") or {}
                for tag in (("main", "dur", "c", "d") if v == "main" else ("main",)):
                    u = t.get(tag)
                    if not u or not u.get("n"):
                        continue
                    L.append(f"| {sn}・{vv[v]}{tn[tag]} | {u['n']} | {u['win']:.0%} | {pct(u['avg'], 3)} | {pct(u['ctl'], 3)} | {ci(u['boot'])} | {u['beat']:.0%} "
                             f"| {pct(u['d_h1'])}／{pct(u['d_h2'])} |")
        for sd, sn in (("strong", "稍強做多"), ("weak", "稍弱做空")):
            m = (St.get(f"main_{sd}") or {}).get("main") or {}
            if m.get("by_year"):
                L += ["", f"### 股票{sn}（主要）每年", "", "| 年 | 筆數 | 每筆（扣成本） | 差（真 − 隨便進場） |", "|---|---|---|---|"]
                L += [f"| {y} | {v['n']} | {pct(v['avg'], 3)} | {pct(v['diff'], 3)} |" for y, v in m["by_year"].items()]
    open(os.path.join(HERE, "REPORT-sig6.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    json.dump(summ, open(os.path.join(RES, "sig6_summary.json"), "w"), ensure_ascii=False, indent=1, default=float)
    print("\n".join(L))


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "report"
    if mode == "index":
        run_index()
    elif mode == "stocks":
        run_stocks(sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "data"), sys.argv[3] if len(sys.argv) > 3 else "20160101")
    report()
