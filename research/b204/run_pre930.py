"""B204 探索（看到盤前試撮結果才加的，不算檢定）：盤前標到的股票，用 09:30 以前的外盤比例（盤中掛單 1 分 K）分組，
09:30 價 → 收盤、→ 隔天收盤。跟 pre_day 的「整天外盤比例」不同，這個不偷看答案。
python research/b204/run_pre930.py（要先有 tape_bars.csv.gz、pre_day.json、daily_pre.json）"""
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_tape import COST, load, price_at  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
M930 = 9 * 60 + 30


def main():
    bars, _, close, daily = load()
    pre = json.load(open(os.path.join(HERE, "data", "pre_day.json")))
    dp = json.load(open(os.path.join(HERE, "data", "daily_pre.json")))
    out = []
    for x in pre:
        if not (x.get("surge") or x.get("limit_flip") or x.get("green_flip")):
            continue
        bs = bars.get((x["day"], str(x["sid"])))
        if not bs:
            continue
        sub = [bs[k] for k in sorted(bs) if k <= M930]
        B, S = sum(b["buy"] for b in sub), sum(b["sell"] for b in sub)
        p = price_at(bs, M930)
        if B + S < 100 or not p:
            continue
        d = dp.get(str(x["sid"])) or daily.get(str(x["sid"])) or {}
        nx = sorted(k for k in d if k > x["day"])
        c = x.get("close") or (d.get(x["day"]) or [None, None])[1]
        out.append({"day": x["day"], "sid": x["sid"], "r930": B / (B + S), "rc": c / p - 1 - COST if c else None,
                    "rn": d[nx[0]][1] / p - 1 - COST if nx else None})
    res = {"n": len(out), "buckets": {}}
    for a, b in ((0, .4), (.4, .5), (.5, .6), (.6, .75), (.75, 1.01)):
        g = [o for o in out if a <= o["r930"] < b]
        res["buckets"][f"{a:.2f}-{b:.2f}"] = {k: {"n": len(v), "mean": round(statistics.mean(v), 5) if v else None,
                                                   "win": round(sum(t > 0 for t in v) / len(v), 3) if v else None, "days": len({o["day"] for o in g})}
                                              for k, v in (("close", [o["rc"] for o in g if o["rc"] is not None]), ("next", [o["rn"] for o in g if o["rn"] is not None]))}
    json.dump(res, open(os.path.join(HERE, "results", "pre930.json"), "w"), ensure_ascii=False, indent=1)
    print("標到、有 09:30 前內外盤的：", len(out))
    for k, v in res["buckets"].items():
        print("09:30 外盤", k, v)


if __name__ == "__main__":
    main()
