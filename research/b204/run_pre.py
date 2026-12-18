"""B204 盤前試撮初步回測（PLAN-B204 §5.2，規則先寫死）。進場＝開盤價，出場 ① 當天收盤 ② 隔天收盤；
對照＝同一天盯的、沒被標到的股票隨便挑 5 檔。資料只有正式站自己錄的 2～3 週，一律 △。
python research/b204/run_pre.py → research/b204/results/pre.json"""
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_tape import COST, bh, boot, stats  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "data")


def main():
    rows = json.load(open(os.path.join(D, "pre_day.json")))
    daily = json.load(open(os.path.join(D, "daily_pre.json")))

    def nxt(sid, day):
        d = daily.get(str(sid)) or {}
        ks = sorted(k for k in d if k > day)
        return d[ks[0]][1] if ks else None

    def ret(x, k):
        o = x.get("open")
        if not o:
            return None
        ex = x.get("close") if k == "close" else nxt(x["sid"], x["day"])
        if not ex and k == "close":
            ex = ((daily.get(str(x["sid"])) or {}).get(x["day"]) or [None, None])[1]
        return ex / o - 1 - COST if ex else None

    flag = lambda x: x.get("surge") or x.get("limit_flip") or x.get("green_flip")   # noqa: E731
    groups = {"🚀 低開急拉": lambda x: x.get("surge"), "⭐ 跌停翻平": lambda x: x.get("limit_flip"), "🔥 壓綠翻平": lambda x: x.get("green_flip"),
              "任一標記": flag, "任一標記＋開盤後外盤 ≥ 75%": lambda x: flag(x) and x.get("tape75")}
    rnd = random.Random(204)
    days = sorted({x["day"] for x in rows})
    pool = {d: [x for x in rows if x["day"] == d and not flag(x) and x.get("open")] for d in days}
    res = {"rule": "PLAN-B204 §5.2", "days": days, "n_rows": len(rows), "groups": {}}
    ps, keys = [], []
    for g, fn in groups.items():
        out = {}
        for k in ("close", "next"):
            sel, base, pairs = [], [], []
            for x in rows:
                if not fn(x):
                    continue
                r = ret(x, k)
                if r is None:
                    continue
                cs = [y for y in pool[x["day"]] if ret(y, k) is not None]
                pk = rnd.sample(cs, min(5, len(cs)))
                if not pk:
                    continue
                b = sum(ret(y, k) for y in pk) / len(pk)
                sel.append(r)
                base.append(b)
                pairs.append((x["day"], r - b))
            out[k] = {"sig": stats(sel), "base": stats(base), "diff": boot(pairs)}
            if out[k]["diff"] and out[k]["diff"]["p"] is not None:
                ps.append(out[k]["diff"]["p"])
                keys.append((g, k))
        res["groups"][g] = out
    for (g, k), q in zip(keys, bh(ps)):
        res["groups"][g][k]["diff"]["q"] = q
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    json.dump(res, open(os.path.join(HERE, "results", "pre.json"), "w"), ensure_ascii=False, indent=1)
    pc = lambda v: "—" if v is None else f"{v * 100:+.2f}%"   # noqa: E731
    print(f"天數 {len(days)}（{days[0] if days else ''}～{days[-1] if days else ''}）、列數 {len(rows)}")
    for g, out in res["groups"].items():
        for k, v in out.items():
            d = v["diff"]
            print(f"{g} [{k}] n={v['sig']['n']} 勝率 {v['sig']['win']} 平均 {pc(v['sig']['mean'])}｜對照 {pc(v['base']['mean'])}｜差 {d and pc(d['mean'])} "
                  f"[{d and d['lo'] is not None and pc(d['lo'])}, {d and d['hi'] is not None and pc(d['hi'])}] p={d and d['p']} q={d and d.get('q')}")


if __name__ == "__main__":
    main()
