"""B209 回測：大段換手規則（PLAN.md 跑之前寫死）。同 research/b199/run.py（B200）那一套，舊版（FLIP=None）、新版（FLIP=0.786）各跑一次
python research/b209/run.py → results/b209.json、印出摘要（要先有 research/b199/data/twii_15m.csv、research/force/data/twii_d.csv）"""
import importlib.util
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location("b199run", os.path.join(ROOT, "research", "b199", "run.py"))
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)
BR = R.BR
_build = BR.build
SEEN = {"n": 0, "flip": 0}


def build_rec(*a, **k):
    b = _build(*a, **k)
    if b:
        SEEN["n"] += 1
        SEEN["flip"] += int(bool(b.get("flip")))
    return b


BR.build = build_rec


def run(flip):
    BR.FLIP = flip
    R.RNG = np.random.default_rng(200)
    SEEN.update(n=0, flip=0)
    trades, plac = R.main()
    res = {"all": R.summ(trades), "long": R.summ([t for t in trades if t["side"] > 0]), "short": R.summ([t for t in trades if t["side"] < 0]),
           "placebo": R.summ([dict(p, entry=0, stop=0) for p in plac]) if plac else {}, "flip_share": round(SEEN["flip"] / max(1, SEEN["n"]), 4)}
    for y in sorted({t["date"][:4] for t in trades}):
        res[f"y{y}"] = R.summ([t for t in trades if t["date"][:4] == y])
    tests = {}
    for nm, f in (("A 全部", lambda t: True), ("B 只做多", lambda t: t["side"] > 0), ("C 只做空", lambda t: t["side"] < 0)):
        tr = [t for t in trades if f(t)]
        pl = [p for p in plac if f(p)]
        tests[nm] = R.boot([t["R"] for t in tr], [p["R"] for p in pl], np.array([t["date"][:7] for t in tr]), np.array([p["date"][:7] for p in pl]))
    q = R.bh({k: (v or {}).get("p") for k, v in tests.items()})
    for k in tests:
        if tests[k]:
            tests[k]["q"] = round(q.get(k, 1.0), 4)
    res["tests"] = tests
    return res, trades


def boot_mean(x, nb=2000, seed=209):
    x = np.asarray(x, float)
    rng = np.random.default_rng(seed)
    ms = np.sort([rng.choice(x, len(x)).mean() for _ in range(nb)])
    return [round(float(ms[int(.025 * nb)]), 4), round(float(ms[int(.975 * nb)]), 4)]


if __name__ == "__main__":
    old, to = run(None)
    new, tn = run(0.786)
    out = {"old": old, "new": new, "old_ci": boot_mean([t["R"] for t in to]) if to else None,
           "new_ci": boot_mean([t["R"] for t in tn]) if tn else None}
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    json.dump({"res": out, "trades_old": to, "trades_new": tn}, open(os.path.join(HERE, "results", "b209.json"), "w"), ensure_ascii=False, indent=1, default=float)
    print(json.dumps(out, ensure_ascii=False, indent=1, default=float))
