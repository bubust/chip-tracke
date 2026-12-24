"""B232 移動停利大範圍測試（PLAN.md）。python research/b232/grid.py → results/res.json；grid.py fake a b → 假行情"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trail as W  # noqa: E402

T, X, P0, ENDS = W.T, W.X, W.P0, W.ENDS
TRAIN, EXAMS = ("2021-07-01", "2025-01-01"), (("2025～2026", "2025-01-01", "2027"), ("2020", "2020-05-20", "2021-01-01"))


def rules():
    """[(類, 名稱, 參數)]"""
    o = []
    for a in (0, .5, 1):
        for k in (.4, .6, .8, 1, 1.5, 2):
            o.append(("固定距離", f"賺過{a}U後最高減{k}U", dict(a=a, k=k)))
            for t in (1.5, 2):
                for tk in (.4, .6):
                    if tk < k:
                        o.append(("二段距離", f"賺過{a}U後減{k}U、過{t}U減{tk}U", dict(a=a, k=k, tight=t, tk=tk)))
    for a in (.5, 1, 1.5):
        for f in (.3, .5, .7):
            o.append(("留住幾成", f"賺過{a}U後留{f:.0%}", dict(a=a, f=f)))
        o.append(("保本", f"賺過{a}U後保本", dict(a=a, be=.05)))
    o += [("階梯", "每0.5U一階", dict(step=.5)), ("階梯", "每1U一階", dict(step=1.)), ("階梯", "實務階梯", dict(lad=1)), ("階梯", "統計階梯", dict(lad=2))]
    for lv in ("前2根", "前3根", "前6根", "前12根", "5分前低", "15分前K", "30分前K", "60分前K", "2ATR", "3ATR", "4ATR"):
        for a in (0, .5, 1):
            for bf in (0, .1):
                o.append((f"結構:{lv}", f"賺過{a}U後放{lv}低點" + ("再低0.1U" if bf else ""), dict(a=a, lv=lv, buf=bf)))
    for sg in ("破5均", "破10均", "破20均", "破60均", "破均價線", "5分反轉", "15分反轉", "30分反轉", "長黑吞噬", "連2根破EMA5"):
        for a in (0, .5, 1):
            for be in (-1, .05):
                if a or be < 0:
                    o.append((f"訊號:{sg}", f"賺過{a}U後{sg}就出" + ("＋保本" if be > 0 else ""), dict(a=a, sig=sg, be=be)))
    for a in (.5, 1):
        for r, r2 in ((.382, .236), (.382, 0), (.5, 0), (.618, 0)):
            o.append(("整段回撤", f"賺過{a}U後回撤{r}" + (f"（過2U改{r2}）" if r2 else ""), dict(a=a, rt=r, rt2=r2)))
        for g in (.5, .8):
            o.append(("收盤確認", f"賺過{a}U後收盤比最高低{g}U就出", dict(a=a, cg=g)))
    for hf in (.5, .7, 1, 1.5):
        for nm, r in (("不管", {}), ("保本", dict(a=hf, be=.05)), ("保本＋減0.7U", dict(a=hf, be=.05, k=.7)), ("統計階梯", dict(lad=2)), ("前6根低點", dict(a=hf, lv="前6根"))):
            o.append(("先出一半", f"+{hf}U出一半、其他{nm}", dict(half=hf, **r)))
    for h in (0, .3):
        for nm, r in (("不管", {}), ("前6根低點＋保本", dict(lv="前6根", be=.05)), ("最高減0.6U", dict(k=.6)), ("最高減1U", dict(k=1.)), ("5分前低", dict(lv="5分前低")), ("破20均就出", dict(sig="破20均"))):
            o.append(("先等後跟", f"滿1小時賺不到{h}U就出、之後{nm}", dict(h1=h, dl=12, **r)))
    for nm, r in (("不管", {}), ("統計階梯", dict(lad=2)), ("5分前低", dict(a=.5, lv="5分前低")), ("最高減1U", dict(a=.5, k=1.))):
        o.append(("時間收緊", f"滿1小時沒賺過0.5U就出、{nm}", dict(hg=.5, **r)))
        o.append(("時間收緊", f"滿1小時沒賺過0.5U就出＋13點後最高減0.4U、{nm}", dict(hg=.5, late=.4, **r)))
    for a in (0, .5):
        for lv in ("前2根", "前3根", "前6根"):
            o.append(("到關卡收緊", f"賺過{a}U又碰到關卡後放{lv}低點", dict(a=a, lv=lv, lvl=1)))
    return o


TALK = [("階梯", "實務階梯"), ("階梯", "統計階梯"), ("結構:5分前低", "賺過0.5U後放5分前低低點再低0.1U"), ("整段回撤", "賺過0.5U後回撤0.382（過2U改0.236）"), ("先出一半", "+0.7U出一半、其他保本"), ("先等後跟", "滿1小時賺不到0.3U就出、之後前6根低點＋保本")]


def groups(cx, v):
    """固定的分組：停損 1U、抱到日盤收盤，最多賺到幾 U"""
    return W.go(cx, v, W.end_of(cx, v, "日盤收盤"), {})[2]


def look(x, u, g):
    """三個「不要吐回去」的數字：吐光率、賺過 1U 留住幾成、賺過 2U 剩幾 U"""
    r = (x + W.C) / u
    a, b, c = g >= .5, g >= 1, g >= 2
    return [float((x[a] <= 0).mean()), float(r[b].mean() / g[b].mean()), float(r[c].mean()) if c.any() else 0.]


def practice(cx, rel, **k):
    v = W.entries(cx, rel, *TRAIN, **k)
    E = {e: W.end_of(cx, v, e) for e in ENDS}
    g, base = groups(cx, v), W.go(cx, v, E[ENDS[0]], {})[0]
    ys, b0, out = np.unique(v["yr"]), look(base, v["u"], g), []
    for fam, nm, r in [("不管", "不管", {})] + rules():
        for e in ENDS:
            x = W.go(cx, v, E[e], r)[0]
            d = x - base
            if not d.any():
                continue
            out.append(dict(fam=fam, nm=nm, end=e, r=r, n=len(x), pts=float(x.mean() * P0), win=float((x > 0).mean()), d=float(d.mean() * P0), t=float(d.mean() / d.std() * np.sqrt(len(d))), up=int(sum(d[v["yr"] == y].mean() >= 0 for y in ys)), g=look(x, v["u"], g)))
    for z in out:
        nb = [w["d"] for w in out if w["fam"] == z["fam"] and w["end"] == z["end"] and w is not z]
        z["nb"] = float(np.mean(nb)) if nb else z["d"]
    return dict(n=len(base), pts=float(base.mean() * P0), win=float((base > 0).mean()), g=b0), out


def choose(b0, pr, mx=4):
    got, seen = [], set()
    for z in sorted((z for z in pr if z["fam"] != "不管" and z["d"] >= 0 and z["g"][0] < b0["g"][0] and z["up"] >= 3 and z["nb"] >= 0), key=lambda z: -z["t"]):
        if z["fam"] not in seen and len(got) < mx:
            seen.add(z["fam"])
            got.append(z)
    return got


def boot(d, ym, B=2000, seed=7):
    """逐筆差距按月整塊重抽 → (下限, 上限, 單邊 p)"""
    k, inv = np.unique(ym, return_inverse=True)
    s, n = np.bincount(inv, d), np.bincount(inv)
    j = np.random.default_rng(seed).integers(0, len(k), (B, len(k)))
    m = s[j].sum(1) / n[j].sum(1)
    return float(np.percentile(m, 2.5) * P0), float(np.percentile(m, 97.5) * P0), float((np.sum(m <= 0) + 1) / (B + 1))


def dd(x):
    q = np.r_[0, np.cumsum(x)]
    return float((np.maximum.accumulate(q) - q).max() * P0)


def exam(cx, rel, d0, d1, picks, **k):
    v = W.entries(cx, rel, d0, d1, **k)
    va = W.entries(cx, rel, d0, d1, every=True, **k)
    b, u, g = cx["b"], v["u"], groups(cx, v)
    base = W.go(cx, v, W.end_of(cx, v, ENDS[0]), {})[0]
    out, rng = {}, np.random.default_rng(5)
    for nm, e, r in [("現在：抱1小時", ENDS[0], {})] + picks:
        x, ex, own = W.go(cx, v, W.end_of(cx, v, e), r)
        hold, K = ex - v["i"], 20
        w = {k: np.repeat(z, K) for k, z in v.items()}                 # 同樣進場、抱同樣久的分布但隨機配
        px = W.go(cx, w, np.minimum(w["i"] + rng.choice(hold, len(x) * K), len(b.c) - 1), {})[0]
        one = W.go(cx, va, W.end_of(cx, va, e), r, one=True)[0]
        one = one[~np.isnan(one)]
        lo, hi, p = boot(x - base, v["ym"])
        s = v["sd"]
        out[nm + "｜" + e] = dict(n=len(x), pts=float(x.mean() * P0), win=float((x > 0).mean()), d=float((x - base).mean() * P0), lo=lo, hi=hi, p=p, rnd=float(px.mean() * P0), g=look(x, u, g), dd=dd(x), sd=float(x.std() * P0), cut5=float(np.sort(x)[:-5].mean() * P0),
                                   hold=float(np.median(hold) / 12), long=float(x[s > 0].mean() * P0), short=float(x[s < 0].mean() * P0), one=[len(one), float(one.mean() * P0), dd(one)])
    return out, [int((g >= k).sum()) for k in (.5, 1, 2)]


if __name__ == "__main__":
    if len(sys.argv) > 1:
        for sd in range(int(sys.argv[2]), int(sys.argv[3])):
            cx, o = W.prep(T.L.fake(T.L.load(), sd)), {}
            for rel in (1, -1):
                b0, pr = practice(cx, rel)
                got = choose(b0, pr)
                o[str(rel)] = [got[0]["t"] if got else 0., len(got), max(z["t"] for z in pr)]
            json.dump(o, open(os.path.join(HERE, "results", f"fake_{sd}.json"), "w"))
        sys.exit()
    cx, c2 = W.prep(T.L.load()), W.prep(X.load20())
    f3 = lambda g: f"吐光{g[0]:.0%} 留{g[1]:.0%} 大單{g[2]:.2f}U"   # noqa: E731
    res = {"rules": len(rules()) * len(ENDS)}
    for rel, nm in ((1, "順"), (-1, "逆")):
        b0, pr = practice(cx, rel)
        got = choose(b0, pr)
        print(f"\n######## {nm} 練習 {b0['n']}筆 現在每筆{b0['pts']:+.1f} 勝{b0['win']:.0%} {f3(b0['g'])}；{len(pr)} 種裡每筆不輸現在的 {np.mean([z['d'] >= 0 for z in pr]):.0%}、吐光率較低的 {np.mean([z['g'][0] < b0['g'][0] for z in pr]):.0%}")
        for z in got:
            print(f"進考試 {z['fam']}｜{z['nm']}｜{z['end']} 每筆{z['pts']:+.1f} 差{z['d']:+.1f} t{z['t']:.2f} {z['up']}/4年 鄰居{z['nb']:+.1f} {f3(z['g'])}")
        tk = [z for q in TALK for z in rules() if (z[0], z[1]) == q]
        assert len(tk) == len(TALK)
        picks = [(z["nm"], z["end"], z["r"]) for z in got]
        picks += [(z[1], "日盤收盤", z[2]) for z in tk if (z[1], "日盤收盤") not in [(q[0], q[1]) for q in picks]] + [("不管", "日盤收盤", {})]
        res[nm] = dict(base=b0, practice=pr, picks=[[a, b, c] for a, b, c in picks], exam={})
        for lab, d0, d1 in EXAMS:
            o, ng = exam(c2 if lab == "2020" else cx, rel, d0, d1, picks)
            ks = [k for k in o if not k.startswith("現在")]
            for k, q in zip(ks, X.bh([o[k]["p"] for k in ks])):
                o[k]["q"] = float(q)
            res[nm]["exam"][lab] = dict(rows=o, groups=ng)
            print(f"== {nm} {lab}（賺過 .5／1／2U：{ng}）")
            for k, z in o.items():
                print(f"{k}：{z['n']}筆 每筆{z['pts']:+.0f} 勝{z['win']:.0%} 差{z['d']:+.0f}[{z['lo']:+.0f},{z['hi']:+.0f}] q{z.get('q', 1):.2f} 隨機時機{z['rnd']:+.0f} {f3(z['g'])} 回落{z['dd']:.0f} 去5大{z['cut5']:+.0f} 抱{z['hold']:.1f}h 多{z['long']:+.0f}空{z['short']:+.0f} 一次一筆{z['one'][0]}/{z['one'][1]:+.0f}/{z['one'][2]:.0f}")
    json.dump(res, open(os.path.join(HERE, "results", "res.json"), "w"), ensure_ascii=False, default=float)
