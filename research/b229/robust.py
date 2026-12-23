"""最穩那個規則的鄰近參數（看完考試 A 才加，只看穩不穩，不拿來改規則）→ results/robust.json"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import turn as T  # noqa: E402

b = T.L.load()
cx = T.ctx(b)
sg = T.signals(cx)
yr = np.array([d[:4] for d in b.date]).astype(int)
out = []
base = dict(sig="30分早抓1U", cond="順60分＋日盤", st=1, tg=99., tm=12, md=0)
var = [("原本", {}), ("抱 30 分鐘", {"tm": 6}), ("抱 2 小時", {"tm": 24}), ("抱 4 小時", {"tm": 48}), ("抱到收盤", {"tm": -1}), ("停損放轉折點外", {"st": 0}), ("停利 0.5U", {"tg": .5}), ("停利 1U", {"tg": 1.}),
       ("早一點進 0.75U", {"sig": "30分早抓0.75U"}), ("早一點進 0.5U", {"sig": "30分早抓0.5U"}), ("改 15 分轉折", {"sig": "15分早抓1U"}), ("改 5 分轉折", {"sig": "5分早抓1U"}),
       ("不看 60 分方向", {"cond": "日盤"}), ("跟 60 分反方向", {"cond": "逆60分"}), ("日夜都做", {"cond": "順60分"}), ("只做夜盤", {"cond": "順60分＋夜盤"}), ("等拉回 0.5 才進", {"sig": "30分等拉回0.5轉向"})]
for nm, v in var:
    r = {**base, **v}
    s = sg[r["sig"]]
    res = T.score(cx, s, r, "2021-07-01", "2027", K=10, full=True)
    y = yr[res["i"]]
    o = {"name": nm, **{k: float(z) for k, z in res.items() if np.isscalar(z)}, "yr": {int(a): [int((y == a).sum()), round(float(res["x"][y == a].mean() * 37800), 1)] for a in np.unique(y)}}
    out.append(o)
    print(f"{nm}：{o['n']:.0f} 筆 勝率 {o['win']:.0%}（打平 {o['be']:.0%}、隨便 {o['pwin']:.0%}） 每筆 {o['pts']:+.1f} 點（隨便 {o['pret'] * 378:+.1f}） t{o['t']:.1f}", {k: round(v[1]) for k, v in o["yr"].items()})
json.dump(out, open(os.path.join(HERE, "results", "robust.json"), "w"), ensure_ascii=False, indent=1)
