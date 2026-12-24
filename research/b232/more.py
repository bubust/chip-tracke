"""B232 補做：①15 分轉折進場走同一套 ②同樣抱到 60 分反轉，有移 vs 不移（逐筆相減）。python research/b232/more.py"""
import json
import os

import grid as G
import numpy as np
import trail as W

P0, END = W.P0, "抱到60分反轉"
cx, c2 = W.prep(W.T.L.load()), W.prep(W.X.load20())
PER = ((cx, "2021-07-01", "2025-01-01"), (cx, "2025-01-01", "2027"), (c2, "2020-05-20", "2021-01-01"))
out = {"same_hold": {}, "m15": {}}
R = {"不移": {}, "賺過0.5U留30%": dict(a=.5, f=.3), "賺過1U留20%": dict(a=1, f=.2), "0.7U出一半保本": dict(half=.7, a=.7, be=.05), "賺過1U回撤.382": dict(a=1, rt=.382), "3ATR": dict(a=.5, lv="3ATR"), "減2U": dict(k=2.), "減1U": dict(k=1.)}
for rel, nm in ((-1, "逆"), (1, "順")):
    S = [(c, W.entries(c, rel, a, z)) for c, a, z in PER]
    cat = lambda f: np.concatenate([f(c, v) for c, v in S])   # noqa: E731
    ym, yr, u, g = cat(lambda c, v: v["ym"]), cat(lambda c, v: v["yr"]), cat(lambda c, v: v["u"]), cat(G.groups)
    h1, x0 = cat(lambda c, v: W.go(c, v, W.end_of(c, v, "1小時"), {})[0]), cat(lambda c, v: W.go(c, v, W.end_of(c, v, END), {})[0])
    print("\n##", nm, len(h1), "抱1小時", round(h1.mean() * P0, 1))
    for k, r in R.items():
        q = [W.go(c, v, W.end_of(c, v, END), r) for c, v in S]
        x, own = np.concatenate([z[0] for z in q]), np.concatenate([z[2] for z in q])
        hold = np.concatenate([z[1] - v["i"] for z, (c, v) in zip(q, S)]) / 12
        night = np.concatenate([z[1] > c["send"][v["i"] + 1] for z, (c, v) in zip(q, S)])
        a, b, L = G.boot(x - x0, ym) if k != "不移" else (0, 0, 1), G.boot(x - h1, ym), G.look(x, u, g)
        o = out["same_hold"][f"{nm}｜{k}"] = dict(pts=float(x.mean() * P0), win=float((x > 0).mean()), g=L, vs_hold=[float((x - x0).mean() * P0), *a], vs_1h=[float((x - h1).mean() * P0), *b], dd=G.dd(x), hold=[float(np.median(hold)), float(hold.mean())], night=float(night.mean()), yr={int(y): round(float(x[yr == y].mean() * P0), 1) for y in np.unique(yr)}, peak=[float((own >= .5).mean()), float((((x + W.C) <= 0) & (own >= .5)).sum() / (own >= .5).sum())])
        print(f"{k}：每筆{o['pts']:+.1f} 勝{o['win']:.0%} 吐光{L[0]:.0%} 自己路上吐光{o['peak'][1]:.0%} 大單{L[2]:.2f}U 比不移{o['vs_hold'][0]:+.1f}[{a[0]:+.0f},{a[1]:+.0f}] 比抱1小時{o['vs_1h'][0]:+.1f}[{b[0]:+.0f},{b[1]:+.0f}] 回落{o['dd']:.0f} 抱{o['hold'][0]:.1f}/{o['hold'][1]:.1f}h 過盤{o['night']:.0%} {o['yr']}")
for lab, kw, rel in (("順日線、15分轉折", dict(big="日線", tf=15), 1), ("逆60分、15分轉折", dict(big="60分", tf=15), -1)):
    b0, pr = G.practice(cx, rel, **kw)
    got = G.choose(b0, pr)
    print(f"\n#### {lab} 練習 {b0['n']}筆 {b0['pts']:+.1f} 吐光{b0['g'][0]:.0%}")
    picks = [(z["nm"], z["end"], z["r"]) for z in got] + [("不管", END, {})]
    o = out["m15"][lab] = dict(base=b0, picks=[dict(nm=z["nm"], end=z["end"], pts=z["pts"], d=z["d"], t=z["t"], g=z["g"]) for z in got], exam={})
    for z in got:
        print("進考試", z["nm"], z["end"], f"每筆{z['pts']:+.1f} 差{z['d']:+.1f} t{z['t']:.2f} 吐光{z['g'][0]:.0%}")
    for p, d0, d1 in G.EXAMS:
        e, _ = G.exam(c2 if p == "2020" else cx, rel, d0, d1, picks, **kw)
        o["exam"][p] = e
        for k, z in e.items():
            print(p, f"{k}：{z['n']}筆 每筆{z['pts']:+.0f} 勝{z['win']:.0%} 差{z['d']:+.0f}[{z['lo']:+.0f},{z['hi']:+.0f}] p{z['p']:.3f} 吐光{z['g'][0]:.0%} 回落{z['dd']:.0f}")
json.dump(out, open(os.path.join(W.HERE, "results", "more.json"), "w"), ensure_ascii=False)
