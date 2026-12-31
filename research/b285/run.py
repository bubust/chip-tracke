"""B285 假跌破新舊定義、假突破：規則見 PLAN-B285.md。python research/b285/run.py → results/b285.json"""
import json, os, sys
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
import fake_break as FB, tail_market as TM  # noqa: E402
D = os.path.join(ROOT, "research", "b276", "data"); NS, COST = (10, 20), .785


def one(a):
    sid, date, di, o, h, l, c, v, raw = a; n = len(c); S = pd.Series; r = np.r_[0, c[1:] / c[:-1] - 1]; big = np.abs(r) > .105
    v20 = S(v).rolling(20).mean().values; pool = (raw >= 10) & (v20 >= 300) & (v >= 300) & (np.arange(n) >= 119) & (S(big).rolling(60).sum().values == 0)
    m10, m60 = S(c).rolling(10).mean().values, S(c).rolling(60).mean().values
    dif = S(c).ewm(span=12, adjust=False).mean() - S(c).ewm(span=26, adjust=False).mean(); osc = (dif - dif.ewm(span=9, adjust=False).mean()).values
    o3 = np.r_[np.full(3, np.nan), osc[:-3]]; bull = (m10 > m60) & (osc < 0) & (osc > o3); ok, bear = TM.struct_series(h, l)[:2]
    f = dict(sid=sid, date=date, di=di, pool=pool, vol=S(r).rolling(20).std().shift(1).values)
    pv, pc, pm = np.r_[np.nan, v[:-1]], np.r_[np.nan, c[:-1]], np.r_[np.nan, m10[:-1]]
    f["old"] = bull & (c > o) & (c > m10) & (pc < pm) & (pv <= v20 * 2.5) & (c > pc)
    d1, d2 = np.full(n, -1), np.full(n, -1)
    for t in np.flatnonzero(pool & (((c > m10) & (c > o)) | ((c < m10) & (c < o)))):
        s = 1 if c[t] > m10[t] else -1; k = max(0, t - 8); x = FB.detect(o[k:t + 1], h[k:t + 1], l[k:t + 1], c[k:t + 1], m10[k:t + 1], s)
        if x:
            j = k + x["i"]                                          # 新①：量、收盤都看「真的跌破那天」（跟網站一樣）
            (d1 if s > 0 else d2)[t] = x["days"] if s < 0 or x["days"] == 0 or (v[j] / v20[t] <= 2.5 and c[t] > c[j]) else -2
    f["n1"], f["n2"], f["cut"] = bull & (d1 > 0), bull & (d1 == 0), f["old"] & (d1 == -1)
    f["ok"] = ok; f["b1"], f["b2"], f["b1s"], f["b2s"] = d2 > 0, d2 == 0, (d2 > 0) & bear, (d2 == 0) & bear
    no, cb = np.r_[o[1:], np.nan], np.cumsum(big)
    for N in NS:
        x = np.where(np.r_[cb[N:], np.full(N, 0)] > cb, np.nan, (np.r_[c[N:], np.full(N, np.nan)] / no - 1) * 100)
        f[f"L{N}"], f[f"S{N}"] = np.where(no >= c * 1.095, np.nan, x), np.where(no <= c * .905, np.nan, -x)
    q = pd.DataFrame(f); return q[q.pool & (q.vol > 0)]


def main():
    d = pd.read_csv(os.path.join(D, "rs_stocks.csv.gz"), dtype={"sid": str, "date": str}); ci = {x: i for i, x in enumerate(sorted(pd.read_csv(os.path.join(D, "rs_twii.csv"), dtype={"date": str}).date))}
    d = d[(d.v > 0) & d.date.isin(ci) & ~d.sid.str.startswith("00") & (d.date <= "20261228")]; d = d[~d.sid.isin(d[(d.c <= 0) | (d.l <= 0)].sid.unique())].sort_values(["sid", "date"])
    d["di"] = d.date.map(ci); A = [(s, q.date.values, q.di.values, q.o.values, q[["o", "h", "l", "c"]].max(axis=1).values, q[["o", "h", "l", "c"]].min(axis=1).values, q.c.values, q.v.values, q.craw.values) for s, q in d.groupby("sid") if len(q) > 130]
    with ProcessPoolExecutor(3) as ex: d = pd.concat(ex.map(one, A, chunksize=40), ignore_index=True)
    d = d[d.date >= "20160101"].reset_index(drop=True); cols = [a + str(N) for a in "LS" for N in NS]; X = {k: np.full(len(d), np.nan) for k in cols}
    for ix in d.groupby("di").indices.values():
        v = d.vol.values[ix]; p = ix[np.argsort(v)]; v = np.sort(v); a, b = np.searchsorted(v, v * .8, "left"), np.searchsorted(v, v * 1.2, "right")
        for k in cols:
            r = d[k].values[p]; g = np.isfinite(r); z = np.where(g, r, 0); cs, cn = np.r_[0, np.cumsum(z)], np.r_[0, np.cumsum(g)]; m = cn[b] - cn[a] - g
            X[k][p] = np.where((m >= 5) & g, r - (cs[b] - cs[a] - z) / np.maximum(m, 1), np.nan)
    ms = sorted(d.date.str[:6].unique()); mi = d.date.str[:6].map({x: i for i, x in enumerate(ms)}).values; K = len(ms); rng = np.random.default_rng(285); W = np.zeros((2000, K)); R = {}; yy = d.date.str[:4].values
    for i in range(2000): np.add.at(W[i], ((rng.integers(0, K, K // 3 + 1)[:, None] + np.arange(3)) % K).ravel()[:K], 1)
    G = [("舊假跌破", "old", "L"), ("新①", "n1", "L"), ("新②盤中", "n2", "L"), ("被拿掉的(線下超過4天)", "cut", "L"), ("假突破①", "b1", "S"), ("假突破②盤中", "b2", "S"), ("假突破①空頭結構", "b1s", "S"), ("假突破②空頭結構", "b2s", "S")]
    M = {k: d[k].values for _, k, _ in G}; G += [("新①＋②", "n12", "L"), ("新①＋②多頭結構", "n12s", "L"), ("舊＋多頭結構", "olds", "L"), ("假突破①＋②空頭結構", "bs", "S")]
    M |= {"n12": M["n1"] | M["n2"], "bs": M["b1s"] | M["b2s"], "olds": M["old"] & d.ok.values}; M["n12s"] = M["n12"] & d.ok.values
    for nm, k, a in G:
        for N in NS:
            x = X[f"{a}{N}"]; g = M[k] & np.isfinite(x); z = x[g]; raw = d[f"{a}{N}"].values[g]; bs = (W @ np.bincount(mi[g], z, K)) / np.maximum(W @ np.bincount(mi[g], minlength=K), 1)
            R[f"{nm} 抱{N}"] = r = dict(n=int(g.sum()), day=round(M[k].sum() / d.di.nunique(), 1), diff=round(z.mean(), 2), lo=round(np.quantile(bs, .025), 2), hi=round(np.quantile(bs, .975), 2), net=round(raw.mean() - COST, 2), win=round((raw > COST).mean() * 100, 1), yr={y: round(z[yy[g] == y].mean(), 2) for y in sorted(set(yy[g]))})
            print(f"{nm} 抱{N}", json.dumps(r, ensure_ascii=False, default=float))
    json.dump(R, open(os.path.join(HERE, "results", "b285.json"), "w"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()
