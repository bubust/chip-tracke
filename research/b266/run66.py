"""B266 主程式：python run66.py [old]　→ results/res[_old].json、data/tr[_old].csv。規則見 PLAN.md"""
from kit66 import *
import json, time
W, DEV, NAMES, t00 = .6, .03, ("S0", "S1", "S2", "S3", "S4", "S5"), time.time()
m = world(); RNG = np.random.default_rng(266); F = pd.DataFrame(m.C).ffill().to_numpy()
def peers(m, t, c, w, q):
    """→ {找法: (同伴的欄 n×k, 找得到嗎, 平均相關)}"""
    same = (m.sec[w][:, None] == m.sec[q][None]) & (m.sec[w] != "")[:, None]; n = np.arange(len(w)); out = {}
    cs = np.where(same, c, -1); a = cs.argmax(1); b = c.argmax(1); ra, rb = cs[n, a], c[n, b]
    out["S0"], out["S1"], out["S2"], out["S3"] = (q[a][:, None], ra >= .6, ra), (q[a][:, None], ra >= .5, ra), (q[b][:, None], rb >= .6, rb), (q[b][:, None], rb >= .5, rb)
    for k, add, lo in (("S4", 0., .5), ("S5", .1, .45)):
        o = np.argpartition(-(c + add * same), 5, 1)[:, :5]; r = np.take_along_axis(c, o, 1).mean(1); out[k] = (q[o], r >= lo, r)
    return out
def basket(p, a, z):
    """同伴（一檔或五檔平均）a～z 天的累積指數，a 那天＝1；p＝n×k → n×天"""
    R = np.nan_to_num(m.R[a + 1:z + 1][:, p]).mean(2); return np.vstack([np.ones(p.shape[0]), np.cumprod(1 + R, 0)]).T
def devs(s, p, t):
    """處置股 ÷ 同伴 跟 60 天平均差多少；一檔就跟 B247 一樣直接用股價比"""
    A = m.C[t - 59:t + 1][:, s].T; q = A / (m.C[t - 59:t + 1][:, p[:, 0]].T if p.shape[1] == 1 else basket(p, t - 59, t))
    with np.errstate(all="ignore"): return q[:, -1] / np.nanmean(q, 1) - 1
def dev1(s, p, t): return float(devs(np.array([s]), p[None], t)[0])
def trade(s, p, i, fr):
    """→ 出場那天、雙刀淨報酬、只買淨報酬"""
    e, f = m.O[i, s], m.O[i, p]
    if not np.isfinite(e) or m.up_open[i, s] or not np.isfinite(f).any() or (len(p) == 1 and m.dn_open[i, p[0]]): return None
    x = fr
    for d in range(i, min(fr, m.T) - 1):
        if dev1(s, p, d) >= 0: x = d + 1; break
    x = B.nxt(lambda d, k: not np.isfinite(m.O[d, k]) or m.lock_dn[d, k] or (len(p) == 1 and (not np.isfinite(m.O[d, p[0]]) or m.lock_up[d, p[0]])), x, s, m.T)
    if x is None: return None
    a = m.O[x, s] / e - 1; b = float(np.nanmean(np.where(np.isfinite(m.O[x, p]), m.O[x, p], F[x, p]) / f - 1)); return x, W * a + (1 - W) * -b - B.COST - (1 - W) * B.SHORT, a - B.COST
need = {}
for r in m.ev.itertuples():
    if r.i0 < 66 or not m.pool[r.i0 - 1, r.s] or not m.sec[r.s]: continue
    for t in range(r.i0 + 1, min(r.i1, m.T - 1)): need.setdefault(t, []).append(r)
seen, rows, alike, nochp = set(), [], [], []
for t in sorted(need):
    w, q, c = corr_day(m, t); P = peers(m, t, c, w, q); pos = {int(s): k for k, s in enumerate(w)}; ctl = {}
    for r in need[t]:
        k = pos.get(r.s); i = t + 1; fr = int(m.free[r.i0, r.s])
        if k is None or i >= fr or not np.isfinite(m.O[i, r.s]): continue
        has0 = bool(P["S0"][1][k])
        for nm in NAMES:
            p, ok, rr = (z[k] for z in P[nm])
            if not ok: continue
            if t == r.i0 + 1 and t + 11 < m.T:
                x, y = np.nan_to_num(m.R[t + 1:t + 11, r.s]), np.nan_to_num(m.R[t + 1:t + 11][:, p]).mean(1); alike.append((nm, has0, float(rr), float(x @ y), float(x @ x), float(y @ y), m.dates[t]))
            if nm != "S0" and has0: continue
            d = dev1(r.s, p, t); key = (nm, r.Index)
            if t == r.i0 + 1 and not d < -DEV:
                z = trade(r.s, p, i, fr)
                if z: nochp.append((nm, m.dates[i], z[2]))
            if key in seen or not d < -DEV: continue
            z = trade(r.s, p, i, fr)
            if not z: continue
            seen.add(key)
            if nm not in ctl:
                g = np.where(P[nm][1] & ~m.disp[t][w] & ~m.disp[i][w])[0]; dv = devs(w[g], P[nm][0][g], t); ctl[nm] = g[dv < -DEV]
            g = ctl[nm]; g = RNG.choice(g, min(len(g), 25), replace=False) if len(g) else g; x, v, u = z[0], [], []
            for h in g:
                s2, p2 = w[h], P[nm][0][h]; a, b = m.O[x, s2] / m.O[i, s2] - 1, np.nanmean(m.O[x, p2] / m.O[i, p2] - 1)
                if np.isfinite(a) and np.isfinite(b): v.append(W * a - (1 - W) * b - B.COST - (1 - W) * B.SHORT); u.append(a - B.COST)
                if len(v) == 5: break
            rows.append((nm, r.stock_id, m.dates[i], x - i, d, float(rr), z[1], z[2], np.mean(v) if v else np.nan, np.mean(u) if u else np.nan))
D = pd.DataFrame(rows, columns="m sid date hold dev corr net buy ctl ctlb".split()); os.makedirs(os.path.join(HERE, "results"), exist_ok=True); D.to_csv(os.path.join(HERE, "data", f"tr{B.TAIL}.csv"), index=False)
A = pd.DataFrame(alike, columns="m has0 r xy xx yy date".split()); N = pd.DataFrame(nochp, columns="m date buy".split()); res = {}
f = lambda v: f"{(v > 0).mean():.0%} {v.mean():+.2%}"
for seg, a, z in ((("旁證 2012～2020", "2012", "2021"),) if B.MODE else (("找", "2021", "2024"), ("考", "2024", "2027"))):
    if seg == "考" and "看" not in sys.argv: print("考的那段還沒開（加「看」才開）"); continue
    print("══", seg)
    for nm in NAMES:
        g = D[(D.m == nm) & (D.date >= a) & (D.date < z)]; h = A[(A.m == nm) & (A.date >= a) & (A.date < z)]; e = h if nm == "S0" else h[~h.has0]; n = N[(N.m == nm) & (N.date >= a) & (N.date < z)]
        if len(g) < 5: print(nm, len(g), "太少"); continue
        k = g.dropna(subset=["ctl"]); df = (k.net - k.ctl).to_numpy(); ym = k.date.str[:6].to_numpy(); lo, hi, p = B.boot(df, ym); db = (k.buy - k.ctlb).to_numpy(); lb, hb, _ = B.boot(db, ym); al = np.sum(e.xy) / np.sqrt(np.sum(e.xx) * np.sum(e.yy))
        res[f"{seg}|{nm}"] = {"n": len(g), "win": float((g.net > 0).mean()), "net": float(g.net.mean()), "ctl": float(k.ctl.mean()), "diff": float(df.mean()), "lo": lo, "hi": hi, "p": p, "buy": float(g.buy.mean()), "buywin": float((g.buy > 0).mean()), "bdiff": float(db.mean()), "blo": lb, "worst": float(g.net.min()), "alike": float(al), "yr": {y: [len(v), float(v.net.mean())] for y, v in g.groupby(g.date.str[:4])}}
        print(f"{nm} 找得到 {len(e):4d} 次、挑時像 {e.r.mean():.2f} 之後 10 天像 {al:.2f}｜雙刀 {len(g):4d} 筆 {f(g.net)}（對照 {f(k.ctl)}）差 {df.mean():+.2%}（{lo:+.2%}～{hi:+.2%}）最慘 {g.net.min():+.0%}｜只買 {f(g.buy)}（對照 {f(k.ctlb)}）差下限 {lb:+.2%}｜不便宜時第 2 天買 {len(n)} 筆 {f(n.buy)}｜年 {({y[2:]: (len(v), round(v.net.mean() * 100, 1)) for y, v in g.groupby(g.date.str[:4])})}")
json.dump(res, open(os.path.join(HERE, "results", f"res{B.TAIL}{'_看' if '看' in sys.argv else ''}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1); print("秒", round(time.time() - t00))
