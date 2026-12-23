"""B227 頁面有沒有記憶：進場價被碰到的那根 15 分 K 收完後，同方向那張單變成什麼（讀 run.py 存的 data/orders.json；只描述，不檢定）"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import data as DT  # noqa: E402

m, *_ = DT.build()
O = json.load(open(os.path.join(HERE, "data", "orders.json")))
n = hit = again = same = gone = go = 0
mv = []
chg = pair = 0
for i in range(len(O) - 1):
    for od in O[i]:
        if not od or od["how"] != "stop":
            continue
        sd, p = od["side"], od["p"]
        nx = next((x for x in O[i + 1] if x and x["side"] == sd), None)
        if nx and nx["how"] == "stop":
            pair += 1
            chg += abs(nx["p"] / p - 1) > 1e-4
        if (m.h[i + 1] >= p) if sd > 0 else (m.l[i + 1] <= p):
            hit += 1
            if nx is None:
                gone += 1
            elif nx["how"] == "stop":
                again += 1
                mv.append(sd * (nx["p"] - p) / p * 100)
            else:
                go += 1
r = {"等突破的單被碰到": hit, "下一刻又顯示「等」新的價": again / hit, "下一刻變成「可以進」": go / hit, "下一刻整張不見": gone / hit,
     "新的進場價離原本多遠％（中位數）": float(np.median(mv)), "沒事時每 15 分鐘進場價就變的比例": chg / pair}
json.dump(r, open(os.path.join(HERE, "results", "memory.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps(r, ensure_ascii=False, indent=1))
