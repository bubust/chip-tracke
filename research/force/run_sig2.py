"""B186 第二版出場：反彈（下跌）出一段以後，第一個反向訊號才出場（規則 research/force/PLAN-sig.md「第二版出場」，跑之前 commit 14dfde5）
python research/force/run_sig2.py index            → results/sig2_index.json、sig2_index_trades.csv（本機；要 data/twii_d.csv、tx_d.csv）
python research/force/run_sig2.py stocks [資料夾] [起日] → results/sig2_stocks.json、sig2_stocks_trades.csv.gz（GitHub Actions）
python research/force/run_sig2.py report           → BH → REPORT-sig2.md、results/sig2_summary.json"""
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
CAP, NCTRL, N_BOOT = S.CAP, S.NCTRL, S.N_BOOT
COST_IX, COST_ST = S.COST_IX, S.COST_ST
RNG = np.random.default_rng(20261215)


def rb_exit(o, h, l, c, th, sigopp, t: int, side: int, ext: float, mode: str = "sig", top=None, stop=None):
    """第 t 天收盤後進場（t+1 開盤）。ext＝起算的最低點（做多；做空＝最高點）：真交易＝B，隨便進場＝第 t 天的最低／最高價。
    mode：sig＝收盤離進場後最低點 ≥ θ（反彈出一段）以後，第一個反向訊號隔天開盤出（主要）；
          top＝收盤過前高（做空＝破前低）以後第一個反向訊號；now＝反彈出一段就隔天開盤出。
    stop＝收盤跌破這個價（做空＝站上）隔天開盤出（非主要 c）。60 天上限 t+60 收盤出。
    回 (出場價, 抱幾天, 碰到上限, 出場那天位置, 出場前破過 ext, 怎麼出的) 或 None（資料不夠）"""
    n = len(c)
    m, q, broke = ext, False, False
    last = min(t + CAP, n - 2)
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
            if mode == "top":
                q = side * (c[j] - top) > 0
            else:
                q = bool(c[j] >= m * (1 + th[j])) if side > 0 else bool(c[j] <= m * (1 - th[j]))
            if q and mode == "now":
                return float(o[j + 1]), j - t, False, j + 1, broke, "now"
        if q and sigopp[j]:
            return float(o[j + 1]), j - t, False, j + 1, broke, "sig"
    e = t + CAP
    if e < n and last == e:
        return float(c[e]), CAP, True, e, broke, "cap"
    return None


def pr(side, e, px, cost):
    return side * (px - e) / e - cost


# ── 大盤 ───────────────────────────────────────────────────────────────────
def run_index():
    import run as R
    os.makedirs(RES, exist_ok=True)
    out, all_tr = {"plan": "research/force/PLAN-sig.md（第二版出場）", "cost": COST_IX}, []
    for mk, fn in (("twii", "twii_d.csv"), ("tx", "tx_d.csv")):
        x = R.load(fn)
        o, h, l, c = x["o"], x["h"], x["l"], x["c"]
        th = F.theta(h, l, c)
        cand = R.scan(x)
        dates, n = x["dates"], x["n"]
        years = np.array([d[:4] for d in dates])
        out.setdefault("data", {})[mk] = {"first": dates[0], "last": dates[-1], "bars": int(n), "theta_now": float(th[-1])}
        for side in (-1, 1):
            so = F.hers_arr(o, h, l, c, -side)
            rows, busy = [], -1
            for t in sorted(cand):
                st, sg = cand[t]
                if t < busy or st["s"] != side or not R.hers(sg):
                    continue
                r = rb_exit(o, h, l, c, th, so, t, side, st["B"], "sig")
                if r is None:
                    continue
                e = float(o[t + 1])
                va = rb_exit(o, h, l, c, th, so, t, side, st["B"], "top", top=st["L"])
                vb = rb_exit(o, h, l, c, th, so, t, side, st["B"], "now")
                vc = rb_exit(o, h, l, c, th, so, t, side, st["B"], "sig", stop=st["B"])
                rows.append({"t": t, "date": dates[t], "s": side, "entry": e, "exit": r[0], "hold": r[1], "cap": r[2], "broke": r[4],
                             "how": r[5], "B": st["B"], "top": st["L"], "sigs": "+".join(sg),
                             "ret": pr(side, e, r[0], COST_IX), "gross": pr(side, e, r[0], 0), "pts": side * (r[0] - e),
                             **{f"{k}_{f}": (v[i] if v else np.nan) for k, v in (("a", va), ("b", vb), ("c", vc)) for f, i in (("px", 0), ("hold", 1), ("cap", 2))}})
                busy = r[3] if r[3] > t else t + 1
            tr = pd.DataFrame(rows)
            key = f"{mk}_{'short' if side < 0 else 'long'}"
            if not len(tr):
                out[key] = {"n": 0}
                continue
            tr["year"], tr["month"] = tr.date.str[:4], tr.date.str[:7]
            for k in ("a", "b", "c"):
                tr[f"{k}_ret"] = np.where(tr[f"{k}_px"].notna(), side * (tr[f"{k}_px"] - tr.entry) / tr.entry - COST_IX, np.nan)
                tr[f"{k}_pts"] = side * (tr[f"{k}_px"] - tr.entry)
            ctl = {k: [] for k in ("sig", "dur", "a_dur", "b", "c")}
            for _, r in tr.iterrows():
                pool = np.where((years == r.year) & (np.arange(n) >= R.START) & (np.arange(n) < n - 2))[0]
                for t0 in RNG.choice(pool, size=NCTRL, replace=True):
                    t0 = int(t0)
                    e = float(o[t0 + 1])
                    ext = float(l[t0] if side > 0 else h[t0])
                    mo = dates[t0][:7]
                    for k, v in (("sig", rb_exit(o, h, l, c, th, so, t0, side, ext, "sig")),
                                 ("b", rb_exit(o, h, l, c, th, so, t0, side, ext, "now")),
                                 ("c", rb_exit(o, h, l, c, th, so, t0, side, ext, "sig", stop=ext))):
                        if v is not None:
                            ctl[k].append({"ret": pr(side, e, v[0], COST_IX), "month": mo, "hold": v[1]})
                    dd = S.dur_exit(o, c, t0, int(r.hold), bool(r.cap))
                    if dd is not None:
                        ctl["dur"].append({"ret": pr(side, e, dd, COST_IX), "month": mo})
                    if np.isfinite(r.a_px):
                        da = S.dur_exit(o, c, t0, int(r.a_hold), bool(r.a_cap))
                        if da is not None:
                            ctl["a_dur"].append({"ret": pr(side, e, da, COST_IX), "month": mo})
            ctl = {k: pd.DataFrame(v) for k, v in ctl.items()}
            s = R.summ(tr)
            cs = ctl["sig"]
            c1, c2 = cs[cs.month < R.HALF[:7]], cs[cs.month >= R.HALF[:7]]
            s.update(S.hold_stats(tr), gross=float(tr.gross.mean()), rand=float(cs.ret.mean()), rand_hold=float(cs.hold.mean()),
                     n_broke=int(tr.broke.sum()), how={k: int(v) for k, v in tr.how.value_counts().items()},
                     d_h1=(s["h1"] - float(c1.ret.mean())) if s.get("h1") is not None and len(c1) else None,
                     d_h2=(s["h2"] - float(c2.ret.mean())) if s.get("h2") is not None and len(c2) else None,
                     by_year={y: {"n": int(len(g)), "avg": float(g.ret.mean()), "pts": float(g.pts.sum())} for y, g in tr.groupby("year")})
            b = R.boot(tr.ret.to_numpy(), cs.ret.to_numpy(), tr.month.to_numpy(), cs.month.to_numpy())
            ex = {"dur": {"rand": float(ctl["dur"].ret.mean()),
                          "boot": R.boot(tr.ret.to_numpy(), ctl["dur"].ret.to_numpy(), tr.month.to_numpy(), ctl["dur"].month.to_numpy())}}
            for k, ck in (("a", "a_dur"), ("b", "b"), ("c", "c")):
                u = tr[tr[f"{k}_ret"].notna()].assign(ret=lambda d_, k=k: d_[f"{k}_ret"], pts=lambda d_, k=k: d_[f"{k}_pts"])
                sk = R.summ(u)
                cc = ctl[ck]
                sk.update(rand=float(cc.ret.mean()) if len(cc) else None, hold_mean=float(u[f"{k}_hold"].mean()) if len(u) else None,
                          hold_med=float(u[f"{k}_hold"].median()) if len(u) else None, n_cap=int(u[f"{k}_cap"].sum()) if len(u) else 0)
                ex[k] = {**sk, "boot": R.boot(u.ret.to_numpy(), cc.ret.to_numpy(), u.month.to_numpy(), cc.month.to_numpy()) if len(u) and len(cc) else None}
            out[key] = {**s, "boot": b, "extra": ex}
            all_tr.append(tr.assign(market=mk))
            print(key, s["n"], f"avg {s['avg']:+.4%}", f"rand {s['rand']:+.4%}", f"hold {s['hold_med']}/{s['hold_mean']:.1f}", b, flush=True)
    if all_tr:
        pd.concat(all_tr).to_csv(os.path.join(RES, "sig2_index_trades.csv"), index=False)
    json.dump(out, open(os.path.join(RES, "sig2_index.json"), "w"), ensure_ascii=False, indent=1, default=float)


# ── 個股 ───────────────────────────────────────────────────────────────────
def st_one(a, k, side, ext, mode="sig", top=None, stop=None):
    r = rb_exit(a["o"], a["h"], a["l"], a["c"], a["th"], a["sig"][-side], k, side, ext, mode, top, stop)
    if r is None:
        return None
    e = a["o"][k + 1]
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
    evd = [d for d in ix["dates"] if d >= start]
    bet = S.betas(ix, st, evd)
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
            cands.append((sid, k, b, cls, side, su if (su and su["s"] == side) else None))
        n_pool.append(len(pool))
        n_list.append(len(cands))
        if not pool or not cands:
            continue
        bs = np.array([p[2] for p in pool])
        qs = np.quantile(bs, [0.2, 0.4, 0.6, 0.8])
        grp = np.searchsorted(qs, bs)
        for sid, k, b, cls, side, su in cands:
            a = st[sid]
            g = int(np.searchsorted(qs, b))
            same = [p for p, gg in zip(pool, grp) if gg == g and p[0] != sid]
            pick = [same[i] for i in RNG.choice(len(same), size=min(NCTRL, len(same)), replace=False)] if same else []
            for v in ("B", "noB"):
                if v == "B" and su is None:
                    continue
                if busy[v].get(sid, "") > d:
                    continue
                ext = su["B"] if v == "B" else float(a["l"][k] if side > 0 else a["h"][k])
                r = st_one(a, k, side, ext)
                if r is None:
                    continue
                busy[v][sid] = a["ds"][r["exit_k"]] if r["exit_k"] < len(a["ds"]) else "99999999"
                row = {"var": v, "date": d, "sid": sid, "side": cls, "beta": b, **{x: r[x] for x in ("net", "gross", "hold", "cap", "broke")}}
                cs, cd = [], []
                for csid, ck, _ in pick:
                    ca = st[csid]
                    cx = float(ca["l"][ck] if side > 0 else ca["h"][ck])
                    x = st_one(ca, ck, side, cx)
                    if x is not None:
                        cs.append(x["net"])
                    dd = S.dur_exit(ca["o"], ca["c"], ck, r["hold"], r["cap"])
                    e = ca["o"][ck + 1]
                    if dd is not None and np.isfinite(dd) and e > 0:
                        cd.append(side * (dd - e) / e - COST_ST)
                row.update(ctl=float(np.mean(cs)) if cs else np.nan, ctl_dur=float(np.mean(cd)) if cd else np.nan)
                if v == "B":                                          # 非主要 a、b、c
                    ra = st_one(a, k, side, ext, "top", top=su["L"])
                    rb = st_one(a, k, side, ext, "now")
                    rc = st_one(a, k, side, ext, "sig", stop=su["B"])
                    ca_, cb_, cc_ = [], [], []
                    for csid, ck, _ in pick:
                        ca = st[csid]
                        cx = float(ca["l"][ck] if side > 0 else ca["h"][ck])
                        e = ca["o"][ck + 1]
                        if ra is not None:
                            dd = S.dur_exit(ca["o"], ca["c"], ck, ra["hold"], ra["cap"])
                            if dd is not None and np.isfinite(dd) and e > 0:
                                ca_.append(side * (dd - e) / e - COST_ST)
                        x = st_one(ca, ck, side, cx, "now")
                        if x is not None:
                            cb_.append(x["net"])
                        x = st_one(ca, ck, side, cx, "sig", stop=cx)
                        if x is not None:
                            cc_.append(x["net"])
                    for nm, rr, cl in (("a", ra, ca_), ("b", rb, cb_), ("c", rc, cc_)):
                        row[f"{nm}_net"] = rr["net"] if rr else np.nan
                        row[f"{nm}_hold"] = rr["hold"] if rr else np.nan
                        row[f"{nm}_ctl"] = float(np.mean(cl)) if cl else np.nan
                rows.append(row)
        if j % 100 == 0:
            print(d, "pool", len(pool), "cands", len(cands), "trades", len(rows), f"{time.time() - t0:.0f}s", flush=True)
    tr = pd.DataFrame(rows)
    tr.to_csv(os.path.join(RES, "sig2_stocks_trades.csv.gz"), index=False, compression="gzip")
    out = {"plan": "research/force/PLAN-sig.md（第二版出場）", "cost": COST_ST,
           "data": {"stocks": len(st), "days": len(evd), "first": evd[0], "last": evd[-1],
                    "avg_pool": float(np.mean(n_pool)) if n_pool else 0, "avg_list_sig": float(np.mean(n_list)) if n_list else 0}}
    for v in ("B", "noB"):
        for side in ("strong", "weak"):
            t = tr[(tr["var"] == v) & (tr.side == side)] if len(tr) else tr
            out[f"{v}_{side}"] = st_stat(t, v == "B")
    json.dump(out, open(os.path.join(RES, "sig2_stocks.json"), "w"), ensure_ascii=False, indent=1, default=float)
    print("done", f"{time.time() - t0:.0f}s")


def st_stat(t: pd.DataFrame, extra: bool) -> dict:
    if not len(t):
        return {"n": 0}
    out = {}
    tags = [("main", "net", "ctl"), ("dur", "net", "ctl_dur")]
    if extra:
        tags += [("a", "a_net", "a_ctl"), ("b", "b_net", "b_ctl"), ("c", "c_net", "c_ctl")]
    for tag, rc, cc in tags:
        u = t[np.isfinite(t[rc]) & np.isfinite(t[cc])]
        diff = (u[rc] - u[cc]).to_numpy()
        h1, h2 = u[u.date < "20210101"], u[u.date >= "20210101"]
        out[tag] = {"n": int(len(u)), "win": float((u[rc] > 0).mean()) if len(u) else None, "avg": float(u[rc].mean()) if len(u) else None,
                    "ctl": float(u[cc].mean()) if len(u) else None, "beat": float((diff > 0).mean()) if len(u) else None,
                    "d_h1": float((h1[rc] - h1[cc]).mean()) if len(h1) else None, "d_h2": float((h2[rc] - h2[cc]).mean()) if len(h2) else None,
                    "boot": S.st_boot(diff, u.date.str[:6].to_numpy())}
        if tag in ("a", "b", "c") and len(u):
            out[tag]["hold_mean"] = float(u[f"{tag}_hold"].mean())
    m = out["main"]
    u = t[np.isfinite(t.ctl)]
    m.update(gross=float(u.gross.mean()), **S.hold_stats(t), n_broke=int(t.broke.sum()),
             by_year={y: {"n": int(len(g)), "diff": float((g.net - g.ctl).mean()), "avg": float(g.net.mean())} for y, g in u.groupby(u.date.str[:4])})
    return out


# ── 報告 ───────────────────────────────────────────────────────────────────
def report():
    ld = lambda f: json.load(open(os.path.join(RES, f))) if os.path.exists(os.path.join(RES, f)) else {}   # noqa: E731
    I, St, I1, S1 = ld("sig2_index.json"), ld("sig2_stocks.json"), ld("sig_index.json"), ld("sig_stocks.json")
    tests = {"H1": ("加權做空", I.get("twii_short")), "H2": ("加權做多", I.get("twii_long")),
             "H3": ("股票稍強做多", (St.get("B_strong") or {}).get("main")), "H4": ("股票稍弱做空", (St.get("B_weak") or {}).get("main"))}
    qs = S.bh({k: (v[1]["boot"]["p"] if v[1] and v[1].get("boot") else None) for k, v in tests.items()})
    pct, ci = S.pct, S.ci
    summ = {"plan": "research/force/PLAN-sig.md（第二版出場）", "tests": {}}
    L = ["# 回檔無力出訊號進場、反彈出一段以後出反向訊號才出場 回測報告（B186，程式產生）", "",
         "規則見 PLAN-sig.md「第二版出場」（跑之前 commit）。進場＝前一段是漲段、回檔只回 0.382～0.9 倍、在回檔低點附近出現多方訊號（跳空、長紅、錘子線任一），隔天開盤買"
         "（股票再加：在比大盤稍強清單上）；出場＝收盤比進場後的最低點高出一段（θ＝切段同一把尺，跟著波動變）以後，第一次出現空方訊號，隔天開盤賣。做空完全反過來。",
         "沒有停損、沒有固定天數、沒有固定 % 目標（防呆上限 60 天）。對照＝隨便進場（大盤：同一年隨便一天；股票：同一天、同波動組隨便一檔）、出場規則一樣，每筆配 5 筆。", ""]
    if I:
        L.append(f"加權 {I['data']['twii']['first']}～{I['data']['twii']['last']}（現在 θ≈{I['data']['twii']['theta_now']:.1%}）、"
                 f"台指期 {I['data']['tx']['first']}～{I['data']['tx']['last']}；扣來回 0.02%。")
    if St:
        dd = St["data"]
        L.append(f"股票 {dd['stocks']} 檔、{dd['first']}～{dd['last']} 每天看，平均每天股票池 {dd['avg_pool']:.0f} 檔；扣來回 0.585%。")
    L += ["", "## 主要檢定（4 個一起 BH）", "",
          "| 代號 | 做法 | 筆數 | 賺錢的比例 | 每筆平均（扣成本） | 不扣成本 | 隨便進場 | 差（95% 區間） | 前／後半的差 | 抱幾天（中位數／平均） | 出場前破過 B | q | 判定 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, (nm, t) in tests.items():
        if not t or not t.get("n"):
            L.append(f"| {k} | {nm} | （還沒跑） |" + " |" * 10)
            continue
        q = qs.get(k)
        rnd = t["rand"] if k in ("H1", "H2") else t["ctl"]
        nb = t.get("n_broke", (St.get("B_strong" if k == "H3" else "B_weak") or {}).get("main", {}).get("n_broke"))
        vd = S.verdict(t["n"], t["boot"], t["avg"], t["d_h1"], t["d_h2"], q)
        pts = f"（{t['avg_pts']:+,.0f} 點）" if "avg_pts" in t else ""
        L.append(f"| {k} | {nm} | {t['n']} | {t['win']:.0%} | {pct(t['avg'], 3)}{pts} | {pct(t['gross'], 3)} | {pct(rnd, 3)} | {ci(t['boot'])} "
                 f"| {pct(t['d_h1'])}／{pct(t['d_h2'])} | {t['hold_med']:.0f}／{t['hold_mean']:.1f} 天 | {nb} 筆 | {'' if q is None else f'{q:.3f}'} | {vd} |")
        summ["tests"][k] = {"name": nm, "q": q, "verdict": vd, "n": t["n"]}
    if I:
        L += ["", "## 大盤細節", "",
              "| 做法 | 筆數 | 賺錢的比例 | 每筆平均 | 每筆點數 | 總點數 | 最大回落（點） | 對照 | 差（95% 區間） | 抱幾天（中位數／平均） | 碰到 60 天上限 |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
        vn = {"a": "(a) 過前高（破前低）才看訊號｜對照＝隨便進場抱一樣多天", "b": "(b) 反彈出一段就出（不等訊號）", "c": "(c) 加停損：收盤破 B 就出"}
        for mk, mn in (("twii", "加權"), ("tx", "台指期")):
            for sd, sn in (("short", "做空"), ("long", "做多")):
                t = I.get(f"{mk}_{sd}")
                if not t or not t.get("n"):
                    continue
                L.append(f"| **{mn}{sn}（主要做法）** | {t['n']} | {t['win']:.0%} | {pct(t['avg'], 3)} | {t['avg_pts']:+,.0f} | {t['sum_pts']:+,.0f} | {t['mdd_pts']:,.0f} "
                         f"| {pct(t['rand'], 3)} | {ci(t['boot'])} | {t['hold_med']:.0f}／{t['hold_mean']:.1f} | {t['n_cap']} |")
                d_ = t["extra"]["dur"]
                L.append(f"| {mn}{sn}・對照改成隨便進場抱一樣多天 | {t['n']} | | {pct(t['avg'], 3)} | | | | {pct(d_['rand'], 3)} | {ci(d_['boot'])} | | |")
                for k in ("a", "b", "c"):
                    u = t["extra"][k]
                    if not u.get("n"):
                        continue
                    L.append(f"| {mn}{sn}・{vn[k]} | {u['n']} | {u['win']:.0%} | {pct(u['avg'], 3)} | {u['avg_pts']:+,.0f} | {u['sum_pts']:+,.0f} | {u['mdd_pts']:,.0f} "
                             f"| {pct(u['rand'], 3)} | {ci(u['boot'])} | {u['hold_med']:.0f}／{u['hold_mean']:.1f} | {u['n_cap']} |")
        L += ["", "### 加權每年（主要做法，扣成本）", "", "| 年 | 做空筆數 | 做空每筆 | 做空總點數 | 做多筆數 | 做多每筆 | 做多總點數 |", "|---|---|---|---|---|---|---|"]
        for y in sorted(set(I["twii_short"]["by_year"]) | set(I["twii_long"]["by_year"])):
            a, b = I["twii_short"]["by_year"].get(y, {}), I["twii_long"]["by_year"].get(y, {})
            L.append(f"| {y} | {a.get('n', 0)} | {pct(a.get('avg'), 3)} | {a.get('pts', 0):+,.0f} | {b.get('n', 0)} | {pct(b.get('avg'), 3)} | {b.get('pts', 0):+,.0f} |")
    if St:
        L += ["", "## 股票細節", "", "| 做法 | 筆數 | 賺錢的比例 | 每筆平均（扣成本） | 對照 | 差（95% 區間） | 贏對照的比例 | 前／後半的差 |", "|---|---|---|---|---|---|---|---|"]
        tn = {"main": "主要做法", "dur": "對照改成隨便進場抱一樣多天", "a": "(a) 過前高才看訊號（對照抱一樣多天）", "b": "(b) 反彈出一段就出", "c": "(c) 加停損：收盤破 B"}
        for v, vv in (("B", ""), ("noB", "・不看 B 的位置（在清單上＋訊號）")):
            for sd, sn in (("strong", "稍強做多"), ("weak", "稍弱做空")):
                t = St.get(f"{v}_{sd}") or {}
                for tag in ("main", "dur", "a", "b", "c"):
                    u = t.get(tag)
                    if not u or not u.get("n"):
                        continue
                    L.append(f"| {sn}{vv}・{tn[tag]} | {u['n']} | {u['win']:.0%} | {pct(u['avg'], 3)} | {pct(u['ctl'], 3)} | {ci(u['boot'])} | {u['beat']:.0%} "
                             f"| {pct(u['d_h1'])}／{pct(u['d_h2'])} |")
        for sd, sn in (("strong", "稍強做多"), ("weak", "稍弱做空")):
            m = (St.get(f"B_{sd}") or {}).get("main") or {}
            if m.get("by_year"):
                L += ["", f"### 股票{sn}每年", "", "| 年 | 筆數 | 每筆（扣成本） | 差（真 − 隨便進場） |", "|---|---|---|---|"]
                L += [f"| {y} | {v['n']} | {pct(v['avg'], 3)} | {pct(v['diff'], 3)} |" for y, v in m["by_year"].items()]
    L += ["", "## 第一版出場（太早出，只當對照）", "",
          "第一版是「進場後一出現反向訊號就出」：訊號一半以上的日子都會出現，所以抱的天數中位數 1 天、反彈還沒出來就出場了，不是用戶的意思（REPORT-sig.md）。", ""]
    for k, nm in (("twii_short", "加權做空"), ("twii_long", "加權做多")):
        t = I1.get(k)
        if t and t.get("n"):
            L.append(f"- {nm}：{t['n']} 筆、每筆 {pct(t['avg'], 3)}、隨便進場 {pct(t['rand'], 3)}、差 {ci(t['boot'])}、抱中位數 {t['hold_med']:.0f} 天")
    for k, nm in (("B_strong", "股票稍強做多"), ("B_weak", "股票稍弱做空")):
        t = (S1.get(k) or {}).get("main")
        if t and t.get("n"):
            L.append(f"- {nm}：{t['n']} 筆、每筆 {pct(t['avg'], 3)}、隨便進場 {pct(t['ctl'], 3)}、差 {ci(t['boot'])}、抱中位數 {t['hold_med']:.0f} 天")
    open(os.path.join(HERE, "REPORT-sig2.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    json.dump(summ, open(os.path.join(RES, "sig2_summary.json"), "w"), ensure_ascii=False, indent=1, default=float)
    print("\n".join(L))


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "report"
    if mode == "index":
        run_index()
    elif mode == "stocks":
        run_stocks(sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "data"), sys.argv[3] if len(sys.argv) > 3 else "20160101")
    report()
