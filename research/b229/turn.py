"""B229 短線抓轉折：訊號、條件、逐根模擬、搜尋（PLAN.md）。轉折沿用 B228 的 lib（跟網站 engine.zigzag 一致）
python research/b229/turn.py → results/train.json；python research/b229/turn.py 0 20 → 假行情 data/fake_*.json"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd
from numba import njit, prange

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "b228"))
import lib as L  # noqa: E402

COST = 0.0002
BUF = 0.1                                                             # 轉折點外再留 0.1U
TG = np.array([.5, 1, 1.5, 2, 3, 99.])
TM = np.array([12, 24, 48, 96, -1])
ST = np.array([0, 1])                                                 # 0＝轉折點外、1＝固定 1U
MD = np.array([0, 1, 2])                                              # 0 不動、1 賺 0.75U 後移到進場價、2 從最好的價位回吐 1U 就出
MDN = {0: "停損不動", 1: "賺0.75U後保本", 2: "回吐1U就出"}


@njit(cache=True)
def walk(o, h, l, c, end, j, s, sd, td, bd, rd):
    """第 j 根開盤進，s 方向；sd 停損距離（比例）、td 停利、bd 到這裡就保本（0＝不用）、rd 回吐多少就出（0＝不用）。回 (毛報酬, 出場根)。
    同一根先算停損；保本、移動停損都從下一根才生效；停利要越過才算成交"""
    e = o[j]
    sp, tp = e * (1 - s * sd), e * (1 + s * td)
    best = e
    for q in range(j, end + 1):
        if q > j:
            if s * (o[q] - sp) <= 0:
                return s * (o[q] / e - 1), q
            if s * (o[q] - tp) > 0:
                return s * (o[q] / e - 1), q
        if (l[q] <= sp) if s > 0 else (h[q] >= sp):
            return s * (sp / e - 1), q
        if (h[q] > tp) if s > 0 else (l[q] < tp):
            return s * (tp / e - 1), q
        b = h[q] if s > 0 else l[q]
        if s * (b - best) > 0:
            best = b
        if bd > 0 and s * (best / e - 1) >= bd and s * (e - sp) > 0:
            sp = e
        if rd > 0:
            n = best * (1 - s * rd)
            if s * (n - sp) > 0:
                sp = n
    return s * (c[end] / e - 1), end


@njit(cache=True)
def sim(o, h, l, c, send, i, sd, u, ext, tg, st, tm, md, one):
    n, m = len(c), len(i)
    out, ex, ds = np.full(m, np.nan), np.full(m, -1), np.full(m, np.nan)
    busy = -1
    for k in range(m):
        j = i[k] + 1
        if j >= n - 1 or (one and i[k] < busy):
            continue
        s, e = sd[k], o[j]
        d = s * (e - ext[k]) / e + BUF * u[k] if st == 0 else u[k]
        if d <= 0.0005 or s * (e - ext[k]) <= 0:                      # 開盤就跳過轉折點＝不進
            continue
        end = send[j] if tm < 0 else min(j + tm - 1, n - 1)
        out[k], ex[k] = walk(o, h, l, c, end, j, s, d, tg * u[k], .75 * u[k] if md == 1 else 0., u[k] if md == 2 else 0.)
        ds[k] = d
        busy = ex[k]
    return out, ex, ds


@njit(parallel=True, cache=True)
def grid(o, h, l, c, send, i, sd, u, ext, per, cost):
    nt, ns, nm, nd = len(TG), len(ST), len(TM), len(MD)
    R = np.full((nd * ns * nt * nm, 7), np.nan)
    for z in prange(len(R)):
        d, b, a, t = z // (ns * nt * nm), (z // (nt * nm)) % ns, (z // nm) % nt, z % nm
        r, _, _ = sim(o, h, l, c, send, i, sd, u, ext, TG[a], ST[b], TM[t], MD[d], True)
        n, s1, s2, w = 0, 0.0, 0.0, 0
        pn, ps = np.zeros(3), np.zeros(3)
        for k in range(len(r)):
            if np.isnan(r[k]):
                continue
            x = r[k] - cost
            n, s1, s2, w = n + 1, s1 + x, s2 + x * x, w + (x > 0)
            pn[per[k]] += 1
            ps[per[k]] += x
        if n > 5:
            m = s1 / n
            R[z, 0], R[z, 1], R[z, 2], R[z, 3] = n, m, np.sqrt(max(s2 / n - m * m, 1e-18)), w / n
            for y in range(3):
                R[z, 4 + y] = ps[y] / pn[y] if pn[y] > 0 else np.nan
    return R


@njit(cache=True)
def scan(h, l, c, at, st5, en5, pp, pt, U):
    """逐根 5 分 K 走一遍，回每一種進場的 (種類, 根, 方向, 極值價, 極值在第幾根, 轉折序號)。
    種類 0/1/2＝早抓 0.5/0.75/1U；3/4/5＝等拉回 0.382/0.5/0.618 後轉向；6/7/8＝拉回碰到就進；9＝假跌破站回"""
    F, RR = (0.5, 0.75, 1.0), (0.382, 0.5, 0.618)
    n, m = len(c), 0
    cap = n
    A = np.empty((cap, 4), np.int64)
    P = np.empty(cap)
    k = -1
    ext, wi, piv, pi5 = np.nan, 0, np.nan, 0
    done = np.zeros(10, np.int64)                                      # 早抓：這個極值已經給過；其他：這段已經給過
    arm = np.zeros(3, np.int64)
    for q in range(1, n):
        while k + 1 < len(at) and at[k + 1] <= q:
            k += 1
            a, b = st5[k], en5[k]
            pi5 = a + (int(np.argmin(l[a:b + 1])) if pt[k] < 0 else int(np.argmax(h[a:b + 1])))
            piv = pp[k]
            if pi5 + 1 <= q:
                wi = pi5 + 1 + (int(np.argmax(h[pi5 + 1:q + 1])) if pt[k] < 0 else int(np.argmin(l[pi5 + 1:q + 1])))
            else:
                wi = q
            ext = h[wi] if pt[k] < 0 else l[wi]
            done[:] = 0
            arm[:] = 0
        if k < 8:
            continue
        d = -pt[k]                                                     # 進行中這段的方向
        x = h[q] if d > 0 else l[q]
        if d * (x - ext) > 0:
            ext, wi = x, q
            done[0:3] = 0
            arm[:] = 0
        back = d * (ext - c[q]) / ext
        for f in range(3):                                             # 早抓：反向
            if not done[f] and back >= F[f] * U[q] and d * (c[q] - piv) > 0:
                done[f] = 1
                A[m, 0], A[m, 1], A[m, 2], A[m, 3] = f, q, -d, k
                P[m] = ext
                m += 1
        lv = pp[k - 1]                                                 # 假跌破：極值破了前一個同類轉折，收盤站回
        if not done[9] and d * (ext - lv) > 0 and d * (c[q] - lv) < 0 and q > wi and d * (c[q] - piv) > 0:
            done[9] = 1
            A[m, 0], A[m, 1], A[m, 2], A[m, 3] = 9, q, -d, k
            P[m] = ext
            m += 1
        leg = d * (ext - piv)
        rt = d * (ext - c[q]) / leg if leg > 0 else 0.0
        for f in range(3):                                             # 轉折後第一次拉回：順著進行中這段
            if rt >= RR[f] and rt < 1 and q > wi:
                if not arm[f]:
                    arm[f] = 1
                    if not done[6 + f]:
                        done[6 + f] = 1
                        A[m, 0], A[m, 1], A[m, 2], A[m, 3] = 6 + f, q, d, k
                        P[m] = piv
                        m += 1
                    continue
            if arm[f] and not done[3 + f] and rt > 0 and d * (c[q] - (h[q - 1] if d > 0 else l[q - 1])) > 0:
                done[3 + f] = 1
                A[m, 0], A[m, 1], A[m, 2], A[m, 3] = 3 + f, q, d, k
                P[m] = piv
                m += 1
        if m > cap - 12:
            break
    return A[:m], P[:m]


KIND = ["早抓0.5U", "早抓0.75U", "早抓1U", "等拉回0.382轉向", "等拉回0.5轉向", "等拉回0.618轉向", "拉回0.382就進", "拉回0.5就進", "拉回0.618就進", "假跌破站回"]
FAM = ["1早抓"] * 3 + ["2等拉回"] * 3 + ["3拉回掛"] * 3 + ["4假跌破"]


def rsi5(c, n):
    d = np.diff(c, prepend=c[0])
    a = 1 / n
    up = pd.Series(np.clip(d, 0, None)).ewm(alpha=a, adjust=False).mean().to_numpy()
    dn = pd.Series(np.clip(-d, 0, None)).ewm(alpha=a, adjust=False).mean().to_numpy()
    return 100 * up / np.maximum(up + dn, 1e-12)


def last_of(g):
    en = np.r_[np.where(g[1:] != g[:-1])[0], len(g) - 1]
    return en[np.searchsorted(en, np.arange(len(g)))]


def ctx(b):
    n = len(b.c)
    al = np.arange(n)
    d = L.daily(b)
    di = b.td - b.td[0]
    ma = np.convolve(d.c, np.ones(20) / 20)[:len(d.c)]
    up = np.where(d.c > ma, 1, -1)
    up[:20] = 0
    cx = dict(b=b, dt=np.where(di > 0, up[np.maximum(di - 1, 0)], 0), dma=np.where(di > 20, b.c / ma[np.maximum(di - 1, 0)] - 1, 0.))
    g = b.td * 2 + b.sess
    cx["send"] = last_of(g)
    st = np.where(np.r_[True, g[1:] != g[:-1]])[0]
    w = np.searchsorted(st, al, side="right") - 1
    sh, sl = np.maximum.reduceat(b.h, st), np.minimum.reduceat(b.l, st)
    # 昨天（上一個交易日）高低、上一盤高低
    cx["lvl"] = np.column_stack([d.h[np.maximum(di - 1, 0)], d.l[np.maximum(di - 1, 0)], sh[np.maximum(w - 1, 0)], sl[np.maximum(w - 1, 0)]])
    cx["so"] = b.c / b.o[st][w] - 1
    cx["us"] = (b.ny >= 570) & (b.ny < 750)
    x = L.agg(b, 60)
    th = L.theta(x, "intra")
    i, p, t, ci = L.zz(x.h, x.l, th)
    j = np.searchsorted(x.end, al, side="right") - 1
    cx["u60"] = th[np.maximum(j, 0)]
    k = np.searchsorted(x.end[ci], al, side="right") - 1
    cx["leg60"] = np.where(k >= 0, -t[np.maximum(k, 0)], 0)
    cx["P"] = {}
    for tf in (5, 15, 30):
        if tf == 5:
            x, x15 = L.B(o=b.o, h=b.h, l=b.l, c=b.c, st=al, end=al), L.agg(b, 15)
            th15 = L.theta(x15, "intra15")
            j = np.searchsorted(x15.end, al, side="right") - 1
            th = U = .5 * th15[np.maximum(j, 0)]
        else:
            x = L.agg(b, tf)
            th = L.theta(x, L.DEG[tf])
            j = np.searchsorted(x.end, al, side="right") - 1
            U = th[np.maximum(j, 0)]
        i, p, t, ci = L.zz(x.h, x.l, th)
        kb = tf // 5 if tf > 5 else 3                                  # 量看多寬
        rv = pd.Series(b.v).rolling(kb).sum()
        key = b.slot * 2 + b.sess
        av = rv.groupby(key).transform(lambda s: s.shift(1).rolling(20, min_periods=10).mean())
        rng = np.maximum(b.h - b.l, 1e-9)
        cx["P"][tf] = dict(U=U, i=i, p=p, t=t, at=x.end[ci], st=x.st[i], en=x.end[i], vr=(rv / av).fillna(1).to_numpy(), rsi=rsi5(b.c, 14 * max(1, tf // 5)),
                           lo=(np.minimum(b.o, b.c) - b.l) / rng, hi=(b.h - np.maximum(b.o, b.c)) / rng)
    return cx


def signals(cx):
    """{名稱: dict(fam, i, sd, u, ext, F)}；F＝條件用的數字，全部只用 i 以前的資料"""
    b, out = cx["b"], {}
    for tf in (5, 15, 30):
        p = cx["P"][tf]
        A, P = scan(b.h, b.l, b.c, p["at"], p["st"], p["en"], p["p"], p["t"], p["U"])
        pp, t = p["p"], p["t"]
        sz = np.abs(pp[1:] / pp[:-1] - 1)
        med = pd.Series(sz).rolling(40, min_periods=8).median().to_numpy()        # med[j]＝到第 j 段（j→j+1）為止
        # 每個轉折的 5 分 K 位置
        p5 = np.array([s + (np.argmin(b.l[s:e + 1]) if z < 0 else np.argmax(b.h[s:e + 1])) for s, e, z in zip(p["st"], p["en"], t)])
        for kd in range(10):
            m = A[:, 0] == kd
            q, sd, k, ext = A[m, 1], A[m, 2], A[m, 3], P[m]
            o = np.argsort(q, kind="stable")
            q, sd, k, ext = q[o], sd[o], k[o], ext[o]
            late = 3 <= kd <= 8                                       # 轉折已經確認（k 就是那個轉折）；其他＝正在形成的極值
            if late:
                e5, leg, prev, pi = p5[k], sz[k - 1], pp[k - 2], p5[k - 2]
                dur = p5[k] - p5[k - 1]
            else:
                w = np.array([a + (np.argmin(b.l[a:z + 1]) if s > 0 else np.argmax(b.h[a:z + 1])) for a, z, s in zip(p5[k], q, sd)])
                e5, leg, prev, pi = w, np.abs(ext / pp[k] - 1), pp[k - 1], p5[k - 1]
                dur = w - p5[k]
            u = p["U"][q]
            F = dict(leg=leg / med[k - 2], d60=cx["leg60"][q] * sd, dd=cx["dt"][q] * sd, dma=cx["dma"][q] * sd / u, hl=(ext / prev - 1) * sd / u,
                     near=np.min(np.abs(cx["lvl"][q] / ext[:, None] - 1), 1), rs=(p["rsi"][e5] - p["rsi"][pi]) * sd, rsi=(50 - p["rsi"][e5]) * sd, vr=p["vr"][e5],
                     tail=np.where(sd > 0, p["lo"][e5], p["hi"][e5]), sess=b.sess[q], us=cx["us"][q], vol=cx["u60"][q], dur=dur, so=cx["so"][q] * sd / u, wait=q - e5,
                     off=(b.c[q] / ext - 1) * sd / u, slot=b.slot[q] / np.where(b.sess[q] == 1, 60., 168.))
            out[f"{tf}分{KIND[kd]}"] = dict(fam=FAM[kd], tf=tf, i=q, sd=sd, u=u, ext=ext, F=F, k=k)
    return out


C1 = {"不篩": lambda F: np.ones(len(F["leg"]), bool), "走遠": lambda F: F["leg"] >= 1.5, "走不遠": lambda F: F["leg"] < 1, "順60分": lambda F: F["d60"] > 0, "逆60分": lambda F: F["d60"] < 0,
      "順日線": lambda F: F["dd"] > 0, "逆日線": lambda F: F["dd"] < 0, "墊高": lambda F: F["hl"] > 0, "破底": lambda F: F["hl"] < 0, "貼近高低": lambda F: F["near"] <= .0015,
      "背離": lambda F: (F["hl"] < 0) & (F["rs"] > 0), "爆量": lambda F: F["vr"] >= 2, "長影線": lambda F: F["tail"] >= .5, "日盤": lambda F: F["sess"] == 1, "夜盤": lambda F: F["sess"] == 0,
      "美股": lambda F: F["us"], "波動大": lambda F: F["vol"] > .007, "波動小": lambda F: F["vol"] <= .007}
PAIR = [("順60分", x) for x in ("墊高", "背離", "貼近高低", "長影線", "爆量", "美股", "日盤")] + [("走遠", x) for x in ("背離", "爆量", "長影線", "貼近高低")] + [("破底", x) for x in ("貼近高低", "爆量", "長影線")]
CONDS = list(C1) + ["＋".join(p) for p in PAIR]


def cond(F, nm):
    m = np.ones(len(F["leg"]), bool)
    for x in nm.split("＋"):
        m &= C1[x](F)
    return m


def smooth(t, sh):
    a = np.nan_to_num(t.reshape(sh), nan=-1.0)                        # (管理, 停損, 停利, 時間)：只在停利、時間上看鄰居
    p = np.pad(a, ((0, 0), (0, 0), (1, 1), (1, 1)), constant_values=np.nan)
    w = np.stack([np.roll(p, (y, z), (2, 3))[:, :, 1:-1, 1:-1] for y in (-1, 0, 1) for z in (-1, 0, 1)])
    return np.nanmean(w, 0).ravel(), (np.nansum(w > 0, 0) / np.sum(~np.isnan(w), 0)).ravel()


@njit(cache=True)
def plac(o, h, l, c, send, i, sd, u, ds, tg, tm, md):
    out = np.full(len(i), np.nan)
    n = len(c)
    for k in range(len(i)):
        j = i[k] + 1
        if j >= n - 1:
            continue
        end = send[j] if tm < 0 else min(j + tm - 1, n - 1)
        out[k], _ = walk(o, h, l, c, end, j, sd[k], ds[k], tg * u[k], .75 * u[k] if md == 1 else 0., u[k] if md == 2 else 0.)
    return out


def score(cx, s, r, d0, d1, K=20, seed=7, full=False, mask=None):
    """一個規則在 [d0, d1) 的成績＋對照（同年別天、同一個時刻、同方向、同停損停利、同時間，每筆 K 個）"""
    b = cx["b"]
    m = (cond(s["F"], r["cond"]) if mask is None else mask) & (b.date[s["i"]] >= d0) & (b.date[s["i"]] < d1)
    i, sd, u, ext = s["i"][m], s["sd"][m], s["u"][m], s["ext"][m]
    x, ex, ds = sim(b.o, b.h, b.l, b.c, cx["send"], i, sd, u, ext, r["tg"], r["st"], r["tm"], r["md"], True)
    k = ~np.isnan(x)
    if k.sum() < 10:
        return {"n": int(k.sum())}
    i, sd, u, x, ex, ds = i[k], sd[k], u[k], x[k] - COST, ex[k], ds[k]
    rng = np.random.default_rng(seed)
    if "_key" not in cx:
        cx["_key"] = b.slot * 2 + b.sess
        cx["_yr"] = np.array([z[:4] for z in b.date]).astype(int)
        cx["_pool"] = {}
    key, ally, pool = cx["_key"], cx["_yr"], cx["_pool"]
    J = np.empty((len(i), K), np.int64)
    for a in range(len(i)):
        kk = (ally[i[a]], key[i[a]])
        if kk not in pool:
            pool[kk] = np.where((ally == kk[0]) & (key == kk[1]))[0]
        J[a] = rng.choice(pool[kk], K)
    p = plac(b.o, b.h, b.l, b.c, cx["send"], J.ravel(), np.repeat(sd, K), np.repeat(u, K), np.repeat(ds, K), r["tg"], r["tm"], r["md"]) - COST
    w, q = x[x > 0], x[x <= 0]
    o = {"n": len(x), "ret": x.mean() * 100, "win": (x > 0).mean(), "be": -q.mean() / (w.mean() - q.mean()) if len(w) and len(q) else np.nan, "t": x.mean() / x.std() * np.sqrt(len(x)), "pts": x.mean() * L.P0,
         "pret": np.nanmean(p) * 100, "pwin": np.nanmean(p > 0), "edge": (x.mean() - np.nanmean(p)) * 100, "stop": float(np.median(ds) * L.P0), "tgt": float(np.median(r["tg"] * u) * L.P0), "hold": float(np.median(ex - i) * 5 / 60)}
    if full:
        o["x"], o["p"], o["i"], o["sd"], o["ex"] = x, p.reshape(-1, K), i, sd, ex
    return o


def choose(rows):
    """每一類 3 個（同一種進場＋同一個條件只留最好的），其中至少 1 個勝率 ≥ 60%"""
    out = []
    for fam in sorted({r["fam"] for r in rows}):
        x, seen, got = [r for r in rows if r["fam"] == fam], set(), []
        for r in x:
            if r["cond"] in seen:
                continue
            seen.add(r["cond"])
            got.append(r)
            if len(got) == 3:
                break
        if got and not any(r["win"] >= .6 for r in got):
            h = next((r for r in x if r["win"] >= .6), None)
            if h:
                got = got[:2] + [h]
        out += got
    return out


def main(seed=None):
    t0 = time.time()
    b = L.load()
    if seed is not None:
        b = L.fake(b, seed)
    cx = ctx(b)
    sg = signals(cx)
    yr = np.array([x[:4] for x in b.date]).astype(int)
    rows, nt, sh = [], 0, (len(MD), len(ST), len(TG), len(TM))
    for nm, s in sg.items():
        i = s["i"]
        tr = (b.date[i] >= "2021-07-01") & (yr[i] <= 2023)
        for cn in CONDS:
            m = tr & cond(s["F"], cn)
            if m.sum() < 150:
                continue
            R = grid(b.o, b.h, b.l, b.c, cx["send"], i[m], s["sd"][m], s["u"][m], s["ext"][m], (yr[i[m]] - 2021).astype(np.int64), COST)
            nt += len(R)
            t = R[:, 1] / R[:, 2] * np.sqrt(R[:, 0])
            sm, fr = smooth(t, sh)
            g = (R[:, 0] >= 150) & (R[:, 4] > 0) & (R[:, 5] > 0) & (R[:, 6] > 0) & (R[:, 1] > COST) & (fr >= .7)
            for hw in (False, True):
                gg = g & (R[:, 3] >= .6) if hw else g
                if not gg.any():
                    continue
                z = int(np.nanargmax(np.where(gg, sm, -np.inf)))
                d, a, e, f = np.unravel_index(z, sh)
                rows.append({"sig": nm, "fam": s["fam"], "cond": cn, "md": int(MD[d]), "st": int(ST[a]), "tg": float(TG[e]), "tm": int(TM[f]), "n": int(R[z, 0]), "ret": float(R[z, 1] * 100), "win": float(R[z, 3]),
                             "t": float(t[z]), "sm": float(sm[z]), "yr": [float(v * 100) for v in R[z, 4:7]]})
    rows.sort(key=lambda r: -r["sm"])
    pick = choose(rows)
    val = [score(cx, sg[r["sig"]], r, "2024-01-01", "2025-01-01") for r in pick]
    out = {"tested": nt, "passed": len(rows), "rows": rows[:300], "pick": pick, "val": val}
    json.dump(out, open(os.path.join(HERE, "results", "train.json") if seed is None else os.path.join(HERE, "data", f"fake_{seed}.json"), "w"), ensure_ascii=False, indent=0, default=float)
    print("種子", seed, "組合", nt, "過練習門檻", len(rows), round(time.time() - t0), "秒", flush=True)
    return out


def rule(r):
    return f"{r['sig']}〔{r['cond']}〕停損{'轉折點外' if r['st'] == 0 else '1U'} 停利{'不設' if r['tg'] > 50 else str(r['tg']) + 'U'} 最長{'收盤' if r['tm'] < 0 else str(r['tm'] * 5 // 60) + 'h'} {MDN[r['md']]}"


def show(r, v):
    return (f"{r['fam']} {rule(r)}｜練習 n{r['n']} {r['ret'] * 378:.0f}點 勝{r['win']:.0%} t{r['t']:.1f} 鄰{r['sm']:.1f}"
            + (f"｜複選 n{v['n']} {v['pts']:.0f}點 勝{v['win']:.0%}(打平{v['be']:.0%}) t{v['t']:.1f} 對照{v['pret'] * 378:.0f}點 {v['pwin']:.0%}" if "ret" in v else "｜複選不夠"))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        for s_ in range(int(sys.argv[1]), int(sys.argv[2])):
            main(s_)
    else:
        o_ = main()
        for r_, v_ in zip(o_["pick"], o_["val"]):
            print(show(r_, v_))
