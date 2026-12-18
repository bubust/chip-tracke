"""B204 盤中掛單「尾盤偷吃」初步回測（PLAN-B204 §5.1，規則先寫死）。資料：fetch_tape.py 抓的正式站錄音（只有 2～3 週，一律 △）。
python research/b204/run_tape.py → research/b204/results/tape.json、印出摘要"""
import gzip
import csv
import json
import os
import random
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import tape_live as TL  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "data")
COST = 0.0002
NB = 2000
EVAL_M = 13 * 60                                                      # 分項：每檔每天 13:00 的四個條件


def load():
    bars = defaultdict(dict)                                          # (day, sid) → {m: bar}
    with gzip.open(os.path.join(D, "tape_bars.csv.gz"), "rt") as f:
        for r in csv.DictReader(f):
            b = {k: (float(v) if v not in ("", None) else None) if k in ("o", "h", "l", "c") else int(float(v or 0))
                 for k, v in r.items() if k not in ("day", "sid")}
            bars[(r["day"], r["sid"])][b["m"]] = b
    sigs = json.load(open(os.path.join(D, "tape_sigs.json")))
    close = {(x["day"], str(x["sid"])): x for x in json.load(open(os.path.join(D, "tape_close.json")))}
    daily = json.load(open(os.path.join(D, "daily.json")))
    return bars, sigs, close, daily


def next_close(daily, sid, day):
    d = daily.get(str(sid)) or {}
    nx = sorted(k for k in d if k > day)
    return d[nx[0]][1] if nx else None


def day_close(close, daily, sid, day):
    x = close.get((day, str(sid)))
    if x and x.get("close"):
        return float(x["close"])
    d = (daily.get(str(sid)) or {}).get(day)
    return d[1] if d else None


def price_at(bs, m):
    ks = [k for k in bs if k <= m and bs[k].get("c")]
    return bs[max(ks)]["c"] if ks else None


def boot(pairs, nb=NB, seed=1):
    """pairs＝[(day, 差)]；用「天」當 block 重抽。回 平均、95% 區間、雙尾 p"""
    if not pairs:
        return None
    by = defaultdict(list)
    for d, v in pairs:
        by[d].append(v)
    days = sorted(by)
    mean = sum(v for _, v in pairs) / len(pairs)
    if len(days) < 3:                                                 # 不到 3 天沒辦法重抽：只給平均，不檢定
        return {"mean": round(mean, 5), "lo": None, "hi": None, "p": None, "n": len(pairs), "days": len(days)}
    rnd = random.Random(seed)
    ms = []
    for _ in range(nb):
        xs = [v for d in (rnd.choice(days) for _ in days) for v in by[d]]
        ms.append(sum(xs) / len(xs))
    ms.sort()
    p = 2 * min(sum(m <= 0 for m in ms), sum(m >= 0 for m in ms)) / nb
    return {"mean": round(mean, 5), "lo": round(ms[int(0.025 * nb)], 5), "hi": round(ms[int(0.975 * nb)], 5), "p": round(min(1.0, p), 4),
            "n": len(pairs), "days": len(days)}


def bh(ps):
    """Benjamini–Hochberg：回每個 p 的 q"""
    idx = sorted(range(len(ps)), key=lambda i: ps[i])
    q = [0.0] * len(ps)
    prev = 1.0
    for r, i in reversed(list(enumerate(idx, 1))):
        prev = min(prev, ps[i] * len(ps) / r)
        q[i] = round(prev, 4)
    return q


def stats(xs):
    return {"n": len(xs), "mean": round(sum(xs) / len(xs), 5) if xs else None, "win": round(sum(x > 0 for x in xs) / len(xs), 3) if xs else None}


def main():
    bars, sigs, close, daily = load()
    rnd = random.Random(204)
    by_day = defaultdict(list)
    for (d, s) in bars:
        by_day[d].append(s)
    res = {"rule": "PLAN-B204 §5.1", "days": sorted(by_day), "n_sig": len(sigs)}
    rows, pairs = [], {"close": [], "next": []}
    for sg in sigs:
        d, sid, side, m, px = sg["day"], str(sg["sid"]), int(sg["side"]), int(sg["m"]), float(sg["price"])
        out = {"day": d, "sid": sid, "side": side, "m": m, "price": px}
        for k, fn in (("close", lambda s: day_close(close, daily, s, d)), ("next", lambda s: next_close(daily, s, d))):
            ex = fn(sid)
            if not ex:
                continue
            r = side * (ex / px - 1) - COST
            cands = [s for s in by_day[d] if s != sid and price_at(bars[(d, s)], m) and fn(s)]
            pick = rnd.sample(cands, min(5, len(cands)))
            base = [side * (fn(s) / price_at(bars[(d, s)], m) - 1) - COST for s in pick]
            if base:
                out[k] = round(r, 5)
                out[k + "_base"] = round(sum(base) / len(base), 5)
                pairs[k].append((d, r - sum(base) / len(base)))
        rows.append(out)
    res["signals"] = rows
    res["sig"] = {k: stats([r[k] for r in rows if k in r]) for k in ("close", "next")}
    res["base"] = {k: stats([r[k + "_base"] for r in rows if k + "_base" in r]) for k in ("close", "next")}
    res["diff"] = {k: boot(pairs[k]) for k in ("close", "next")}
    ks = [k for k in ("close", "next") if res["diff"][k] and res["diff"][k]["p"] is not None]
    for k, q in zip(ks, bh([res["diff"][k]["p"] for k in ks])):
        res["diff"][k]["q"] = q

    # 分項（探索）：每檔每天 13:00 的四個條件，各自成立 vs 不成立，13:00 → 收盤、→ 隔天收盤（做多方向）
    feats = []
    for (d, sid), bs in bars.items():
        sub = [bs[k] for k in sorted(bs) if k <= EVAL_M]
        p0 = price_at(bs, EVAL_M)
        if len(sub) < 60 or not p0:
            continue
        e = TL.evaluate(sub, p0, now_m=EVAL_M)
        if not e.get("ok"):
            continue
        c, n = day_close(close, daily, sid, d), next_close(daily, sid, d)
        feats.append({"day": d, "sid": sid, "L": e["long"], "S": e["short"], "ratio": e["ratio"], "ok": e["cls"] >= TL.MIN_CLS and (e["cov"] or 0) >= TL.MIN_COV,
                      "rc": c / p0 - 1 if c else None, "rn": n / p0 - 1 if n else None})
    res["n_stockdays"] = len(feats)
    explore = {}
    for side, key in ((1, "L"), (-1, "S")):
        for cnd in ("c1", "c2", "c3", "c4", "all3"):
            for k, rk in (("close", "rc"), ("next", "rn")):
                yes, no, pr = [], [], []
                daymean = defaultdict(list)
                for f in feats:
                    if f[rk] is None:
                        continue
                    daymean[f["day"]].append(side * f[rk])
                for f in feats:
                    if f[rk] is None:
                        continue
                    hit = sum(f[key].values()) >= 3 if cnd == "all3" else f[key][cnd]
                    v = side * f[rk] - COST
                    (yes if hit else no).append(v)
                    if hit:                                           # 跟同一天全部股票的平均比
                        pr.append((f["day"], v + COST - sum(daymean[f["day"]]) / len(daymean[f["day"]])))
                explore[f"{'多' if side > 0 else '空'}_{cnd}_{k}"] = {"yes": stats(yes), "no": stats(no), "vs_day": boot(pr)}
    res["explore"] = explore
    # 外盤比例分組（13:00 累計外盤佔比，分得出量夠的才算）
    buckets = [(0, .25), (.25, .4), (.4, .6), (.6, .75), (.75, 1.01)]
    res["ratio_buckets"] = {f"{a:.2f}-{b:.2f}": {k: stats([f[rk] - COST for f in feats if f["ok"] and f["ratio"] is not None and a <= f["ratio"] < b and f[rk] is not None])
                                                   for k, rk in (("close", "rc"), ("next", "rn"))} for a, b in buckets}
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    json.dump(res, open(os.path.join(HERE, "results", "tape.json"), "w"), ensure_ascii=False, indent=1)
    pc = lambda v: "—" if v is None else f"{v * 100:+.2f}%"   # noqa: E731
    print(f"天數 {len(res['days'])}（{res['days'][0] if res['days'] else ''}～{res['days'][-1] if res['days'] else ''}）、訊號 {len(sigs)} 個、股票×天 {len(feats)}")
    for k in ("close", "next"):
        s_, b_, df = res["sig"][k], res["base"][k], res["diff"][k]
        print(f"[{k}] 訊號 n={s_['n']} 勝率 {s_['win']} 平均 {pc(s_['mean'])}｜對照 平均 {pc(b_['mean'])}｜差 {df and pc(df['mean'])} [{df and pc(df['lo'])}, {df and pc(df['hi'])}] p={df and df['p']} q={df and df.get('q')}")
    for k, v in explore.items():
        print(k, "成立", v["yes"], "不成立", v["no"], "比同天平均", v["vs_day"] and {x: v["vs_day"][x] for x in ("mean", "lo", "hi", "p", "n")})
    for k, v in res["ratio_buckets"].items():
        print("外盤", k, v)


if __name__ == "__main__":
    main()
