"""照 PLAN 的規則把進考試的名單固定下來（還沒看考試段）→ results/final.json"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
o = json.load(open(os.path.join(HERE, "results", "train.json")))
ok = [(v["t"], r, v) for r, v in zip(o["pick"], o["val"]) if "ret" in v and v["ret"] > 0 and v["win"] > v["be"] and v["edge"] > 0]
ok.sort(key=lambda z: -z[0])
fin = {"intraday": [{**r, "val": v} for _, r, v in ok[:5]],
       "daily": [{"sig": "日K轉折確認順向多", "mode": "M", "hold": 10, "stop": 0}, {"sig": "大方向MA200上・10天新高追", "mode": "N", "hold": 20, "stop": 0}]}
json.dump(fin, open(os.path.join(HERE, "results", "final.json"), "w"), ensure_ascii=False, indent=1)
for r in fin["intraday"]:
    print(r["cat"], r["sig"], r["filt"], "停利", r["tg"], "停損", r["st"], "時間", r["tm"], "複選 t", round(r["val"]["t"], 2))
