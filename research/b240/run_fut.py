"""B240 台指期回測（規則見 PLAN-fut.md）。python research/b240/run_fut.py [--fake]
--fake＝把每天的走勢左右打亂的假資料，用來確認程式不會自己生出優勢（跑真的之前先跑這個）"""
import json
import os
import sqlite3
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

import fut as F

OUT = os.path.join(F.HERE, "results")
RULES = ["T1", "T2", "T3", "T4", "T5", "T6", "T1w", "T1@30", "T1@60", "T2@60"]                  # T1w＝停損放寬到 1 倍 ATR15（非主要）
PRIMARY = {"T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8"}
EXITS = ["梯", "X1", "X3", "X4", "X5", "X6"]
G = {}


def view(b, s):
    """空單＝上下顛倒的多單"""
    if s > 0:
        return b
    x = dict(b)
    x["o"], x["c"], x["h"], x["l"] = -b["o"], -b["c"], -b["l"], -b["h"]
    x["piv"] = [dict(p, p=-p["p"], t="L" if p["t"] == "H" else "H") for p in b["piv"]]
    return x


def trend60(b6, b, s):
    """每根 15 分 K 收盤時，60 分 K（已收完的）最近兩個確認高點、兩個確認低點都墊高"""
    v = view(b6, s)
    ok = np.zeros(len(v["c"]), bool)
    hs, ls, j = [], [], 0
    for t in range(len(ok)):
        while j < len(v["piv"]) and v["piv"][j]["ci"] <= t:
            (hs if v["piv"][j]["t"] == "H" else ls).append(v["piv"][j]["p"])
            j += 1
        ok[t] = len(hs) > 1 and len(ls) > 1 and hs[-1] > hs[-2] and ls[-1] > ls[-2]
    k = np.searchsorted(v["e"], b["e"], side="right") - 1        # 最後一根收完時間 ≤ 這根 15 分收盤的 60 分 K
    return np.where(k >= 0, ok[np.maximum(k, 0)], False)


def sig_t1(v, k0=.25):
    """回傳 [(15 分 K 位置, 停損, Lw, b, H1)]"""
    h, l, c, a, P, out = v["h"], v["l"], v["c"], v["atr"], v["piv"], []
    for k in range(1, len(P)):
        if P[k]["t"] != "H":
            continue
        L1, H1, iH, cf = P[k - 1]["p"], P[k]["p"], P[k]["i"], P[k]["ci"]
        leg = H1 - L1
        if not a[iH] > 0 or leg < 3 * a[iH]:
            continue
        end = P[k + 1]["ci"] if k + 1 < len(P) else len(c) - 1
        f, lw, tp = H1 - .5 * leg, np.inf, None
        for t in range(iH + 1, end + 1):
            lw = min(lw, l[t])
            if lw <= L1:
                break
            if tp is None and l[t] <= f - .15 * a[t]:
                tp = t
            if tp is not None:
                if t - tp > 8:
                    break
                if c[t] > f:
                    if t >= cf:
                        out.append((t, lw - k0 * a[t], lw, H1 - lw, H1))
                    break
    return out


def near_half(v):
    """同樣「剛拉回到一半附近」的 15 分 K（回檔 0.4～0.6、a 段 ≥ 3 ATR），不管有沒有刺穿再收回"""
    c, a, P, out = v["c"], v["atr"], v["piv"], []
    for k in range(1, len(P)):
        if P[k]["t"] == "H" and a[P[k]["i"]] > 0 and P[k]["p"] - P[k - 1]["p"] >= 3 * a[P[k]["i"]]:
            t = np.arange(P[k]["ci"], (P[k + 1]["ci"] if k + 1 < len(P) else len(c) - 1) + 1)
            r = (P[k]["p"] - c[t]) / (P[k]["p"] - P[k - 1]["p"])
            out.append(t[(r >= .4) & (r <= .6)])
    return np.concatenate(out)


def sig_t4(v, vr):
    h, l, c, a, P, out = v["h"], v["l"], v["c"], v["atr"], v["piv"], []
    for k in range(1, len(P)):
        if P[k]["t"] != "H":
            continue
        H1, leg = P[k]["p"], P[k]["p"] - P[k - 1]["p"]
        end = P[k + 2]["ci"] if k + 2 < len(P) else len(c) - 1        # 到下一個高點確認為止
        for t in range(P[k]["ci"] + 1, end + 1):
            if c[t] > H1 >= c[t - 1]:
                if vr[t] >= 1.5:
                    for u in range(t + 1, min(t + 9, len(c))):
                        if c[u] <= H1:
                            break
                        if l[u] <= H1 + .25 * a[u]:
                            st = min(H1 - .5 * a[u], l[u] - .25 * a[u])
                            out.append((u, st, st, leg, H1))
                            break
                break
    return out


def sig_t5(v):
    h, l, c, P, out, j = v["h"], v["l"], v["c"], v["piv"], [], 0
    for t in range(9, len(c)):
        while j < len(P) and P[j]["ci"] <= t - 1:
            j += 1
        if j < 2:
            continue
        hi, lo = h[t - 8:t].max(), l[t - 8:t].min()
        if 0 < hi - lo <= .382 * abs(P[j - 1]["p"] - P[j - 2]["p"]) and c[t] > hi:
            out.append((t, lo, lo, 2.618 * (hi - lo), hi))
    return out


def entries(rule, s):
    """回傳 [(5 分 K 進場位置, 停損, Lw, b, H1)]，價格已照方向顛倒"""
    d, b = G["d"], G["b15"]
    if rule in ("T1", "T2", "T3", "T1w"):
        x = sig_t1(view(b, s), 1. if rule == "T1w" else .25)
        if rule == "T2":
            x = [r for r in x if G["tr"][s][r[0]]]
        if rule == "T3":
            x = [r for r in x if G["vr"][r[0]] >= 1.5]
        e = b["e"]
    elif "@" in rule:
        bb = G["b" + rule[3:]]
        x, e = sig_t1(view(bb, s)), bb["e"]
        if rule == "T2@60":
            x = [r for r in x if G["tr60"][s][r[0]]]
    elif rule == "T4":
        x, e = sig_t4(view(b, s), G["vr"]), b["e"]
    elif rule == "T5":
        x, e = sig_t5(view(G["b60"], s)), G["b60"]["e"]
    else:                                                               # T6 開盤 30 分鐘
        o, h, l, c = (G["px"][s][k] for k in range(4))
        out = []
        for i0, i1 in G["day"]:
            hi, lo = h[i0:i0 + 6].max(), l[i0:i0 + 6].min()
            q = np.where(c[i0 + 6:i1 - 1] > hi)[0]
            if len(q):
                i = i0 + 6 + q[0] + 1
                out.append((i, lo, lo, hi - lo, hi))
        return out
    return [(e[r[0]] + 1,) + r[1:] for r in x if e[r[0]] + 1 < len(d)]


def spec(x, rel, ex, i, rule=""):
    """把一筆的停損、關卡換成跟進場價的 % 距離（對照組照抄），再換回價格"""
    st, h5, h81, h100, tg, l38, l5b, l81, H1 = (x * (1 + r) for r in rel)
    n = G["maxn"][rule[3:] if "@" in rule else ex][i]
    if ex == "X6":
        return -np.inf, dict(maxn=n)
    if ex == "梯":
        return st, dict(ladder=[(h5, "c", l38), (h81, "h", l5b), (h100, "h", l81)], tgt=tg, maxn=n)
    if ex == "X1":
        return st, dict(tgt=H1, maxn=n)
    if ex == "X5":
        return st, dict(half=(H1, x), tgt=tg, maxn=n)
    return st, dict(maxn=n)


def one(a):
    """一條規則一個方向：每筆真交易＋5 筆隨機對照（ctl）＋T1～T3 再配 5 筆「同樣剛拉回」對照（ctl2）"""
    rule, s = a
    D, d = G["px"][s], G["d"]
    o, ok = D[0], G["ok"]
    rng = np.random.default_rng(240 + RULES.index(rule) * 10 + (s > 0))
    rows, E = [], sorted(entries(rule, s))
    for ex in (EXITS if rule == "T1" else ["梯"] if rule != "T6" else ["日"]):
        last = -1
        for i, st, lw, bb, H1 in E:
            if (ex in ("梯", "日") and i <= last) or (rule != "T6" and not ok[i]) or not o[i] > st:
                continue
            x = o[i]
            lv = [st, lw + .5 * bb, lw + .81 * bb, lw + bb, lw + 1.618 * bb, lw + .382 * bb, lw + .5 * bb, lw + .81 * bb, H1]
            rel = [(p - x) / x for p in lv]

            def run(j):
                if rule == "T6":
                    return F.sim(D, j, o[j] * (1 + rel[0]), dict(maxn=G["toclose"][j]), G["forced"])
                s2, e2 = spec(o[j], rel, ex, j, rule)
                return F.sim(D, j, s2, e2, G["forced"])
            r = run(i)
            if r is None:
                continue
            if ex in ("梯", "日"):
                last = r[1]
            js = rng.choice(G["pool6" if rule == "T6" else "pool"][(d.yr.iat[i], d.part.iat[i])], 5)
            z = [w[0] / abs(o[j]) - F.COST for j in js for w in [run(j)] if w]
            z2 = [np.nan]
            if rule in ("T1", "T2", "T3", "T1w"):
                p2 = G["pool2"][s].get((d.yr.iat[i], d.part.iat[i]), [])
                z2 = [w[0] / abs(o[j]) - F.COST for j in rng.choice(p2, 5) for w in [run(j)] if w] if len(p2) > 20 else z2
            y = r[0] / abs(x)
            rows.append((rule, s, ex, i, y - F.COST, np.mean(z), np.mean(z2), y * d.raw.iat[i], d.raw.iat[i], r[2], r[1] - i, (x - st) / abs(x)))
    return rows


def init(fake=False):
    d = F.load5()
    if fake:                                                            # 每一盤內的 5 分報酬打亂順序：沒有任何型態可言
        rng = np.random.default_rng(1)
        r = np.log(d.c / d.o).to_numpy()
        gap = np.log(d.o / d.c.shift(1)).fillna(0).to_numpy()
        up, dn = np.log(d.h / d[["o", "c"]].max(axis=1)).to_numpy(), np.log(d[["o", "c"]].min(axis=1) / d.l).to_numpy()
        idx = np.concatenate([rng.permutation(np.asarray(g)) for g in d.groupby("sid").indices.values()])
        sg = rng.choice([-1, 1], len(d))
        r, up, dn = r[idx] * sg, up[idx], dn[idx]
        lc = np.cumsum(gap * 0 + r) + np.log(d.o.iat[0])
        c = np.exp(lc)
        o = np.r_[d.o.iat[0], c[:-1]]
        d["o"], d["c"], d["h"], d["l"] = o, c, np.maximum(o, c) * np.exp(up), np.minimum(o, c) * np.exp(-dn)
    S = F.settle_days(d)
    n = len(d)
    st = d.sd.isin(S).to_numpy() & (d.sess == 0).to_numpy()
    fx = np.where(st & (d.k == 280).to_numpy())[0]                      # 13:25 那根（13:30 收）
    j = np.searchsorted(fx, np.arange(n))
    G["forced"] = np.where(j < len(fx), fx[np.minimum(j, len(fx) - 1)], n - 1)
    k = d.k.to_numpy()
    G["ok"] = (k >= 15) & ~(st & (k >= 270))                            # 開盤 15 分鐘內不進；結算日 13:15 後不進
    ts = d.ts.to_numpy()
    G["maxn"] = {}
    for ex, sec in {"梯": 72 * 3600, "X1": 72 * 3600, "X3": 3600, "X4": 86400, "X6": 86400, "X5": 72 * 3600, "30": 5 * 86400, "60": 10 * 86400}.items():
        G["maxn"][ex] = np.maximum(np.searchsorted(ts, ts + sec, side="left") - 1 - np.arange(n), 0)   # 只算到那個時間之前開盤的 K 棒
    b = F.bars(d, 15)
    G.update(d=d, b15=b, b60=F.bars(d, 60), b30=F.bars(d, 30), vr=F.vol_ratio(b), S=S)
    G["tr60"] = {s: trend60(G["b60"], G["b60"], s) for s in (1, -1)}
    G["tr"] = {s: trend60(G["b60"], b, s) for s in (1, -1)}
    A = [d[c].to_numpy(float) for c in "ohlc"]
    G["px"] = {1: tuple(A), -1: (-A[0], -A[2], -A[1], -A[3])}
    e = b["e"][:-1] + 1
    e = e[G["ok"][e] & (e > 2000)]
    q = pd.DataFrame(dict(e=e, y=d.yr.to_numpy()[e], p=d.part.to_numpy()[e]))
    G["pool"] = {kk: g.e.to_numpy() for kk, g in q.groupby(["y", "p"])}
    G["pool2"] = {}
    for s in (1, -1):
        e2 = b["e"][near_half(view(b, s))] + 1
        e2 = e2[e2 < n]
        e2 = e2[G["ok"][e2]]
        q = pd.DataFrame(dict(e=e2, y=d.yr.to_numpy()[e2], p=d.part.to_numpy()[e2]))
        G["pool2"][s] = {kk: g.e.to_numpy() for kk, g in q.groupby(["y", "p"])}
    G["day"] = [(v[0], v[-1] + 1) for v in _dayidx(d) if len(v) >= 40]
    tc = np.zeros(n, int)
    for i0, i1 in G["day"]:
        w = np.arange(i0, i1)
        c0 = i0 + np.searchsorted(k[i0:i1], 290)                   # 13:35 那根收完＝13:40 平倉
        tc[w] = np.maximum(min(c0, i1 - 1) - w, 0)
    G["toclose"] = tc
    q = [(i, d.yr.iat[i], d.part.iat[i]) for i0, i1 in G["day"] for i in range(i0 + 7, i1 - 2)]
    q = pd.DataFrame(q, columns=["e", "y", "p"])
    G["pool6"] = {kk: g.e.to_numpy() for kk, g in q.groupby(["y", "p"])}


def _dayidx(d):
    x = np.where((d.sess == 0).to_numpy())[0]
    sid = d.sid.to_numpy()[x]
    return np.split(x, np.where(np.diff(sid))[0] + 1)


def t78():
    """T7／T8：日盤開盤空、收盤平（fut_daily 近月日盤）"""
    c = sqlite3.connect(f"file:{os.path.join(F.ROOT, 'chip_data', 'wave.db')}?mode=ro", uri=True)
    q = pd.read_sql("select date,contract,o,c from fut_daily where sess='day' and o>0 and c>0 order by date", c)
    f = pd.read_sql("select date,fut_f_oi from mkt_chips where fut_f_oi is not null order by date", c)
    q = q.drop_duplicates("date", keep="first")
    q["sd"] = q.date.str.replace("-", "")
    days = q.sd.tolist()
    S = set()
    for ym in sorted({x[:6] for x in days}):
        w = pd.Timestamp(ym + "01")
        w = w + pd.Timedelta(days=(2 - w.dayofweek) % 7 + 14)
        nx = [x for x in days if x >= w.strftime("%Y%m%d")]
        if nx and (pd.Timestamp(nx[0]) - w).days <= 12:
            S.add(nx[0])
    k = np.searchsorted(f.date.to_numpy(), q.date.to_numpy(), side="left") - 1       # 前一個公布日
    q["oi"] = np.where(k >= 0, f.fut_f_oi.to_numpy()[np.maximum(k, 0)], np.nan)
    q["y"] = -(q.c / q.o - 1) - F.COST
    q["yr"], q["ym"], q["st"] = q.sd.str[:4].astype(int), q.sd.str[:6].astype(int), q.sd.isin(S)
    base = q[~q.st & (pd.to_datetime(q.date).dt.dayofweek == 2)].groupby("yr").y.mean()          # 同一年其他星期三
    out = []
    for r, m in (("T7", q.st & (q.oi <= -20000)), ("T8", q.st)):
        z = q[m]
        out += [(r, -1, "日", int(a), y, base[yr], np.nan, -(cc - o), o, "收盤", 0, np.nan, ym, yr) for a, y, yr, cc, o, ym in zip(z.index, z.y, z.yr, z.c, z.o, z.ym)]
    return out


COLS = ["rule", "s", "ex", "i", "y", "ctl", "ctl2", "pts", "px", "why", "bars", "risk"]


def boot(x, ym, n=2000, seed=7):
    """月份 block bootstrap：回傳 平均、95% 區間、雙尾 p"""
    x, ym = np.asarray(x, float), np.asarray(ym)
    u, inv = np.unique(ym, return_inverse=True)
    S, N = np.bincount(inv, x), np.bincount(inv)
    w = np.random.default_rng(seed).multinomial(len(u), np.ones(len(u)) / len(u), size=n)
    m = (w @ S) / np.maximum(w @ N, 1)
    p = 2 * min((m <= 0).mean(), (m >= 0).mean())
    return x.mean(), np.percentile(m, 2.5), np.percentile(m, 97.5), max(p, 1 / n)


def bh(p):
    p = np.asarray(p)
    o = np.argsort(p)[::-1]
    q = np.minimum.accumulate(p[o] * len(p) / np.arange(len(p), 0, -1))
    r = np.empty(len(p))
    r[o] = np.minimum(q, 1)
    return r


def main():
    fake = "--fake" in sys.argv
    init(fake)
    import time
    t0 = time.time()
    with ProcessPoolExecutor(3, initializer=init, initargs=(fake,)) as ex:
        rows = [r for x in ex.map(one, [(r, s) for r in RULES for s in (1, -1)]) for r in x]
    T = pd.DataFrame(rows, columns=COLS)
    T["ym"], T["yr"] = G["d"].ym.to_numpy()[T.i], G["d"].yr.to_numpy()[T.i]
    if not fake:
        T = pd.concat([T, pd.DataFrame(t78(), columns=COLS + ["ym", "yr"])], ignore_index=True)
    os.makedirs(OUT, exist_ok=True)
    T.to_csv(os.path.join(F.HERE, "data", f"fut_trades{'_fake' if fake else ''}.csv.gz"), index=False)
    R = []
    for (r, s, e), g in T.groupby(["rule", "s", "ex"], sort=False):
        m, lo, hi, p = boot(g.y - g.ctl, g.ym)
        yy = g.groupby("yr").y.mean()
        cum = g.sort_values("i").y.cumsum()
        lose = (g.sort_values("i").y <= 0).to_numpy()
        run = mx = 0
        for w in lose:
            run = run + 1 if w else 0
            mx = max(mx, run)
        h1 = g[g.ym <= 202306].y
        h2 = g[g.ym > 202306].y
        R.append(dict(rule=r, s=int(s), ex=e, n=len(g), win=float((g.y > 0).mean()), y=float(g.y.mean() * 100), ctl=float(g.ctl.mean() * 100), d=m * 100, lo=lo * 100, hi=hi * 100, p=p,
                      pts=float((g.pts - F.COST * g.px).mean()), d2=float((g.y - g.ctl2).mean() * 100), h1=float(h1.mean() * 100), h2=float(h2.mean() * 100), yrs=f"{(yy[(yy.index >= 2021) & (yy.index <= 2025)] > 0).sum()}/5",
                      mdd=float((cum - cum.cummax()).min() * 100), streak=mx, risk=float(g.risk.median() * 100), hrs=float(g.bars.mean() / 12), why=g.why.value_counts(normalize=True).round(2).to_dict()))
    main_ = [i for i, r in enumerate(R) if r["ex"] in ("梯", "日") and r["rule"] in PRIMARY]
    for i, q in zip(main_, bh([R[i]["p"] for i in main_])):
        R[i]["q"] = float(q)
    if not fake:
        W = T[T.rule == "T1"].pivot_table(index=["s", "i"], columns="ex", values="y").reset_index()
        W["ym"] = G["d"].ym.to_numpy()[W.i]
        for s in (1, -1):
            for e in EXITS[1:]:
                w = W[W.s == s].dropna(subset=[e, "梯"])
                m, lo, hi, p = boot(w[e] - w["梯"], w.ym)
                print(f"出場配對 {'多' if s > 0 else '空'} {e}－梯：{len(w)} 筆 {m * 100:+.3f}% [{lo * 100:+.3f},{hi * 100:+.3f}] p{p:.3f}")
    json.dump(R, open(os.path.join(OUT, f"fut{'_fake' if fake else ''}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    pd.set_option("display.width", 220, "display.max_columns", 30, "display.unicode.east_asian_width", True)
    print(pd.DataFrame(R).drop(columns=["why"]).round(3).to_string())
    print("秒", round(time.time() - t0))


if __name__ == "__main__":
    main()
