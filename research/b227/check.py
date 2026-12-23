"""B227 第二輪之後的檢查（PLAN.md 最後一節）：python research/b227/check.py → results/check.json"""
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))


def nights(raw):
    t = pd.to_datetime(raw.ts, unit="s", utc=True)
    tw = t.dt.tz_convert("Asia/Taipei").dt.tz_localize(None)
    ny = t.dt.tz_convert("America/New_York").dt.tz_localize(None)
    x = raw.assign(tw=tw, k=(tw - pd.Timedelta(hours=15)).dt.normalize(), off=(tw - (tw - pd.Timedelta(hours=15)).dt.normalize() - pd.Timedelta(hours=15)).dt.total_seconds() / 60,
                   nym=ny.dt.hour * 60 + ny.dt.minute)
    x = x[(x.off >= 0) & (x.off < 840)]                              # 15:00 起 14 小時
    for k, g in x.groupby("k"):
        if len(g) >= 150:
            us = g[g.nym == 570]
            yield k, g.off.to_numpy(), g[["o", "h", "l", "c"]].to_numpy(float), (float(us.off.iloc[0]) if len(us) else None)


def run(N, start=None, delay=0, cost=0.0002, far=False):
    """start＝None 用紐約 09:30；數字＝15:00 之後幾分鐘"""
    out = []
    for k, off, p, us in N:
        s = us if start is None else start
        if s is None or 835 not in off:
            continue
        rg, wn = p[off < s], np.where((off >= s) & (off < s + 120))[0]
        if len(rg) < 25:
            continue
        hi, lo = rg[:, 1].max(), rg[:, 2].min()
        end = int(np.where(off == 835)[0][0])
        for i in wn:
            sd = int(p[i, 3] > hi) - int(p[i, 3] < lo)
            if sd == 0:
                continue
            j = i + 1 + delay
            if j >= end:
                break
            e, st = p[j, 0], (hi + lo) / 2
            if far:
                st = lo if sd > 0 else hi
            if sd * (e - st) <= 0:
                break
            x = p[end, 0]
            for q in range(j, end):
                if q > j and sd * (p[q, 0] - st) <= 0:
                    x = p[q, 0]
                    break
                if (sd > 0 and p[q, 2] <= st) or (sd < 0 and p[q, 1] >= st):
                    x = st
                    break
            r = sd * (x / e - 1) - cost
            out.append((str(k.date()), sd, e, st, x, r, r / (abs(e - st) / e)))
            break
    return out


def s(tr):
    r, R = np.array([t[5] for t in tr]), np.array([t[6] for t in tr])
    m = np.array([t[0][:7] for t in tr])
    ug = np.unique(m)
    ix = {g: np.where(m == g)[0] for g in ug}
    rng = np.random.default_rng(3)
    b = [R[np.concatenate([ix[g] for g in rng.choice(ug, len(ug))])].mean() for _ in range(2000)]
    bk = np.array([t[0] >= "2025" for t in tr])
    return {"n": len(tr), "win": round(float((r > 0).mean()), 3), "R": round(float(R.mean()), 3), "R95": [round(float(v), 3) for v in np.quantile(b, [.025, .975])],
            "點數（換算 37,800）": round(float(r.mean() * 37800), 1), "前段R": round(float(R[~bk].mean()), 3), "後段R": round(float(R[bk].mean()), 3)}


if __name__ == "__main__":
    raw = pd.read_csv(os.path.join(HERE, "data", "tx5.csv.gz")).dropna().sort_values("ts").drop_duplicates("ts")
    N = list(nights(raw))
    base = run(N)
    old = json.load(open(os.path.join(HERE, "results", "b227_2.json")))["trades"]["C"]
    a, b = {t[0]: t for t in base}, {t["date"]: t for t in old}
    same = [k for k in a if k in b and a[k][1] == b[k]["side"] and abs(a[k][6] - b[k]["R"]) < 1e-3]
    out = {"兩套程式": {"新": len(a), "舊": len(b), "一致": len(same), "不同": [k for k in set(a) ^ set(b)][:8] + [k for k in a if k in b and k not in same][:8]},
           "原本（沒調換月）": s(base), "晚一根進": s(run(N, delay=1)), "晚兩根進": s(run(N, delay=2)), "成本 0.04%": s(run(N, cost=.0004)), "成本 0.06%": s(run(N, cost=.0006)),
           "停損放區間另一邊": s(run(N, far=True))}
    for h in (17.5, 18.5, 19.5, 20.5):
        out[f"假開盤 {int(h)}:30"] = s(run(N, start=(h - 15) * 60))
    json.dump(out, open(os.path.join(HERE, "results", "check.json"), "w"), ensure_ascii=False, indent=1)
    for k, v in out.items():
        print(k, v)
