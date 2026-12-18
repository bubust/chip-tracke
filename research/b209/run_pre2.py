"""B210 盤前試撮三種標記加測（research/b209/PLAN-pre.md「加測」，看資料前寫死）
python research/b209/run_pre2.py → research/b209/results/pre2.json（要先有 research/b204/data/ 的 pre_day、daily_ohlc、tape_bars）"""
import json
import os
import random
import statistics
import sys
from collections import defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "research", "b204"))
from run_tape import COST, bh, boot, load, price_at, stats  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(ROOT, "research", "b204", "data")
M930 = 9 * 60 + 30
MARKS = {"🚀 低開急拉": "surge", "⭐ 跌停翻平": "limit_flip", "🔥 壓綠翻平": "green_flip"}
flag = lambda x: bool(x.get("surge") or x.get("limit_flip") or x.get("green_flip"))   # noqa: E731


def main():
    rows = json.load(open(os.path.join(D, "pre_day.json")))
    oh = json.load(open(os.path.join(D, "daily_ohlc.json")))
    bars, _, _, _ = load()
    rnd = random.Random(210)
    days = sorted({x["day"] for x in rows})

    def fut(x):                                                       # 當天之後的日 K（Yahoo）[(日, o, h, l, c)]
        d = oh.get(str(x["sid"])) or {}
        return [(k, *d[k]) for k in sorted(d) if k > x["day"]]

    def hold(x, n):                                                   # 開盤進，第 n 個交易日收盤出（當天＝第 1 天）
        o = x.get("open")
        if not o:
            return None
        if n == 1:
            c = x.get("close")
        else:
            f = fut(x)
            c = f[n - 2][4] if len(f) >= n - 1 else None
        return c / o - 1 - COST if c else None

    def at930(x):
        bs = bars.get((x["day"], str(x["sid"])))
        if not bs:
            return None
        p = price_at(bs, M930)
        sub = [bs[k] for k in bs if k <= M930]
        B, S = sum(b["buy"] for b in sub), sum(b["sell"] for b in sub)
        return {"p": p, "r": B / (B + S) if B + S >= 100 else None} if p else None

    def r930(x, k):
        a = at930(x)
        if not a:
            return None
        ex = x.get("close") if k == "close" else (lambda f: f[0][4] if f else None)(fut(x))
        return ex / a["p"] - 1 - COST if ex else None

    def mfe(x):                                                       # 5 個交易日內最多漲、最多跌（從開盤算）
        o = x.get("open")
        if not o or x.get("high") is None:
            return None
        f = fut(x)[:4]
        hi = max([x["high"]] + [q[2] for q in f if q[2]])
        lo = min([x["low"]] + [q[3] for q in f if q[3]])
        return hi / o - 1, lo / o - 1

    pool = {d: [x for x in rows if x["day"] == d and not flag(x) and x.get("open")] for d in days}
    pool930 = {d: [x for x in pool[d] if at930(x)] for d in days}
    alt = {d: [x for x in pool[d] if (x.get("low_pct") or 0) <= -0.03] for d in days}   # 試撮也跌 3% 以上、沒被標到

    res, ps, keys = {"days": days, "tests": {}}, [], []

    def comp(name, mk, sel_fn, ret_fn, pool_of, sample=True):
        sel, base, pairs = [], [], []
        for x in rows:
            if not x.get(MARKS[mk]) or not sel_fn(x):
                continue
            r = ret_fn(x)
            if r is None:
                continue
            cs = [y for y in pool_of[x["day"]] if ret_fn(y) is not None]
            if sample:
                cs = rnd.sample(cs, min(5, len(cs)))
            if not cs:
                continue
            b = sum(ret_fn(y) for y in cs) / len(cs)
            sel.append(r)
            base.append(b)
            pairs.append((x["day"], r - b))
        d = boot(pairs)
        res["tests"].setdefault(name, {})[mk] = {"sig": stats(sel), "base": stats(base), "diff": d}
        if d and d.get("p") is not None:
            ps.append(d["p"])
            keys.append((name, mk))

    for mk in MARKS:
        comp("1 09:30 進→收盤", mk, lambda x: True, lambda x: r930(x, "close"), pool930)
        comp("1 09:30 進→隔天收盤", mk, lambda x: True, lambda x: r930(x, "next"), pool930)
        for th in (0.75, 0.60):
            ok = (lambda t: lambda x: (at930(x) or {}).get("r") is not None and at930(x)["r"] >= t)(th)
            comp(f"2 09:30 外盤≥{th:.0%} 進→收盤", mk, ok, lambda x: r930(x, "close"), pool930)
            comp(f"2 09:30 外盤≥{th:.0%} 進→隔天收盤", mk, ok, lambda x: r930(x, "next"), pool930)
        for n in (3, 5):
            comp(f"3 開盤進→第 {n} 天收盤", mk, lambda x: True, (lambda n_: lambda x: hold(x, n_))(n), pool)
        comp("5 對照換成『也很低沒拉回』 開盤→收盤", mk, lambda x: True, lambda x: hold(x, 1), alt, sample=False)
        comp("5 對照換成『也很低沒拉回』 開盤→隔天收盤", mk, lambda x: True, lambda x: hold(x, 2), alt, sample=False)
    for (n, mk), q in zip(keys, bh(ps)):
        res["tests"][n][mk]["diff"]["q"] = q
    # 4 最多漲／最多跌（只列）
    ex = {}
    allp = [y for d in days for y in pool[d]]
    for mk in list(MARKS) + ["對照（沒被標到）"]:
        xs = [mfe(x) for x in (allp if mk.startswith("對照") else [x for x in rows if x.get(MARKS[mk])])]
        xs = [v for v in xs if v]
        if xs:
            ex[mk] = {"n": len(xs), "up_mean": round(statistics.mean(v[0] for v in xs), 4), "up_med": round(statistics.median(v[0] for v in xs), 4),
                      "dn_mean": round(statistics.mean(v[1] for v in xs), 4), "dn_med": round(statistics.median(v[1] for v in xs), 4)}
    res["mfe5"] = ex
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    json.dump(res, open(os.path.join(HERE, "results", "pre2.json"), "w"), ensure_ascii=False, indent=1)
    pc = lambda v: "—" if v is None else f"{v * 100:+.2f}%"   # noqa: E731
    print(f"天數 {len(days)}（{days[0]}～{days[-1]}）")
    for n, g in res["tests"].items():
        for mk, v in g.items():
            d = v["diff"] or {}
            print(f"{n}｜{mk} n={v['sig']['n']} 勝率 {v['sig']['win']} 平均 {pc(v['sig']['mean'])}｜對照 {pc(v['base']['mean'])}｜差 {pc(d.get('mean'))} "
                  f"[{pc(d.get('lo'))}, {pc(d.get('hi'))}] q={d.get('q')}")
    for mk, v in ex.items():
        print(f"4 五天內｜{mk} n={v['n']} 最多漲 平均 {pc(v['up_mean'])} 中位 {pc(v['up_med'])}｜最多跌 平均 {pc(v['dn_mean'])} 中位 {pc(v['dn_med'])}")


if __name__ == "__main__":
    main()
