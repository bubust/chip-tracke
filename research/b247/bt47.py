"""B247 用戶的「三把刀」（空刀／多刀／雙刀）回測。規則見 PLAN.md（跑之前就 commit）。
用法：python research/b247/bt47.py [old]　→ results/result.json、trades_main.csv（old＝2012～2020 追加考試：result_old.json、trades_main_old.csv）
股價、處置公告在別的工作目錄（沒進 git），路徑寫在下面。"""
import glob
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
BASE = os.path.dirname(ROOT)
B240 = os.path.join(BASE, "chip-b240", "research", "b240")
OLD = os.path.join(BASE, "chip-tracker", "research", "link", "data")
NEW = os.path.join(ROOT, "research", "link", "data")
sys.path.insert(0, B240)
import stk  # noqa: E402

COST, SHORT = .00785, .002                      # 買賣一趟；放空多扣
DEV, POS, SLOPE, UP, CORR = .03, 4., 1., .10, .6
RNG = np.random.default_rng(247)
MODE = "old" if "old" in sys.argv[1:] else ""
TAIL = "_old" if MODE else ""


def prices():
    if MODE:                                                          # B240 選股考試用過的 2010～2021-07 官方股價（已還原）
        z = np.load(os.path.join(B240, "data", "exam.npz"))
        return {k: z[k] for k in z.files}
    f = sorted(glob.glob(os.path.join(BASE, "chip-tracker-b81", "research", "b82", "data", "best", "2*.csv.gz")))
    last = os.path.basename(f[-1])[:8]
    f += sorted(x for x in glob.glob(os.path.join(B240, "data", "px", "2*.csv.gz")) if os.path.basename(x)[:8] > last)
    os.makedirs(os.path.join(HERE, "data"), exist_ok=True)
    e = pd.concat([pd.read_csv(x, dtype={"date": str, "stock_id": str}) for x in (
        os.path.join(BASE, "chip-tracker-b81", "research", "best", "data", "events.csv"), os.path.join(B240, "data", "ev", "events_new.csv"))])
    ev = os.path.join(HERE, "data", "events.csv")                      # 除權息／減資：舊的到 10/27，新的是 2026 全年，合併去重複
    e.drop_duplicates(["date", "stock_id"], keep="last").to_csv(ev, index=False)
    return stk.load(f, ev, os.path.join(HERE, "data", "px.npz"))


def events(dates, col):
    fs = [os.path.join(HERE, "data", f"disp_old_{k}.csv") for k in ("twse", "tpex")] if MODE else [os.path.join(p, "disposal.csv") for p in (OLD, NEW)]
    a, b = ("20120101", "20201231") if MODE else ("20210401", "20991231")
    d = pd.concat([pd.read_csv(f, dtype=str) for f in fs])
    d = d[d.stock_id.isin(col) & d.start.str.len().eq(8) & d.end.str.len().eq(8) & d.start.between(a, b)]
    d = d[~d.measure.fillna("").str.contains("人工")].drop_duplicates(["stock_id", "start"])
    d["repeat"] = d.measure.str.contains("第二次|再次")
    d["i0"] = np.searchsorted(dates, d.start.to_numpy())
    d["i1"] = np.searchsorted(dates, d.end.to_numpy(), side="right") - 1
    d = d[(d.i0 < len(dates)) & (d.i1 >= d.i0)]
    return d.assign(s=d.stock_id.map(col)).sort_values(["i0", "stock_id"]).reset_index(drop=True)


class M:
    """還原價和指標（日期×股票）"""

    def __init__(self, P):
        self.dates, self.sids = P["dates"], P["sids"]
        G = P["G"]
        self.O, self.H, self.L, self.C = (P[k] * G for k in "OHLC")
        self.raw, self.V = P["C"], P["V"]
        self.T, self.S = self.C.shape
        c = pd.DataFrame(self.C)
        pc = c.ffill().shift(1).to_numpy()
        self.pc = pc                                                   # 前一次收盤（還原）
        self.R = self.C / pc - 1
        ma = c.rolling(20, min_periods=20).mean()
        sd = c.rolling(20, min_periods=20).std(ddof=0)
        with np.errstate(all="ignore"):
            self.pos = ((c - ma) / (2 * sd) * 10).to_numpy()
            self.slope = ((ma - ma.shift(1)) / c * 100).to_numpy()
        v20 = pd.DataFrame(self.V).rolling(20, min_periods=20).mean().to_numpy()
        n = np.cumsum(np.isfinite(self.C), axis=0)
        self.pool = (v20 >= 500) & (self.raw >= 10) & (n >= 60) & np.isfinite(self.C)
        lim = np.where(self.dates >= "20150601", .095, .065)[:, None]   # 漲跌停 10%（2015/6 以前 7%），留半個百分點
        self.up, self.dn = pc * (1 + lim), pc * (1 - lim)
        with np.errstate(all="ignore"):
            self.up_open, self.dn_open = self.O >= self.up, self.O <= self.dn   # 開盤就（接近）漲停不追買、跌停不追空
            self.lock_up = (self.H == self.L) & (self.C >= self.up)
            self.lock_dn = (self.H == self.L) & (self.C <= self.dn)
        self.disp = np.zeros((self.T, self.S), bool)


def pair(m, s, t, mem, lo=CORR):
    """t 收盤看：同產業、60 天相關最高、沒在處置的配對股 → (股票, 相關, 偏差)"""
    if t < 61:
        return None
    ok = [x for x in mem if x != s and m.pool[t, x] and not m.disp[t, x]]
    if not ok:
        return None
    a, B = m.R[t - 59:t + 1, s], m.R[t - 59:t + 1][:, ok]
    if np.isfinite(a).sum() < 50:
        return None
    a, B = np.nan_to_num(a), np.nan_to_num(B)
    a, B = a - a.mean(), B - B.mean(0)
    with np.errstate(all="ignore"):
        r = a @ B / np.sqrt((a @ a) * (B * B).sum(0))
    r = np.nan_to_num(r, nan=-1)
    k = int(np.argmax(r))
    if r[k] < lo:
        return None
    return ok[k], float(r[k]), dev(m, s, ok[k], t)


def dev(m, s, p, t):
    q = m.C[t - 59:t + 1, s] / m.C[t - 59:t + 1, p]
    return float(q[-1] / np.nanmean(q) - 1) if np.isfinite(q[-1]) else np.nan


def nxt(bad, t, s, T, n=6):
    """t 起第一個有交易、出得掉的日子（鎖死順延，最多 n 天）"""
    for x in range(t, min(t + n, T)):
        if not bad(x, s):
            return x
    return None


def short_trade(m, s, i, how, hold, stop=None):
    """空：i 日 開盤(o)／收盤(c) 進，第 hold 天收盤回補（i 當第 1 天；收盤進的多一天）"""
    e = m.O[i, s] if how == "o" else m.C[i, s]
    if not np.isfinite(e) or (m.dn_open[i, s] if how == "o" else m.C[i, s] <= m.dn[i, s]):
        return None
    x = i + hold - (how == "o")
    if stop:
        for d in range(i + (how == "c"), min(x, m.T - 1) + 1):
            if m.C[d, s] >= e * (1 + stop):
                x = d
                break
    x = nxt(lambda d, k: not np.isfinite(m.C[d, k]) or m.lock_up[d, k], x, s, m.T)
    if x is None:
        return None
    return {"i": i, "x": x, "how": how, "out": "c", "gross": 1 - m.C[x, s] / e, "net": 1 - m.C[x, s] / e - COST - SHORT}


def long_trade(m, s, i, free, up=UP, stop=None):
    """買：i 日開盤進；漲 up 當場賣；不然出關第一天（free）開盤賣，開盤漲停再等一天"""
    e = m.O[i, s]
    if not np.isfinite(e) or m.up_open[i, s]:
        return None
    for d in range(i, min(free, m.T)):
        if up and d > i and m.H[d, s] >= e * (1 + up):
            p = max(m.O[d, s], e * (1 + up))
            return {"i": i, "x": d, "how": "o", "out": "c", "gross": p / e - 1, "net": p / e - 1 - COST}
        if stop and m.C[d, s] <= e * (1 - stop):
            free = d + 1
            break
    x = nxt(lambda d, k: not np.isfinite(m.O[d, k]) or m.lock_dn[d, k], free, s, m.T)
    if x is None:
        return None
    if m.up_open[x, s]:
        x2 = nxt(lambda d, k: not np.isfinite(m.O[d, k]) or m.lock_dn[d, k], x + 1, s, m.T)
        x = x2 if x2 is not None else x
    return {"i": i, "x": x, "how": "o", "out": "o", "gross": m.O[x, s] / e - 1, "net": m.O[x, s] / e - 1 - COST}


def pair_trade(m, s, p, i, free, w=.6):
    e, f = m.O[i, s], m.O[i, p]
    if not (np.isfinite(e) and np.isfinite(f)) or m.up_open[i, s] or m.dn_open[i, p]:
        return None
    x = free
    for d in range(i, min(free, m.T) - 1):
        if dev(m, s, p, d) >= 0:
            x = d + 1
            break
    x = nxt(lambda d, k: not np.isfinite(m.O[d, k]) or not np.isfinite(m.O[d, p]) or m.lock_dn[d, k] or m.lock_up[d, p], x, s, m.T)
    if x is None:
        return None
    g = w * (m.O[x, s] / e - 1) + (1 - w) * (1 - m.O[x, p] / f)
    return {"i": i, "x": x, "how": "o", "out": "o", "gross": g, "net": g - COST - (1 - w) * SHORT, "p": int(p)}


def rnd_single(m, tr, side, n=5):
    """同一天進出、隨便一檔沒被處置的股票池股票"""
    i, x = tr["i"], tr["x"]
    a = m.O[i] if tr["how"] == "o" else m.C[i]
    b = m.O[x] if tr["out"] == "o" else m.C[x]
    bad = (m.up_open[i] if side > 0 else m.dn_open[i]) if tr["how"] == "o" else np.zeros(m.S, bool)
    ok = np.where(m.pool[i - 1] & ~m.disp[i] & np.isfinite(a) & np.isfinite(b) & ~bad)[0]
    if len(ok) < 50:
        return np.nan
    k = RNG.choice(ok, n, replace=False)
    r = b[k] / a[k] - 1
    return float(np.mean(side * r)) - COST - (SHORT if side < 0 else 0)


def rnd_pair(m, tr, t, sec, mem, w=.6, th=-DEV, n=5, lo=CORR):
    """同一天、同樣偏差、但沒有被處置的配對，抱一樣久"""
    out = []
    cand = RNG.permutation(np.where(m.pool[t] & ~m.disp[t] & np.array([bool(z) for z in sec]))[0])
    for s in cand[:400]:
        q = pair(m, s, t, mem[sec[s]], lo)
        if q is None or not q[2] < th:
            continue
        a, b = m.O[tr["x"], s] / m.O[tr["i"], s] - 1, m.O[tr["x"], q[0]] / m.O[tr["i"], q[0]] - 1
        if np.isfinite(a) and np.isfinite(b):
            out.append(w * a - (1 - w) * b)
            if len(out) == n:
                break
    return float(np.mean(out)) - COST - (1 - w) * SHORT if out else np.nan


def boot(x, ym, n=2000, seed=1):
    """月份 block bootstrap：平均值的 95% 範圍、單尾 p"""
    r = np.random.default_rng(seed)
    u, inv = np.unique(ym, return_inverse=True)
    s, c = np.bincount(inv, x), np.bincount(inv)
    k = r.integers(0, len(u), (n, len(u)))
    b = s[k].sum(1) / c[k].sum(1)
    return float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5)), float((1 + (b <= 0).sum()) / (n + 1))


def summ(name, rows, m):
    d = pd.DataFrame([r for r in rows if r])
    if len(d) < 2:
        return {"name": name, "n": len(d)}, d
    d["date"] = m.dates[d.i.to_numpy()]
    d["yr"] = d.date.str[:4]
    out = {"name": name, "n": len(d), "win": float((d.net > 0).mean()), "avg": float(d.net.mean()), "med": float(d.net.median()),
           "worst": float(d.net.min()), "hold": float((d.x - d.i + (d.out == "c")).mean()),
           "years": {y: [len(g), round(float(g.net.mean()), 4)] for y, g in d.groupby("yr")}}
    nw = d[d.date >= "20260923"]
    out["new"] = [len(nw), float(nw.net.mean()) if len(nw) else None]
    if "ctl" in d:
        q = d.dropna(subset=["ctl"])
        df = (q.net - q.ctl).to_numpy()
        lo, hi, p = boot(df, q.date.str[:6].to_numpy())
        out.update(ctl=float(q.ctl.mean()), ctl_win=float((q.ctl > 0).mean()), diff=float(df.mean()), lo=lo, hi=hi, p=p)
    return out, d


def main():
    m = M(prices())
    col = {s: i for i, s in enumerate(m.sids)}
    ev = events(m.dates, col)
    mp = pd.read_csv(os.path.join(OLD, "sectors.csv"), dtype=str)
    mp = mp[mp.stock_id.isin(col)].drop_duplicates("stock_id")
    sec = np.array([""] * m.S, dtype=object)
    for a, b in zip(mp.stock_id, mp.sector_id):
        sec[col[a]] = b
    mem = {k: [col[x] for x in g.stock_id] for k, g in mp.groupby("sector_id")}
    for r in ev.itertuples():
        m.disp[r.i0:r.i1 + 1, r.s] = True
    free = np.full((m.T + 1, m.S), m.T)                                 # 從那天起第一個沒被處置的日子
    for t in range(m.T - 1, -1, -1):
        free[t] = np.where(m.disp[t], free[t + 1], t)
    inst = {}

    def big(t):                                                        # 外資＋投信那天買賣超
        if t not in inst:
            a = np.zeros(m.S)
            fs = [os.path.join(B240, "data", "inst", f"{m.dates[t]}.{k}.csv.gz") for k in ("tw", "tp")]
            if not all(map(os.path.exists, fs)):
                inst[t] = None
            else:
                q = pd.concat([pd.read_csv(f, dtype={"stock_id": str}) for f in fs])
                q = q[q.stock_id.isin(col)].drop_duplicates("stock_id")
                a[q.stock_id.map(col).to_numpy()] = pd.to_numeric(q.foreign).fillna(0) + pd.to_numeric(q.trust).fillna(0)
                inst[t] = a
        return inst[t]
    R = {}

    def add(k, tr, **kw):
        if tr:
            R.setdefault(k, []).append({**tr, **kw})
    used = 0
    for r in ev.itertuples():
        s, i0 = r.s, r.i0
        b = i0 - 1
        if b < 65 or not m.pool[b, s] or not sec[s]:
            continue
        used += 1
        g = mem[sec[s]]
        kw = {"sid": r.stock_id, "name": r.name, "rep": bool(r.repeat), "start": r.start}
        q = pair(m, s, b, g)
        k = "A2" if r.repeat else "A1"
        # ── 空刀
        peers = [x for x in g if x != s and m.pool[b, x]]
        t3 = short_trade(m, s, i0, "o", 3)
        add(k + "_全部", t3, **kw)
        if q and q[2] > DEV:
            if t3:
                add(k, {**t3, "ctl": rnd_single(m, t3, -1)}, dev=q[2], **kw)
            for h in (1, 2, 5):
                add(f"{k}_抱{h}天", short_trade(m, s, i0, "o", h), **kw)
            add(k + "_停損7%", short_trade(m, s, i0, "o", 3, .07), **kw)
            add(k + "_前一天收盤空", short_trade(m, s, b, "c", 3), **kw)
            if peers and np.nanmean(m.R[b, peers]) < 0:
                add(k + "_同產業先跌", t3, **kw)
            z = big(b)
            if z is not None and z[s] < 0:
                add(k + "_法人賣超", t3, **kw)
        # ── 多刀、雙刀：處置第 2 天起，隔天還要在處置中
        fr = int(free[i0, s])
        seen = set()

        def once(name, tr, **k2):
            if name not in seen and tr:
                seen.add(name)
                add(name, tr, **{**kw, **k2})
        base = m.C[b, s]
        for t in range(i0 + 1, min(r.i1, m.T - 1)):
            i = t + 1
            if i >= fr or not np.isfinite(m.C[t, s]) or not np.isfinite(m.O[i, s]):
                continue
            q = pair(m, s, t, g)
            dv = q[2] if q else np.nan
            p4, sl, cheap = m.pos[t, s] < POS, m.slope[t, s] > SLOPE, dv < -DEV
            tr = long_trade(m, s, i, fr)
            if t == i0 + 1:
                once("B0_第2天就買", tr)
            if p4:
                once("B1_位階<4", tr)
            if p4 and cheap:
                once("B2_位階＋偏差", tr)
            if p4 and sl:
                once("B3_位階＋斜率", tr)
            if cheap:
                once("B4_只看偏差", tr)
            if p4 and sl and cheap and tr:
                if "B" not in seen:
                    once("B", {**tr, "ctl": rnd_single(m, tr, 1)}, dev=dv, pos=m.pos[t, s], slope=m.slope[t, s])
                    add("B_不設10%", long_trade(m, s, i, fr, up=None), **kw)
                    add("B_賠7%停損", long_trade(m, s, i, fr, stop=.07), **kw)
            fall = m.C[t, s] / base - 1
            if fall <= -.10:
                once("B5_入關後跌10%", tr)
            if peers and fall <= -.05 and np.nanmean(m.C[t, peers] / m.C[b, peers]) >= 1:
                once("B6_大家漲它沒漲", tr)
            if cheap:
                if "C" not in seen:
                    x = pair_trade(m, s, q[0], i, fr)
                    if x:
                        once("C", {**x, "ctl": rnd_pair(m, x, t, sec, mem)}, dev=dv, peer=str(m.sids[q[0]]))
                        add("C_各半", pair_trade(m, s, q[0], i, fr, .5), **kw)
                if dv < -.10:
                    once("C_偏差<-10%", pair_trade(m, s, q[0], i, fr))
                if q[1] >= .8:
                    once("C_相關≥0.8", pair_trade(m, s, q[0], i, fr))
    res, tab = {}, []
    for k in sorted(R):
        res[k], d = summ(k, R[k], m)
        tab.append(d.assign(rule=k))
    main4 = [k for k in ("A1", "A2", "B", "C") if "p" in res.get(k, {})]
    ps = sorted(main4, key=lambda k: res[k]["p"])
    q = 1.
    for j in range(len(ps) - 1, -1, -1):
        q = min(q, res[ps[j]]["p"] * len(ps) / (j + 1))
        res[ps[j]]["q"] = q
    for k in main4:
        r = res[k]
        yrs = [v[1] for v in r["years"].values()]
        good = r["avg"] > 0 and r["lo"] > 0 and r["q"] < .05 and sum(y > 0 for y in yrs) > len(yrs) / 2
        r["tag"] = "✅" if good else "✗" if r["avg"] < 0 and r["diff"] <= 0 else "△"
    meta = {"events": len(ev), "used": used, "from": str(m.dates[0]), "to": str(m.dates[-1]), "ev_to": ev.start.max()}
    json.dump({"meta": meta, "rules": res}, open(os.path.join(HERE, "results", f"result{TAIL}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    tab = pd.concat(tab)
    tab.to_csv(os.path.join(HERE, "data", f"trades{TAIL}.csv"), index=False, encoding="utf-8-sig")              # 全部（不進 git）
    tab[tab.rule.isin(main4)].to_csv(os.path.join(HERE, "results", f"trades_main{TAIL}.csv"), index=False, encoding="utf-8-sig")
    print(meta)
    for k, r in res.items():
        if r["n"] < 2:
            print(k, r)
            continue
        print(f"{k:16s} {r['n']:5d} 筆 勝率 {r['win']:.1%} 平均 {r['avg']:+.2%} 中位 {r['med']:+.2%} 最慘 {r['worst']:+.1%} 抱 {r['hold']:.1f} 天"
              + (f"｜隨便 {r['ctl_win']:.1%} {r['ctl']:+.2%}　差 {r['diff']:+.2%}（{r['lo']:+.2%}～{r['hi']:+.2%}）q={r.get('q', 9):.3f} {r.get('tag', '')}" if "ctl" in r else "")
              + f"｜新 {r['new'][0]} 筆" + (f" {r['new'][1]:+.2%}" if r["new"][0] else ""))
    for k in main4:
        print(k, res[k]["years"])


if __name__ == "__main__":
    main()
