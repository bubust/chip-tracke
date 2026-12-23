"""B229 考試（名單在 results/final.json 先固定）。python research/b229/exam.py [2020]：不加＝考試 A（2025～），加 2020＝考試 B（從沒看過的 2020 年）"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import turn as T  # noqa: E402


def boot(x, p, mon, n=2000, seed=0):
    d = x - np.nanmean(p, 1)
    u = np.unique(mon)
    s, c = np.array([d[mon == m].sum() for m in u]), np.array([(mon == m).sum() for m in u])
    j = np.random.default_rng(seed).integers(0, len(u), (n, len(u)))
    b = s[j].sum(1) / c[j].sum(1)
    return d.mean(), np.percentile(b, [2.5, 97.5]), min(1.0, 2 * min((b <= 0).mean(), (b >= 0).mean()) + 1 / n)


def bh(p):
    p, m = np.asarray(p), 1.0
    o, q = np.argsort(p), np.empty(len(p))
    for k in range(len(p) - 1, -1, -1):
        m = min(m, p[o[k]] * len(p) / (k + 1))
        q[o[k]] = m
    return q


def load20():
    """2020 年（fetch.py 抓的）；沿用 b228 lib.load 的整理，只換檔案"""
    import data as D27
    old = D27.load5
    D27.load5 = lambda path=None: old(os.path.join(HERE, "data", "tx5_2020.csv.gz"))
    try:
        return T.L.load()
    finally:
        D27.load5 = old


def run(b, d0, d1, rules):
    cx = T.ctx(b)
    sg = T.signals(cx)
    out = []
    for r in rules:
        v = T.score(cx, sg[r["sig"]], r, d0, d1, seed=11, full=True)
        if "ret" not in v:
            out.append({"name": T.rule(r), **v})
            continue
        dt = b.date[v["i"]]
        d, ci, p = boot(v["x"], v["p"], np.array([z[:7] for z in dt]))
        yr = np.array([z[:4] for z in dt])
        P = T.L.P0
        o = {k: float(z) for k, z in v.items() if np.isscalar(z)}
        o.update(name=T.rule(r), diff=d * P, ci=[float(z * P) for z in ci], p=float(p), ret04=float((v["x"].mean() - .0002) * P),
                 yr={str(y): [int((yr == y).sum()), float(v["x"][yr == y].mean() * P), float((v["x"][yr == y] > 0).mean())] for y in np.unique(yr)},
                 side={n: [int((v["sd"] == s).sum()), float(v["x"][v["sd"] == s].mean() * P), float((v["x"][v["sd"] == s] > 0).mean())] for n, s in (("多", 1), ("空", -1)) if (v["sd"] == s).any()})
        out.append(o)
    for o, q in zip(out, bh([o.get("p", 1.0) for o in out])):
        o["q"] = float(q)
    return out


def show(o):
    if "ret" not in o:
        return f"{o['name']}：只有 {o['n']} 筆"
    return (f"{o['name']}\n   {o['n']:.0f} 筆 勝率 {o['win']:.0%}（打平要 {o['be']:.0%}，隨便 {o['pwin']:.0%}） 每筆 {o['pts']:+.0f} 點（隨便 {o['pret'] * 378:+.0f}） 差 {o['diff']:+.0f} [{o['ci'][0]:+.0f},{o['ci'][1]:+.0f}] "
            f"p{o['p']:.3f} q{o['q']:.2f} 成本加倍 {o['ret04']:+.0f} 停損中位 {o['stop']:.0f} 抱 {o['hold']:.1f}h {[(k, v[0], round(v[1]), round(v[2], 2)) for k, v in o['yr'].items()]} {[(k, v[0], round(v[1]), round(v[2], 2)) for k, v in o['side'].items()]}")


if __name__ == "__main__":
    fin = json.load(open(os.path.join(HERE, "results", "final.json")))
    if len(sys.argv) > 1:
        b, d0, d1, nm = load20(), "2020-05-20", "2021-01-01", "exam_2020.json"
    else:
        b, d0, d1, nm = T.L.load(), "2025-01-01", "2027", "exam.json"
    res = run(b, d0, d1, fin)
    json.dump(res, open(os.path.join(HERE, "results", nm), "w"), ensure_ascii=False, indent=1, default=float)
    for o in res:
        print(show(o))
