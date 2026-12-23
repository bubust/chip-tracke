"""B223 第二輪（用戶「多空都做 不要專注單向」）：④ 的反方向、兩個方向都掛；三個原始進場多空合計——規則見 PLAN.md「補充」
python research/b223/run2.py → results/b223b.json（要先有 research/b199/data/twii_15m.csv、research/force/data/twii_d.csv）"""
import importlib.util
import json
import os
import sys
from collections import defaultdict
from multiprocessing import Pool

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)


def mod(name, path):
    sp = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


R = mod("b199run", os.path.join(ROOT, "research", "b199", "run.py"))
G = {}


def init():
    m15, daily, b60, k60 = R.load()
    fk = {}
    for k, d in enumerate(m15.day):
        fk.setdefault(d, k)
    G.update(m15=m15, daily=daily, b60=b60, k60=k60, dix={d: i for i, d in enumerate(daily.date)}, fk=fk)


def one(i):
    b = R.plan_at(i, G["m15"], G["daily"], G["b60"], G["k60"], G["dix"], G["fk"])
    if not b:
        return None, None
    r = R.rows_of(b)
    e, s_, x_ = r.get("進場"), r.get("停損"), r.get("出場")
    o1 = None
    if e and s_ and x_ and e.get("p") is not None:
        o1 = {"how": e.get("how"), "p": e["p"], "stop": s_["p"], "target": x_["p"], "side": b["plan"]["side"], "tf": e.get("tf") or "日線"}
    ot, o2 = b["plan"]["other"], None
    if "S" in ot:
        o2 = {"how": "limit" if ot["now"] else "stop", "p": ot["E"], "stop": ot["S"], "target": ot["T"], "side": ot["side"], "tf": ot["tf"], "tn": ot["tn"]}
    return o1, o2


def fill_of(od, o, h, l):
    sd, p = od["side"], od["p"]
    f = None
    if od["how"] == "stop" and ((sd > 0 and h >= p) or (sd < 0 and l <= p)):
        f = max(o, p) if sd > 0 else min(o, p)
    if od["how"] == "limit" and ((sd > 0 and l <= p) or (sd < 0 and h >= p)):
        f = min(o, p) if sd > 0 else max(o, p)
    return f if f is not None and sd * (f - od["stop"]) > 0 and sd * (od["target"] - f) > 0 else None


def book(orders, use, m15, day_of, start, last):
    out, n, i, prev = [], len(m15), start, None
    O, H, L = m15.o.values, m15.h.values, m15.l.values
    while i < n - 1:
        a, b = orders[i]
        a, b = (a if "s" in use else None), (b if "o" in use else None)
        j, c = i + 1, []
        if a and i in last and prev and prev["how"] == "close" and a["side"] == prev["side"] and a["how"] == "limit":
            f = float(O[j])                                            # 日線收盤確認 → 隔天開盤進
            if a["side"] * (f - a["stop"]) > 0 and a["side"] * (a["target"] - f) > 0:
                c.append((0.0, f, a, False, "日線", "s"))
        prev = a
        if not c:
            for od, w in ((a, "s"), (b, "o")):
                f = fill_of(od, O[j], H[j], L[j]) if od and od["how"] in ("stop", "limit") else None
                if f is not None:
                    c.append((abs(f - O[j]), f, od, True, od["tf"], w))
        if c:
            _, f, od, fb, tf, w = min(c, key=lambda t: t[0])
            ex, why, jx, both = R.simulate(m15, j, od["side"], f, od["stop"], od["target"], fb, day_of)
            rr, pts = R.r_of(od["side"], f, od["stop"], ex)
            out.append({"date": m15.date[j], "side": od["side"], "tf": tf, "w": w, "entry": f, "stop": od["stop"], "target": od["target"], "exit": ex,
                        "why": why, "both": both, "R": rr, "pts": pts, "be": abs(f - od["stop"]) / abs(od["target"] - od["stop"])})
            i, prev = jx + 1, None
            continue
        i += 1
    return out


def placebo(tr, m15, day_of, start, rng):
    yr, by = m15.date.str[:4].values, defaultdict(list)
    for k in range(start, len(m15) - 2):
        by[yr[k]].append(k)
    out = []
    for t in tr:
        dS, dT, sd = abs(t["entry"] - t["stop"]) / t["entry"], abs(t["target"] - t["entry"]) / t["entry"], t["side"]
        for k in rng.choice(by[t["date"][:4]], 5):
            j = int(k) + 1
            e = float(m15.o[j])
            st, tg = e * (1 - sd * dS), e * (1 + sd * dT)
            ex, why, jx, both = R.simulate(m15, j, sd, e, st, tg, False, day_of)
            rr, pts = R.r_of(sd, e, st, ex)
            out.append({"date": m15.date[j], "side": sd, "entry": e, "stop": st, "R": rr, "pts": pts, "why": why, "both": both, "be": t["be"]})
    return out


def pack(tr, pl):
    s = R.summ(tr)
    if tr:
        s["be"] = round(float(np.mean([t["be"] for t in tr])), 4)
        s["win"] = s["pos"]
        s["yr"] = {y: [round(float(np.mean([t["R"] for t in tr if t["date"][:4] == y])), 3), sum(t["date"][:4] == y for t in tr)] for y in sorted({t["date"][:4] for t in tr})}
    s["plac"] = R.summ(pl)
    s["test"] = R.boot([t["R"] for t in tr], [p["R"] for p in pl], np.array([t["date"][:7] for t in tr]), np.array([p["date"][:7] for p in pl])) if tr else None
    return s


def main():
    init()
    m15 = G["m15"]
    days = list(dict.fromkeys(m15.day))
    start = G["fk"][days[60]]
    day_of = pd.Series(m15.day).map({d: n for n, d in enumerate(days)}).values
    last = set(np.where(np.r_[day_of[1:] != day_of[:-1], True])[0].tolist())
    with Pool(4, initializer=init) as p:
        res = p.map(one, range(start, len(m15)), chunksize=200)
    orders = [(None, None)] * start + res
    rng, out, T = np.random.default_rng(2231), {}, {}
    for nm, use in (("④ 現在（s）", "s"), ("反方向（−s）", "o"), ("兩個都掛", "so")):
        tr = book(orders, use, m15, day_of, start, last)
        pl = placebo(tr, m15, day_of, start, rng)
        T[nm] = tr
        out[nm] = {k: pack([t for t in tr if f(t)], [t for t in pl if f(t)]) for k, f in (("全部", lambda t: True), ("做多", lambda t: t["side"] > 0), ("做空", lambda t: t["side"] < 0))}
    out["有單比例"] = {"s": round(np.mean([o[0] is not None for o in res]), 3), "−s": round(np.mean([o[1] is not None for o in res]), 3),
                    "多": round(np.mean([any(x and x["side"] > 0 for x in o) for o in res]), 3), "空": round(np.mean([any(x and x["side"] < 0 for x in o) for o in res]), 3)}
    q = R.bh({k: out[k]["全部"]["test"]["p"] for k in ("反方向（−s）", "兩個都掛")})
    for k in q:
        out[k]["全部"]["test"]["q"] = round(q[k], 4)
    # 三個原始進場：多空合計
    B = mod("b223run", os.path.join(HERE, "run.py"))
    m = B.load()
    dates = m["date"].tolist()
    b = B.EN.bars(m.o, m.h, m.l, m.c, m.d.values, B.theta)
    st = int(np.argmax(m.d.values >= B.WARM))
    V = {s: B.EN.side_view(b, s) for s in (1, -1)}
    SG = {s: [x for x in B.EN.scan(V[s])[0] if x["i"] >= st] for s in V}
    first = json.load(open(os.path.join(HERE, "results", "b223.json")))["res"]
    pv, com = {"後段：" + first["best"]: first["back"]["test"]["p"]}, {}
    for nm, sp in B.ORIG.items():
        tr, sk = B.trades(V, SG, sp, dates)
        pl = B.placebo(V, tr, dates, st)
        com[nm] = {**B.summ(tr), "plac": B.summ(pl), "test": B.test(tr, pl), "skip": sk}
        pv[nm] = com[nm]["test"]["p"]
    q = R.bh(pv)
    for k in com:
        com[k]["test"]["q"] = round(q[k], 4)
    out["原始三個多空合計"] = com
    vd = lambda x: ("✅" if x["test"]["lo"] > 0 and x["test"].get("q", 1) < 0.05 and x.get("R_mean", x.get("R")) > 0 else "✗" if x["test"]["hi"] < 0 else "△")   # noqa: E731
    bt = lambda x: {"n": x["n"], "win": x["win"], "be": x.get("be", x.get("breakeven")), "R": x.get("R_mean", x.get("R")),   # noqa: E731
                    "rand": x["plac"].get("pos", x["plac"].get("win")), "rand_R": x["plac"].get("R_mean", x["plac"].get("R")), "v": vd(x)}
    site = {"src": "research/b223/run2.py（加權 15 分 K，2024-01～2026-12-17）"}
    for k, nm in (("s", "④ 現在（s）"), ("o", "反方向（−s）")):
        site[k] = {"1": bt(out[nm]["做多"]), "-1": bt(out[nm]["做空"])}
    site["orig"] = {k[:3]: bt(v) for k, v in com.items()}
    json.dump(site, open(os.path.join(ROOT, "wave", "entry_bt.json"), "w"), ensure_ascii=False, indent=1, default=float)
    json.dump({"res": out, "trades": T}, open(os.path.join(HERE, "results", "b223b.json"), "w"), ensure_ascii=False, indent=1, default=float)
    return out


if __name__ == "__main__":
    for k, v in main().items():
        print("==", k)
        for kk, x in (v.items() if isinstance(v, dict) else []):
            print("  ", kk, x if not isinstance(x, dict) else {a: x.get(a) for a in ("n", "win", "be", "breakeven", "R_mean", "R", "pts_sum", "sum", "mdd", "max_lose_streak", "risk_pts_med", "yr", "test") if a in x},
                  "" if not isinstance(x, dict) else ("隨機", x["plac"].get("pos", x["plac"].get("win")), x["plac"].get("R_mean", x["plac"].get("R"))))
