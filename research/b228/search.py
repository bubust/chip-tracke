"""B228 第二部分：練習段搜尋（PLAN.md）。訊號全部來自網站同一套轉折。
python research/b228/search.py [fake_seed] → results/train.json（假行情存 data/fake_<seed>.json）"""
import json
import os
import sys
import time

import numpy as np
from numba import njit, prange

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib as L  # noqa: E402

COST = 0.0002
TG = np.array([.25, .5, .75, 1, 1.5, 2, 3, 99])
ST = np.array([.5, .75, 1, 1.5, 2, 3, -1])                            # −1＝結構停損
TM = np.array([6, 12, 24, 48, 96, 228, -1])                           # 5 分 K 根數；−1＝這一盤收盤
FILT = ["不篩", "順日線", "逆日線", "順60分", "日盤", "夜盤", "美股", "波動大", "波動小", "第3浪", "不是C浪"]


@njit(cache=True)
def sim(o, h, l, c, send, i, sd, u, ref, tg, st, tm, one):
    """訊號 i 收盤成立、下一根開盤進。回 (每個訊號的淨報酬（未扣成本）, 出場 index)；one＝一次一筆（佔用中的回 nan）"""
    n, m = len(c), len(i)
    out, ex = np.full(m, np.nan), np.full(m, -1)
    busy = -1
    for k in range(m):
        j = i[k] + 1
        if j >= n - 1 or (one and i[k] < busy):
            continue
        s, e = sd[k], o[j]
        if st < 0:
            sp = ref[k]
            if s * (e - sp) <= 0.0005 * e:                            # 結構停損太近（<0.05%）或已經越過
                continue
        else:
            sp = e * (1 - s * st * u[k])
        tp = e * (1 + s * tg * u[k])
        end = send[j] if tm < 0 else min(j + tm - 1, n - 1)
        r, x = np.nan, end
        for q in range(j, end + 1):
            if q > j:
                if s * (o[q] - sp) <= 0:
                    r, x = s * (o[q] / e - 1), q
                    break
                if s * (o[q] - tp) > 0:
                    r, x = s * (o[q] / e - 1), q
                    break
            if (l[q] <= sp) if s > 0 else (h[q] >= sp):
                r, x = s * (sp / e - 1), q
                break
            if (h[q] > tp) if s > 0 else (l[q] < tp):
                r, x = s * (tp / e - 1), q
                break
        if np.isnan(r):
            r = s * (c[end] / e - 1)
        out[k], ex[k] = r, x
        busy = x
    return out, ex


@njit(parallel=True, cache=True)
def grid(o, h, l, c, send, i, sd, u, ref, per, TG, ST, TM, cost):
    """每個出場組合 → [n, 平均, 標準差, 勝率, 三段各自平均…]（訊號已經切好段：per＝0,1,2）"""
    nt, ns, nm = len(TG), len(ST), len(TM)
    R = np.full((nt * ns * nm, 8), np.nan)
    for z in prange(nt * ns * nm):
        a, b, d = z // (ns * nm), (z // nm) % ns, z % nm
        r, _ = sim(o, h, l, c, send, i, sd, u, ref, TG[a], ST[b], TM[d], True)
        n, s1, s2, w = 0, 0.0, 0.0, 0
        pn, ps = np.zeros(3), np.zeros(3)
        for k in range(len(r)):
            if np.isnan(r[k]):
                continue
            x = r[k] - cost
            n += 1
            s1 += x
            s2 += x * x
            w += x > 0
            pn[per[k]] += 1
            ps[per[k]] += x
        if n > 5:
            m = s1 / n
            R[z, 0], R[z, 1], R[z, 2], R[z, 3] = n, m, np.sqrt(max(s2 / n - m * m, 1e-18)), w / n
            for y in range(3):
                R[z, 4 + y] = ps[y] / pn[y] if pn[y] > 0 else np.nan
    return R


def last_of_session(b):
    g = b.td * 2 + b.sess
    en = np.r_[np.where(g[1:] != g[:-1])[0], len(g) - 1]
    return en[np.searchsorted(en, np.arange(len(g)))]


def ctx(b):
    """每根 5 分 K 當時看得到的背景：日線 20 日均方向（昨天為止）、60 分現在那一段方向、各週期轉折"""
    d = L.daily(b)
    ma = np.convolve(d.c, np.ones(20) / 20)[:len(d.c)]
    up = np.where(d.c > ma, 1, -1)
    up[:20] = 0
    di = b.td - b.td[0]
    dtrend = np.where(di > 0, up[np.maximum(di - 1, 0)], 0)
    P = {}
    for tf in (15, 30, 60):
        x = L.agg(b, tf)
        th = L.theta(x, L.DEG[tf])
        i, p, t, ci = L.zz(x.h, x.l, th)
        P[tf] = dict(x=x, th=th, i=i, p=p, t=t, ci=ci, at=x.end[ci], tail=x.end[i])
    k = np.searchsorted(P[60]["at"], np.arange(len(b.c)), side="right") - 1
    leg60 = np.where(k >= 0, -P[60]["t"][np.maximum(k, 0)], 0)
    us = ((b.ny >= 570) & (b.ny < 750)).astype(int)
    return dict(b=b, dtrend=dtrend, P=P, leg60=leg60, us=us, send=last_of_session(b))


def th5(p, idx):
    """5 分 K index → 那時最後一根收完的該週期 K 棒的門檻"""
    j = np.searchsorted(p["x"].end, idx, side="right") - 1
    return p["th"][np.maximum(j, 0)]


@njit(cache=True)
def running(c, h, l, at, pi, pp, pt):
    """每根 5 分 K：進行中那一段的起點（最後確認的轉折）、到目前的極值。回 (起點價, 極值, 方向, 第幾個轉折, 極值出現在第幾根)"""
    n = len(c)
    S, X, D, K, W = np.full(n, np.nan), np.full(n, np.nan), np.zeros(n, np.int64), np.full(n, -1), np.zeros(n, np.int64)
    k = -1
    ext, wi = np.nan, 0
    for q in range(n):
        while k + 1 < len(at) and at[k + 1] <= q:
            k += 1
            a = pi[k] + 1
            if pt[k] < 0:
                wi = a + int(np.argmax(h[a:q + 1])) if a <= q else q
                ext = h[wi]
            else:
                wi = a + int(np.argmin(l[a:q + 1])) if a <= q else q
                ext = l[wi]
        if k < 0:
            continue
        d = -pt[k]
        if d > 0 and h[q] > ext:
            ext, wi = h[q], q
        if d < 0 and l[q] < ext:
            ext, wi = l[q], q
        S[q], X[q], D[q], K[q], W[q] = pp[k], ext, d, k, wi
    return S, X, D, K, W


def first_true(mask, key):
    """同一個 key 裡第一次成立的 index"""
    idx = np.where(mask)[0]
    if not len(idx):
        return idx
    _, f = np.unique(key[idx], return_index=True)
    return np.sort(idx[f])


def signals(cx):
    """{名稱: (類別, i, side, U, 結構停損價)}"""
    b, out = cx["b"], {}
    n = len(b.c)
    al = np.arange(n)
    for tf in (15, 30, 60):
        p = cx["P"][tf]
        U = th5(p, al)
        at, t, pp = p["at"], p["t"], p["p"]
        S, X, D, K, W = running(b.c, b.h, b.l, at, p["tail"], pp, t)
        ok = K >= 8
        # 1 轉折確認順向／反向
        q = at[8:]
        out[f"確認順向{tf}"] = ("1確認", q, -t[8:], U[q], pp[8:])
        out[f"確認反向{tf}"] = ("1確認", q, t[8:], U[q], np.full(len(q), np.nan))
        # 墊高／壓低的確認（低不破低）
        hl = np.zeros(len(t), bool)
        hl[2:] = -t[2:] * (pp[2:] - pp[:-2]) > 0
        for nm, mk in (("墊高", hl), ("破底", ~hl)):
            z = np.where(mk)[0]
            z = z[z >= 8]
            out[f"確認順向{nm}{tf}"] = ("1確認", at[z], -t[z], U[at[z]], pp[z])
        # 2 站上前高：最後確認的是墊高的低點，5 分 K 收盤第一次越過前高
        kk = np.maximum(K, 2)
        prevH = pp[kk - 1]
        good = ok & hl[kk]
        out[f"站上前高{tf}"] = ("2第3浪", *pack(b, first_true(good & (D * (b.c - prevH) > 0), K), D, U, S))
        good = ok & ~hl[kk]
        out[f"破底後站回{tf}"] = ("2第3浪", *pack(b, first_true(good & (D * (b.c - prevH) > 0), K), D, U, S))
        # 3 拉回接：上一段（k−1→k）完成後，進行中的反向段回到 r 倍；順著上一段做
        A = np.abs(pp[kk] / pp[kk - 1] - 1)
        back = np.abs(b.c - pp[kk]) / np.abs(pp[kk] - pp[kk - 1])
        big = A >= 1.0 * U
        for r in (0.382, 0.5, 0.618, 0.786):
            for nm, mk in (("", big), ("大段", A >= 2.5 * U)):
                q = first_true(ok & mk & (back >= r) & (back < 1) & (D * (b.c - pp[kk]) > 0), K)
                out[f"拉回{nm}{r}接{tf}"] = ("3拉回", q, -D[q], U[q], pp[kk - 1][q])
        # 4 走太遠反向：進行中這段 ≥ m 倍平常一段（最近 40 段中位數）
        sz = np.abs(pp[1:] / pp[:-1] - 1)
        med = np.array([np.median(sz[max(0, j - 40):j]) if j >= 8 else np.nan for j in range(len(sz) + 1)])
        M = med[np.maximum(K, 0)]
        ln = np.abs(X / S - 1)
        for m in (1.25, 1.5, 1.75, 2.0, 2.5, 3.0):
            q = first_true(ok & (ln >= m * M), K)
            out[f"走{m}倍反向{tf}"] = ("4太遠", q, -D[q], U[q], np.full(len(q), np.nan))
            out[f"走{m}倍順向{tf}"] = ("4太遠", q, D[q], U[q], S[q])
    # 5 時段：從這一盤開盤到某個時刻的漲跌，順勢或反向
    g = b.td * 2 + b.sess
    st = np.where(np.r_[True, g[1:] != g[:-1]])[0]
    so = b.o[st][np.searchsorted(st, al, side="right") - 1]
    pc = np.r_[np.nan, b.c[st[1:] - 1]][np.searchsorted(st, al, side="right") - 1]
    U60 = th5(cx["P"][60], al)
    for hm in (555, 585, 630, 690, 750, 775, 915, 960, 1020, 1140, 1230, 1290, 1350, 1380, 0, 60):
        for base, nm in ((so, "開盤起"), (pc, "前盤收起")):
            mv = b.c / base - 1
            for k in (0.0, 0.5, 1.0):
                q = np.where((b.hm == hm) & np.isfinite(mv) & (np.abs(mv) > k * U60))[0]
                q = q[q > 5000]
                s = np.sign(mv[q]).astype(np.int64)
                for w, z in (("順", 1), ("反", -1)):
                    out[f"{hm // 60:02d}:{hm % 60:02d}{nm}>{k}U{w}"] = ("5時段", q, s * z, U60[q], np.full(len(q), np.nan))
    for hm in (525, 600, 780, 815, 900, 960, 1290, 1350, 0, 240):
        q = np.where(b.hm == hm)[0]
        q = q[q > 5000]
        for w, z in (("多", 1), ("空", -1)):
            out[f"{hm // 60:02d}:{hm % 60:02d}固定做{w}"] = ("5時段", q, np.full(len(q), z), U60[q], np.full(len(q), np.nan))
    return out


def pack(b, q, D, U, S):
    return q, D[q], U[q], S[q]


def keep_mask(cx, nm, i, sd, sig=None):
    b = cx["b"]
    if nm == "不篩":
        return np.ones(len(i), bool)
    if nm == "順日線":
        return cx["dtrend"][i] == sd
    if nm == "逆日線":
        return cx["dtrend"][i] == -sd
    if nm == "順60分":
        return cx["leg60"][i] == sd
    if nm == "日盤":
        return b.sess[i] == 1
    if nm == "夜盤":
        return b.sess[i] == 0
    if nm == "美股":
        return cx["us"][i] == 1
    if nm in ("第3浪", "不是C浪"):
        w = cx["names"].get(sig)
        if w is None:
            return np.zeros(len(i), bool)
        return (w == "3") if nm == "第3浪" else (w != "") & (w != "C")
    u = th5(cx["P"][60], i)
    return (u > 0.0070) if nm == "波動大" else (u <= 0.0070)


NAMED = ("確認順向", "走", "站上前高")


def _name(a):
    pts, sd = a
    pr, _ = L.E.primary_alternate(L.E.count_waves(pts, trend=0))
    return "" if not pr else (str(pr["labels"][-1]["label"]) if pr["dir"] == sd else "逆")


def wave_names(cx, sg, pool):
    """順著進場方向的那個浪名（逆＝主要劇本方向跟進場相反）"""
    b, out = cx["b"], {}
    for n, (cat, i, sd, u, ref) in sg.items():
        if not n.startswith(NAMED) or "反向" in n or "墊高" in n or "破底" in n:
            continue
        p = cx["P"][int(n[-2:])]
        job = []
        for q, s in zip(i, sd):
            k = int(np.searchsorted(p["at"], q, side="right")) - 1
            pts = [{"i": int(p["i"][j]), "p": float(p["p"][j]), "t": "H" if p["t"][j] > 0 else "L", "ci": 0} for j in range(max(0, k - 10), k + 1)]
            a0, d = int(p["tail"][k]) + 1, -int(p["t"][k])
            if a0 <= q:
                pts.append({"i": pts[-1]["i"] + 1, "p": float(b.h[a0:q + 1].max()) if d > 0 else float(b.l[a0:q + 1].min()), "t": "H" if d > 0 else "L", "ci": None})
            job.append((pts, int(s)))
        out[n] = np.array(pool.map(_name, job, chunksize=200))
    return out


def smooth(t, sh):
    """鄰近參數平均：停利、停損、時間各往旁邊一格"""
    a = np.nan_to_num(t.reshape(sh), nan=-1.0)
    p = np.pad(a, 1, constant_values=np.nan)
    win = np.stack([np.roll(p, (x, y, z), (0, 1, 2))[1:-1, 1:-1, 1:-1] for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)])
    return np.nanmean(win, 0).ravel(), (np.nansum(win > 0, 0) / np.sum(~np.isnan(win), 0)).ravel()


def base(n):
    """同一個訊號只差門檻、週期的算同一家"""
    import re
    return re.sub(r"[0-9.:>U]+", "", n)


def main(seed=None, pool=None):
    t0 = time.time()
    b = L.load()
    if seed is not None:
        b = L.fake(b, seed)
    cx = ctx(b)
    sg = signals(cx)
    cx["names"] = wave_names(cx, sg, pool)
    yr = np.array([x[:4] for x in b.date]).astype(int)
    rows, nt = [], 0
    for nm, (cat, i, sd, u, ref) in sg.items():
        y = yr[i]
        tr = (b.date[i] >= "2021-07-01") & (y <= 2023)
        for f in FILT:
            m = tr & keep_mask(cx, f, i, sd, nm)
            if m.sum() < 150:
                continue
            ii = i[m].astype(np.int64)
            per = (yr[ii] - 2021).astype(np.int64)
            stl = ST if np.isfinite(ref[m]).all() else ST[:-1]
            R = grid(b.o, b.h, b.l, b.c, cx["send"], ii, sd[m].astype(np.int64), u[m], ref[m], per, TG, stl, TM, COST)
            nt += len(R)
            ns, nmn = len(stl), len(TM)
            t = R[:, 1] / R[:, 2] * np.sqrt(R[:, 0])
            sm, frac = smooth(t, (len(TG), ns, nmn))
            g = (R[:, 0] >= 150) & (R[:, 4] > 0) & (R[:, 5] > 0) & (R[:, 6] > 0) & (R[:, 1] > COST) & (frac >= .7)
            for hw in (False, True):
                gg = g & (R[:, 3] >= .6) if hw else g
                if not gg.any():
                    continue
                z = int(np.nanargmax(np.where(gg, sm, -np.inf)))
                rows.append({"sig": nm, "cat": "7浪名" if f in ("第3浪", "不是C浪") else cat, "filt": f, "tg": float(TG[z // (ns * nmn)]), "st": float(stl[(z // nmn) % ns]), "tm": int(TM[z % nmn]),
                             "n": int(R[z, 0]), "ret": float(R[z, 1] * 100), "win": float(R[z, 3]), "t": float(t[z]), "sm": float(sm[z]), "yr": [float(v * 100) for v in R[z, 4:7]], "hw": hw})
    rows.sort(key=lambda r: -r["sm"])
    pick = choose(rows)
    val = [score(b, cx, sg, r, "2024-01-01", "2025-01-01", 20, 7) for r in pick]
    out = {"tested": nt, "signals": len(sg), "passed": len(rows), "rows": rows[:400], "pick": pick, "val": val}
    json.dump(out, open(os.path.join(HERE, "results", "train.json") if seed is None else os.path.join(HERE, "data", f"fake_{seed}.json"), "w"), ensure_ascii=False, indent=0, default=float)
    print("種子", seed, "訊號", len(sg), "組合", nt, "過練習門檻的", len(rows), round(time.time() - t0), "秒", flush=True)
    return out


def choose(rows):
    """每一類 3 個（同一家只留最好的），其中至少 1 個勝率 ≥ 60%"""
    out = []
    for cat in sorted({r["cat"] for r in rows}):
        x, seen, got = [r for r in rows if r["cat"] == cat], set(), []
        for r in x:
            if base(r["sig"]) in seen:
                continue
            seen.add(base(r["sig"]))
            got.append(r)
            if len(got) == 3:
                break
        if got and not any(r["win"] >= .6 for r in got):
            h = next((r for r in x if r["win"] >= .6), None)
            if h:
                got = got[:2] + [h]
        out += got
    return out


def score(b, cx, sg, r, d0, d1, K, seed, cost=COST, full=False):
    """一個候選在 [d0, d1) 的成績＋對照（同年別天、同一個時刻、同方向、同樣停損停利 % 和時間，每筆 K 個）"""
    cat, i, sd, u, ref = sg[r["sig"]]
    m = keep_mask(cx, r["filt"], i, sd, r["sig"]) & (b.date[i] >= d0) & (b.date[i] < d1)
    i, sd, u, ref = i[m].astype(np.int64), sd[m].astype(np.int64), u[m], ref[m]
    x, ex = sim(b.o, b.h, b.l, b.c, cx["send"], i, sd, u, ref, r["tg"], r["st"], r["tm"], True)
    k = ~np.isnan(x)
    if k.sum() < 5:
        return {"n": int(k.sum())}
    i, sd, u, ref, x, ex = i[k], sd[k], u[k], ref[k], x[k] - cost, ex[k]
    # 結構停損換成 %：對照用一樣的距離
    e = b.o[i + 1]
    sp = np.where(r["st"] < 0, np.abs(e - ref) / e / u, r["st"])
    rng = np.random.default_rng(seed)
    key = b.slot * 2 + b.sess
    yr = np.array([z[:4] for z in b.date[i]])
    pool = {}
    J = np.empty((len(i), K), np.int64)
    ally = np.array([z[:4] for z in b.date])
    for a in range(len(i)):
        kk = (yr[a], key[i[a]])
        if kk not in pool:
            pool[kk] = np.where((ally == yr[a]) & (key == key[i[a]]))[0]
        J[a] = rng.choice(pool[kk], K)
    jj = J.ravel()
    ps = plac(b.o, b.h, b.l, b.c, cx["send"], jj, np.repeat(sd, K), np.repeat(u, K), np.repeat(sp, K), r["tg"], r["tm"]) - cost
    w, l_ = x[x > 0], x[x <= 0]
    be = -l_.mean() / (w.mean() - l_.mean()) if len(w) and len(l_) else np.nan
    o = {"n": len(x), "ret": x.mean() * 100, "win": (x > 0).mean(), "be": be, "t": x.mean() / x.std() * np.sqrt(len(x)), "pts": x.mean() * L.P0, "pret": np.nanmean(ps) * 100, "pwin": np.nanmean(ps > 0),
         "edge": (x.mean() - np.nanmean(ps)) * 100, "stop%": float(np.median(sp * u) * 100), "tgt%": float(np.median(r["tg"] * u) * 100), "hold": float(np.median(ex - i) * 5 / 60)}
    if full:
        o["x"], o["p"], o["i"], o["sd"], o["ex"] = x, ps.reshape(-1, K), i, sd, ex
    return o


@njit(cache=True)
def plac(o, h, l, c, send, i, sd, u, sp, tg, tm):
    out = np.full(len(i), np.nan)
    one = np.zeros(1)
    for k in range(len(i)):
        r, _ = sim(o, h, l, c, send, i[k:k + 1], sd[k:k + 1], u[k:k + 1], one, tg, sp[k], tm, False)
        out[k] = r[0]
    return out


def show(r, v):
    return (f"{r['cat']} {r['sig']}〔{r['filt']}〕停利{r['tg']} 停損{r['st']} 時間{r['tm']}｜練習 n{r['n']} 平均{r['ret']:.3f}% 勝率{r['win']:.0%} t{r['t']:.1f} 鄰近t{r['sm']:.1f}"
            + (f"｜複選 n{v['n']} 平均{v['ret']:.3f}% 勝率{v['win']:.0%}(打平{v['be']:.0%}) t{v['t']:.1f} 對照{v['pret']:.3f}% {v['pwin']:.0%}" if "ret" in v else "｜複選 不夠"))


if __name__ == "__main__":
    from multiprocessing import Pool
    with Pool(4) as P:
        if len(sys.argv) > 1:
            for s in range(int(sys.argv[1]), int(sys.argv[2])):
                main(s, P)
        else:
            o = main(None, P)
            for r, v in zip(o["pick"], o["val"]):
                print(show(r, v))
