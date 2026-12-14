"""B186 出現訊號才進場、出現反向訊號就出場（規則 research/force/PLAN-sig.md，跑之前 commit 27fde63）
python research/force/run_sig.py index            → results/sig_index.json、sig_index_trades.csv（本機；要 data/twii_d.csv、tx_d.csv）
python research/force/run_sig.py stocks [資料夾] [起日] → results/sig_stocks.json、sig_stocks_trades.csv.gz（GitHub Actions；資料同 run_rs.py）
python research/force/run_sig.py report           → 兩邊合在一起做 BH → REPORT-sig.md、results/sig_summary.json"""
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
from wave import force as F  # noqa: E402

RES = os.path.join(HERE, "results")
CAP, NCTRL, N_BOOT = 60, 5, 2000
COST_IX, COST_ST = 0.0002, 0.00585
RNG = np.random.default_rng(20261214)


# ── 共用：反向訊號出場 ───────────────────────────────────────────────────────
def next_true(a: np.ndarray) -> np.ndarray:
    """nx[i]＝i 以後（含 i）第一個 True 的位置；沒有＝len(a)"""
    n = len(a)
    nx = np.full(n + 1, n, dtype=int)
    for i in range(n - 1, -1, -1):
        nx[i] = i if a[i] else nx[i + 1]
    return nx


def sig_exit(o, c, nx, t: int, mode: str = "open"):
    """第 t 天收盤後進場（t+1 開盤）；從 t+1 起第一個出現反方向訊號的那天 j：
    mode＝open → j+1 開盤出；close → j 收盤出。60 天上限 → t+60 收盤出。回 (出場價, 抱幾天, 碰到上限, 出場那天位置) 或 None（資料不夠）"""
    n = len(c)
    if t + 1 >= n:
        return None
    j = int(nx[t + 1])
    if j > t + CAP:
        e = t + CAP
        return (float(c[e]), CAP, True, e) if e < n else None
    if mode == "close":
        return (float(c[j]), j - t, False, j) if j < n else None
    return (float(o[j + 1]), j - t, False, j + 1) if j + 1 < n else None


def dur_exit(o, c, t: int, d: int, cap: bool):
    """對照（非主要）：t+1 開盤進、抱跟真交易一樣多天（同樣 j+1 開盤出；碰到上限的用 t+60 收盤）"""
    n = len(c)
    if cap:
        e = t + CAP
        return float(c[e]) if e < n else None
    e = t + 1 + d
    return float(o[e]) if e < n else None


# ── 大盤（加權、台指期）────────────────────────────────────────────────────
def run_index():
    import run as R
    os.makedirs(RES, exist_ok=True)
    out, all_tr = {"plan": "research/force/PLAN-sig.md", "cost": COST_IX}, []
    for mk, fn in (("twii", "twii_d.csv"), ("tx", "tx_d.csv")):
        x = R.load(fn)
        o, h, l, c = x["o"], x["h"], x["l"], x["c"]
        cand = R.scan(x)
        dates, n = x["dates"], x["n"]
        years = np.array([d[:4] for d in dates])
        out.setdefault("data", {})[mk] = {"first": dates[0], "last": dates[-1], "bars": int(n)}
        for side in (-1, 1):
            nx = next_true(F.hers_arr(o, h, l, c, -side))
            rows, busy = [], -1
            for t in sorted(cand):
                st, sg = cand[t]
                if t < busy or st["s"] != side or not R.hers(sg):
                    continue
                r = sig_exit(o, c, nx, t, "open")
                rc = sig_exit(o, c, nx, t, "close")
                if r is None or rc is None:
                    continue
                px, d, cap, ex_i = r
                e = float(o[t + 1])
                rows.append({"t": t, "date": dates[t], "s": side, "entry": e, "exit": px, "hold": d, "cap": cap,
                             "sigs": "+".join(sg), "ret": side * (px - e) / e - COST_IX, "gross": side * (px - e) / e,
                             "pts": side * (px - e), "ret_close": side * (rc[0] - e) / e - COST_IX, "pts_close": side * (rc[0] - e)})
                busy = ex_i if ex_i > t else t + 1
            tr = pd.DataFrame(rows)
            key = f"{mk}_{'short' if side < 0 else 'long'}"
            if not len(tr):
                out[key] = {"n": 0}
                continue
            tr["year"], tr["month"] = tr.date.str[:4], tr.date.str[:7]
            # 對照：同一年隨便挑一天、同方向、同樣出場規則（open／close 兩種）＋抱一樣多天
            cr, cc, cd = [], [], []
            for _, r in tr.iterrows():
                pool = np.where((years == r.year) & (np.arange(n) >= R.START) & (np.arange(n) < n - 2))[0]
                for t0 in RNG.choice(pool, size=NCTRL, replace=True):
                    t0 = int(t0)
                    e = float(o[t0 + 1])
                    a = sig_exit(o, c, nx, t0, "open")
                    if a is not None:
                        cr.append({"ret": side * (a[0] - e) / e - COST_IX, "month": dates[t0][:7], "hold": a[1]})
                    b = sig_exit(o, c, nx, t0, "close")
                    if b is not None:
                        cc.append({"ret": side * (b[0] - e) / e - COST_IX, "month": dates[t0][:7]})
                    dd = dur_exit(o, c, t0, int(r.hold), bool(r.cap))
                    if dd is not None:
                        cd.append({"ret": side * (dd - e) / e - COST_IX, "month": dates[t0][:7]})
            cr, cc, cd = pd.DataFrame(cr), pd.DataFrame(cc), pd.DataFrame(cd)
            s = R.summ(tr)
            c1, c2 = cr[cr.month < R.HALF[:7]], cr[cr.month >= R.HALF[:7]]
            s.update(hold_stats(tr), gross=float(tr.gross.mean()), rand=float(cr.ret.mean()), rand_hold=float(cr.hold.mean()),
                     d_h1=(s["h1"] - float(c1.ret.mean())) if s.get("h1") is not None and len(c1) else None,
                     d_h2=(s["h2"] - float(c2.ret.mean())) if s.get("h2") is not None and len(c2) else None,
                     by_year={y: {"n": int(len(g)), "avg": float(g.ret.mean())} for y, g in tr.groupby("year")})
            b = R.boot(tr.ret.to_numpy(), cr.ret.to_numpy(), tr.month.to_numpy(), cr.month.to_numpy())
            trc = tr.assign(ret=tr.ret_close, pts=tr.pts_close)
            sc = R.summ(trc)
            sc["rand"] = float(cc.ret.mean())
            bc = R.boot(trc.ret.to_numpy(), cc.ret.to_numpy(), tr.month.to_numpy(), cc.month.to_numpy())
            bd = R.boot(tr.ret.to_numpy(), cd.ret.to_numpy(), tr.month.to_numpy(), cd.month.to_numpy())
            out[key] = {**s, "boot": b, "close": {**sc, "boot": bc}, "dur": {"rand": float(cd.ret.mean()), "boot": bd}}
            all_tr.append(tr.assign(market=mk))
            print(key, s["n"], f"avg {s['avg']:+.4%}", f"rand {s['rand']:+.4%}", b, flush=True)
    if all_tr:
        pd.concat(all_tr).to_csv(os.path.join(RES, "sig_index_trades.csv"), index=False)
    json.dump(out, open(os.path.join(RES, "sig_index.json"), "w"), ensure_ascii=False, indent=1, default=float)


def hold_stats(tr: pd.DataFrame) -> dict:
    h = tr.hold.to_numpy()
    return {"hold_med": float(np.median(h)), "hold_mean": float(h.mean()), "hold_p90": float(np.percentile(h, 90)),
            "hold_le1": float((h <= 1).mean()), "hold_le3": float((h <= 3).mean()), "n_cap": int(tr.cap.sum())}


# ── 個股（稍強做多、稍弱做空）──────────────────────────────────────────────
def load_stocks(data):
    ix_df = pd.read_csv(os.path.join(data, "rs_twii.csv"), dtype={"date": str})
    ix = RS._prep(ix_df)
    d = pd.read_csv(os.path.join(data, "rs_stocks.csv.gz"), dtype={"sid": str, "date": str})
    st = {}
    for sid, g in d.groupby("sid"):
        if sid.startswith("00"):
            continue
        g = g.sort_values("date")
        a = {"ds": g.date.to_numpy(), "o": g.o.to_numpy(float), "h": g.h.to_numpy(float), "l": g.l.to_numpy(float),
             "c": g.c.to_numpy(float), "craw": g.craw.to_numpy(float), "v": g.v.to_numpy(float)}
        if len(a["c"]) < 130:
            continue
        a["v20"] = pd.Series(a["v"]).rolling(20, min_periods=20).mean().to_numpy()
        a["sig"] = {1: F.hers_arr(a["o"], a["h"], a["l"], a["c"], 1), -1: F.hers_arr(a["o"], a["h"], a["l"], a["c"], -1)}
        a["nx"] = {1: next_true(a["sig"][-1]), -1: next_true(a["sig"][1])}      # 做多看下一個空方訊號、做空看下一個多方訊號
        a["piv"] = F.pivots(a["h"], a["l"], a["c"])
        st[sid] = a
    return ix, st


def betas(ix, st, dates):
    ic = pd.Series(ix["c"], index=ix["dates"])
    rm = ic.pct_change()
    out = {}
    for sid, a in st.items():
        rs = pd.Series(a["c"], index=a["ds"]).pct_change().reindex(ic.index)
        cov = (rs * rm).rolling(60, min_periods=40).mean() - rs.rolling(60, min_periods=40).mean() * rm.rolling(60, min_periods=40).mean()
        var = rm.rolling(60, min_periods=40).var(ddof=0)
        out[sid] = (cov / var).reindex(dates).to_numpy()
    return out


def st_trade(a, k, side):
    """回 {net, gross, close, hold, cap, exit_k} 或 None"""
    r = sig_exit(a["o"], a["c"], a["nx"][side], k, "open")
    rc = sig_exit(a["o"], a["c"], a["nx"][side], k, "close")
    if r is None or rc is None:
        return None
    e = a["o"][k + 1]
    if not (np.isfinite(e) and e > 0 and np.isfinite(r[0]) and np.isfinite(rc[0])):
        return None
    g = side * (r[0] - e) / e
    return {"net": float(g - COST_ST), "gross": float(g), "close": float(side * (rc[0] - e) / e - COST_ST),
            "hold": int(r[1]), "cap": bool(r[2]), "exit_k": int(r[3])}


def run_stocks(data, start):
    t0 = time.time()
    os.makedirs(RES, exist_ok=True)
    ix, st = load_stocks(data)
    evd = [d for d in ix["dates"] if d >= start]
    bet = betas(ix, st, evd)
    print("loaded", len(st), "stocks", len(evd), "days", f"{time.time() - t0:.0f}s", flush=True)
    rows, busy, n_pool, n_list = [], {"B": {}, "noB": {}}, [], []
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
            cmp = RS.compare_arr(a["ds"][:k + 1], a["h"][:k + 1], a["l"][:k + 1], a["c"][:k + 1], legs)
            if cmp is None or cmp["split"]:
                continue
            cls = RS.classify(cmp)
            if not ((cls == "strong" and sl) or (cls == "weak" and ss)):
                continue
            cr = RS.corr_arr(ix, a["ds"][:k + 1], a["c"][:k + 1])
            if cr is None or cr < RS.MIN_CORR:
                continue
            side = 1 if cls == "strong" else -1
            su = F.setup_at(a["piv"], a["h"], a["l"], k)
            cands.append((sid, k, b, cls, side, bool(su and su["s"] == side)))
        n_pool.append(len(pool))
        n_list.append(len(cands))
        if not pool or not cands:
            continue
        bs = np.array([p[2] for p in pool])
        qs = np.quantile(bs, [0.2, 0.4, 0.6, 0.8])
        grp = np.searchsorted(qs, bs)
        for sid, k, b, cls, side, at_b in cands:
            a = st[sid]
            var = [v for v in (("B",) if at_b else ()) + ("noB",) if busy[v].get(sid, "") <= d]
            if not var:
                continue
            r = st_trade(a, k, side)
            if r is None:
                continue
            for v in var:
                busy[v][sid] = a["ds"][r["exit_k"]] if r["exit_k"] < len(a["ds"]) else "99999999"
            g = int(np.searchsorted(qs, b))
            same = [p for p, gg in zip(pool, grp) if gg == g and p[0] != sid]
            pick = [same[i] for i in RNG.choice(len(same), size=min(NCTRL, len(same)), replace=False)] if same else []
            cn, cc, cd = [], [], []
            for csid, ck, _ in pick:
                ca = st[csid]
                x = st_trade(ca, ck, side)
                if x is not None:
                    cn.append(x["net"])
                    cc.append(x["close"])
                dd = dur_exit(ca["o"], ca["c"], ck, r["hold"], r["cap"])
                e = ca["o"][ck + 1]
                if dd is not None and np.isfinite(dd) and e > 0:
                    cd.append(side * (dd - e) / e - COST_ST)
            for v in var:
                rows.append({"var": v, "date": d, "sid": sid, "side": cls, "beta": b, **{x: r[x] for x in ("net", "gross", "close", "hold", "cap")},
                             "ctl": float(np.mean(cn)) if cn else np.nan, "ctl_close": float(np.mean(cc)) if cc else np.nan,
                             "ctl_dur": float(np.mean(cd)) if cd else np.nan})
        if j % 100 == 0:
            print(d, "pool", len(pool), "cands", len(cands), "trades", len(rows), f"{time.time() - t0:.0f}s", flush=True)
    tr = pd.DataFrame(rows)
    tr.to_csv(os.path.join(RES, "sig_stocks_trades.csv.gz"), index=False, compression="gzip")
    out = {"plan": "research/force/PLAN-sig.md", "cost": COST_ST,
           "data": {"stocks": len(st), "days": len(evd), "first": evd[0], "last": evd[-1],
                    "avg_pool": float(np.mean(n_pool)) if n_pool else 0, "avg_list_sig": float(np.mean(n_list)) if n_list else 0}}
    for v in ("B", "noB"):
        for side in ("strong", "weak"):
            t = tr[(tr["var"] == v) & (tr.side == side)] if len(tr) else tr
            out[f"{v}_{side}"] = st_stat(t)
    json.dump(out, open(os.path.join(RES, "sig_stocks.json"), "w"), ensure_ascii=False, indent=1, default=float)
    print("done", f"{time.time() - t0:.0f}s")


def st_boot(diff, months):
    diff, months = np.asarray(diff, float), np.asarray(months)
    if len(diff) < 30:
        return None
    ug = np.unique(months)
    ii = {g: np.where(months == g)[0] for g in ug}
    vals = []
    for _ in range(N_BOOT):
        pk = RNG.choice(ug, size=len(ug), replace=True)
        vals.append(diff[np.concatenate([ii[g] for g in pk])].mean())
    vals = np.array(vals)
    lo, hi = np.quantile(vals, [0.025, 0.975])
    return {"est": float(diff.mean()), "lo": float(lo), "hi": float(hi), "p": float(max(2 * min((vals <= 0).mean(), (vals >= 0).mean()), 1 / N_BOOT))}


def st_stat(t: pd.DataFrame) -> dict:
    if not len(t):
        return {"n": 0}
    out = {}
    for tag, rc, cc in (("main", "net", "ctl"), ("close", "close", "ctl_close"), ("dur", "net", "ctl_dur")):
        u = t[np.isfinite(t[rc]) & np.isfinite(t[cc])]
        diff = (u[rc] - u[cc]).to_numpy()
        h1, h2 = u[u.date < "20210101"], u[u.date >= "20210101"]
        out[tag] = {"n": int(len(u)), "win": float((u[rc] > 0).mean()), "avg": float(u[rc].mean()), "ctl": float(u[cc].mean()),
                    "beat": float((diff > 0).mean()),
                    "d_h1": float((h1[rc] - h1[cc]).mean()) if len(h1) else None, "d_h2": float((h2[rc] - h2[cc]).mean()) if len(h2) else None,
                    "boot": st_boot(diff, u.date.str[:6].to_numpy())}
    m = out["main"]
    u = t[np.isfinite(t.ctl)]
    m.update(gross=float(u.gross.mean()), ctl_gross=float((u.ctl + COST_ST).mean()), **hold_stats(t),
             by_year={y: {"n": int(len(g)), "diff": float((g.net - g.ctl).mean()), "avg": float(g.net.mean())} for y, g in u.groupby(u.date.str[:4])})
    return out


# ── 合在一起：BH、判定、報告 ────────────────────────────────────────────────
def bh(pv: dict) -> dict:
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


def verdict(n, est_b, avg, h1, h2, q):
    if not n or n < 30 or not est_b:
        return "△"
    if est_b["hi"] < 0:
        return "✗"
    if est_b["est"] > 0 and est_b["lo"] > 0 and q is not None and q < 0.05 and avg > 0 and (h1 or 0) > 0 and (h2 or 0) > 0:
        return "✅"
    return "△"


def pct(v, nd=2):
    return "—" if v is None or (isinstance(v, float) and not np.isfinite(v)) else f"{v * 100:+.{nd}f}%"


def ci(b):
    return f"{pct(b['est'])}（{pct(b['lo'])}～{pct(b['hi'])}）" if b else "筆數太少"


def report():
    pi = os.path.join(RES, "sig_index.json")
    ps = os.path.join(RES, "sig_stocks.json")
    I = json.load(open(pi)) if os.path.exists(pi) else {}
    S = json.load(open(ps)) if os.path.exists(ps) else {}
    tests = {"G1": ("加權做空", I.get("twii_short")), "G2": ("加權做多", I.get("twii_long")),
             "G3": ("股票稍強做多", (S.get("B_strong") or {}).get("main")), "G4": ("股票稍弱做空", (S.get("B_weak") or {}).get("main"))}
    pv = {k: (v[1]["boot"]["p"] if v[1] and v[1].get("boot") else None) for k, v in tests.items()}
    qs = bh(pv)
    summ = {"plan": "research/force/PLAN-sig.md", "tests": {}}
    L = ["# 出現訊號才進場、出現反向訊號就出場 回測報告（B186，程式產生）", "",
         "規則見 PLAN-sig.md（跑之前 commit）。進場＝在 B 的位置（股票再加：在比大盤稍強／稍弱清單上）出現同方向訊號（跳空、長紅／長黑、錘子線任一），隔天開盤進；"
         "出場＝進場後第一次出現反方向訊號，隔天開盤出。沒有停損、沒有固定天數、沒有固定 % 目標（防呆上限 60 天）。",
         "對照＝隨便進場（大盤：同一年隨便一天；股票：同一天、同波動組隨便一檔），出場規則一樣，每筆配 5 筆。", ""]
    if I:
        L.append(f"加權 {I['data']['twii']['first']}～{I['data']['twii']['last']}、台指期 {I['data']['tx']['first']}～{I['data']['tx']['last']}；扣來回 0.02%。")
    if S:
        dd = S["data"]
        L.append(f"股票 {dd['stocks']} 檔、{dd['first']}～{dd['last']} 每天看（{dd['days']} 天），平均每天股票池 {dd['avg_pool']:.0f} 檔、"
                 f"在清單上又出訊號的平均 {dd['avg_list_sig']:.1f} 檔；扣來回 0.585%。")
    L += ["", "## 主要檢定（4 個一起 BH）", "",
          "| 代號 | 做法 | 筆數 | 賺錢的比例 | 每筆平均（扣成本） | 不扣成本 | 隨便進場 | 差（95% 區間） | 前／後半的差 | 抱幾天（中位數／平均） | q | 判定 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, (nm, t) in tests.items():
        if not t or not t.get("n"):
            L.append(f"| {k} | {nm} | （還沒跑） |" + " |" * 9)
            continue
        q = qs.get(k)
        if k in ("G1", "G2"):
            h1, h2 = t["d_h1"], t["d_h2"]
            vd = verdict(t["n"], t["boot"], t["avg"], h1, h2, q)
            L.append(f"| {k} | {nm} | {t['n']} | {t['win']:.0%} | {pct(t['avg'], 3)}（{t['avg_pts']:+,.0f} 點） | {pct(t['gross'], 3)} | {pct(t['rand'], 3)} "
                     f"| {ci(t['boot'])} | {pct(h1)}／{pct(h2)} | {t['hold_med']:.0f}／{t['hold_mean']:.1f} 天 | {'' if q is None else f'{q:.3f}'} | {vd} |")
        else:
            h1, h2 = t["d_h1"], t["d_h2"]
            vd = verdict(t["n"], t["boot"], t["avg"], h1, h2, q)
            L.append(f"| {k} | {nm} | {t['n']} | {t['win']:.0%} | {pct(t['avg'], 3)} | {pct(t['gross'], 3)} | {pct(t['ctl'], 3)} "
                     f"| {ci(t['boot'])} | {pct(h1)}／{pct(h2)} | {t['hold_med']:.0f}／{t['hold_mean']:.1f} 天 | {'' if q is None else f'{q:.3f}'} | {vd} |")
        summ["tests"][k] = {"name": nm, "q": q, "verdict": vd, "n": t["n"]}
    L += ["", "## 非主要（只當線索）", ""]
    if I:
        L += ["### 大盤：出場方式、對照方式、台指期", "",
              "| 做法 | 筆數 | 賺錢的比例 | 每筆平均 | 每筆點數 | 總點數 | 最大回落（點） | 對照 | 差（95% 區間） | 抱幾天（中位數／平均） | 碰到 60 天上限 |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
        for mk, mn in (("twii", "加權"), ("tx", "台指期")):
            for sd, sn in (("short", "做空"), ("long", "做多")):
                t = I.get(f"{mk}_{sd}")
                if not t or not t.get("n"):
                    continue
                base = f"| {mn}{sn}"
                L.append(f"{base}・隔天開盤出 | {t['n']} | {t['win']:.0%} | {pct(t['avg'], 3)} | {t['avg_pts']:+,.0f} | {t['sum_pts']:+,.0f} | {t['mdd_pts']:,.0f} "
                         f"| {pct(t['rand'], 3)} | {ci(t['boot'])} | {t['hold_med']:.0f}／{t['hold_mean']:.1f} | {t['n_cap']} |")
                c = t["close"]
                L.append(f"{base}・訊號那天收盤就出 | {c['n']} | {c['win']:.0%} | {pct(c['avg'], 3)} | {c['avg_pts']:+,.0f} | {c['sum_pts']:+,.0f} | {c['mdd_pts']:,.0f} "
                         f"| {pct(c['rand'], 3)} | {ci(c['boot'])} | | |")
                L.append(f"{base}・對照改成隨便進場抱一樣多天 | {t['n']} | | {pct(t['avg'], 3)} | | | | {pct(t['dur']['rand'], 3)} | {ci(t['dur']['boot'])} | | |")
        L += ["", "### 加權每年（主要那兩個，每筆平均扣成本）", "", "| 年 | 做空筆數 | 做空每筆 | 做多筆數 | 做多每筆 |", "|---|---|---|---|---|"]
        ys = sorted(set(I["twii_short"]["by_year"]) | set(I["twii_long"]["by_year"]))
        for y in ys:
            a, b = I["twii_short"]["by_year"].get(y, {}), I["twii_long"]["by_year"].get(y, {})
            L.append(f"| {y} | {a.get('n', 0)} | {pct(a.get('avg'), 3)} | {b.get('n', 0)} | {pct(b.get('avg'), 3)} |")
    if S:
        L += ["", "### 股票：出場方式、對照方式、不要求 B 的位置", "",
              "| 做法 | 筆數 | 賺錢的比例 | 每筆平均（扣成本） | 對照 | 差（95% 區間） | 贏對照的比例 | 前／後半的差 |", "|---|---|---|---|---|---|---|---|"]
        for v, vn in (("B", "B 的位置＋訊號"), ("noB", "不看 B 的位置（在清單上＋訊號）")):
            for sd, sn in (("strong", "稍強做多"), ("weak", "稍弱做空")):
                t = S.get(f"{v}_{sd}") or {}
                for tag, tn in (("main", "隔天開盤出"), ("close", "訊號那天收盤出"), ("dur", "對照抱一樣多天")):
                    u = t.get(tag)
                    if not u or not u.get("n"):
                        continue
                    L.append(f"| {sn}・{vn}・{tn} | {u['n']} | {u['win']:.0%} | {pct(u['avg'], 3)} | {pct(u['ctl'], 3)} | {ci(u['boot'])} | {u['beat']:.0%} "
                             f"| {pct(u['d_h1'])}／{pct(u['d_h2'])} |")
        for sd, sn in (("strong", "稍強做多"), ("weak", "稍弱做空")):
            m = (S.get(f"B_{sd}") or {}).get("main") or {}
            if m.get("by_year"):
                L += ["", f"### 股票{sn}（B 的位置＋訊號）每年", "", "| 年 | 筆數 | 每筆（扣成本） | 差（真 − 隨便進場） |", "|---|---|---|---|"]
                L += [f"| {y} | {v['n']} | {pct(v['avg'], 3)} | {pct(v['diff'], 3)} |" for y, v in m["by_year"].items()]
    open(os.path.join(HERE, "REPORT-sig.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    json.dump(summ, open(os.path.join(RES, "sig_summary.json"), "w"), ensure_ascii=False, indent=1, default=float)
    print("\n".join(L))


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "report"
    if mode == "index":
        run_index()
    elif mode == "stocks":
        run_stocks(sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "data"), sys.argv[3] if len(sys.argv) > 3 else "20160101")
    report()
