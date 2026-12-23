"""B227 第一輪：網站現在的兩張進場單（wave/brief.py，規則不改）放到台指期 5 分 K 2021～2026（含夜盤）——規則見 PLAN.md
python research/b227/run.py → results/b227.json"""
import importlib.util
import json
import os
import sys
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
import data as DT  # noqa: E402
from wave import brief as BR, engine as E, intraday as I  # noqa: E402


def mod(name, path):
    sp = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


R2 = mod("b223run2", os.path.join(ROOT, "research", "b223", "run2.py"))
R = R2.R
WARM = 120
G = {}


def init():
    m15, daily, h60, k60, _ = DT.build()
    G.update(m15=m15, daily=daily, k60=k60)
    # 分 K 轉折：整段算一次（zigzag 只往前看，state_at 用當時確認過的＋進行中的極值，跟網站一樣）
    for nm, h, l, c, deg in (("15", m15.h, m15.l, m15.c, "intra15"), ("60", h60["h"], h60["l"], h60["c"], "intra")):
        G["p" + nm] = (E.zigzag(h, l, I.theta(h, l, c, E.deg_cfg(deg))), h, l)
        G["ci" + nm] = np.array([q["ci"] for q in G["p" + nm][0]])


def piv(nm, t):
    p, h, l = G["p" + nm]
    n = int(np.searchsorted(G["ci" + nm], t, side="right"))
    cf, tn = E.state_at(p[max(0, n - 20): n], h, l, t)              # 網站快照也只留最近 20 個
    return [{"p": float(q["p"]), "t": q["t"]} for q in cf + ([tn] if tn else [])]


def plan_at(i):
    m, d = G["m15"], G["daily"]
    di = int(m.day_of[i] - m.day_of[0])
    k0 = d.first[di]
    a = max(0, di - 300)
    dh = np.r_[d.h[a:di], m.h[k0:i + 1].max()]
    dl = np.r_[d.l[a:di], m.l[k0:i + 1].min()]
    dc = np.r_[d.c[a:di], m.c[i]]
    j60 = int(np.searchsorted(G["k60"], i, side="right")) - 1
    return BR.build(dh, dl, dc, float(m.c[i]), piv("60", j60), None, piv("15", i))


def one(i):
    b = plan_at(i)
    if not b:
        return None, None
    r = R.rows_of(b)
    e, s_, x_ = r.get("進場"), r.get("停損"), r.get("出場")
    o1 = o2 = None
    if e and s_ and x_ and e.get("p") is not None:
        o1 = {"how": e.get("how"), "p": e["p"], "stop": s_["p"], "target": x_["p"], "side": b["plan"]["side"], "tf": e.get("tf") or "日線"}
    ot = b["plan"]["other"]
    if "S" in ot:
        o2 = {"how": "limit" if ot["now"] else "stop", "p": ot["E"], "stop": ot["S"], "target": ot["T"], "side": ot["side"], "tf": ot["tf"], "tn": ot["tn"]}
    return o1, o2


class V:
    """run2.book 要的 .values 介面；simulate 直接讀 numpy"""

    def __init__(s, m):
        s.o, s.h, s.l, s.c, s.date = (pd.Series(x) for x in (m.o, m.h, m.l, m.c, m.date))
        s.n = len(m)

    def __len__(s):
        return s.n


def main():
    t0 = time.time()
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    init()
    m = G["m15"]
    day_of = m.day_of
    start = int(np.argmax(day_of >= day_of[0] + WARM))
    last = set(int(x) for x in G["daily"].last)
    with Pool(4, initializer=init) as p:
        res = p.map(one, range(start, len(m)), chunksize=500)
    orders = [(None, None)] * start + res
    json.dump(orders, open(os.path.join(HERE, "data", "orders.json"), "w"), ensure_ascii=False, default=float)
    print("進場單算完", round(time.time() - t0), "秒", flush=True)
    vm, rng, out, T = V(m), np.random.default_rng(227), {}, {}
    # simulate 逐根讀：換成 numpy，結果一樣
    fast = DT.M(o=m.o, h=m.h, l=m.l, c=m.c)
    sim0 = R.simulate
    R.simulate = lambda _m, *a: sim0(fast, *a)
    for nm, use in (("s 反向段方向", "s"), ("o 另一張", "o"), ("兩個都掛", "so")):
        tr = R2.book(orders, use, vm, day_of, start, last)
        pl = R2.placebo(tr, vm, day_of, start, rng)
        T[nm] = tr
        fs = {"全部": lambda t: True, "做多": lambda t: t["side"] > 0, "做空": lambda t: t["side"] < 0,
              "日盤進場": lambda t: "08:45" <= t["date"][11:16] < "13:45", "夜盤進場": lambda t: not ("08:45" <= t["date"][11:16] < "13:45")}
        out[nm] = {}
        for k, f in fs.items():
            ix = [j for j, t in enumerate(tr) if f(t)]
            out[nm][k] = R2.pack([tr[j] for j in ix], [pl[5 * j + z] for j in ix for z in range(5)])
        print(nm, round(time.time() - t0), "秒", flush=True)
    q = R.bh({k: out[k]["全部"]["test"]["p"] for k in out})
    for k in q:
        out[k]["全部"]["test"]["q"] = round(q[k], 4)
    json.dump({"res": out, "trades": T}, open(os.path.join(HERE, "results", "b227.json"), "w"), ensure_ascii=False, indent=1, default=float)
    for k, v in out.items():
        for kk, x in v.items():
            print(k, kk, {a: x.get(a) for a in ("n", "win", "be", "R_mean", "pts_mean", "pts_sum", "mdd", "max_lose_streak", "risk_pts_med", "yr", "test")},
                  "隨便", x["plac"].get("pos"), x["plac"].get("R_mean"))


if __name__ == "__main__":
    main()
