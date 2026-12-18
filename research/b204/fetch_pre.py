"""B204 抓正式站「盤前試撮」每天的結果（/api/preopen/days，pre_day 全部）＋ Yahoo 日 K（隔天收盤）。在 GitHub Actions 跑。
# 觸發用：B204 上線後抓
輸出 research/b204/data/pre_day.json、daily_pre.json"""
import json
import os
import time

import httpx

B = "https://qiangni-tactics.fly.dev"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
os.makedirs(OUT, exist_ok=True)
r = httpx.get(B + "/api/preopen/days", timeout=300)
print(r.status_code, flush=True)
j = r.json()
rows = j.get("rows") or []
print("days", j.get("days"), "rows", len(rows), flush=True)
json.dump(rows, open(os.path.join(OUT, "pre_day.json"), "w"), ensure_ascii=False)
yh = httpx.Client(timeout=30, headers={"User-Agent": "Mozilla/5.0"})
daily = {}
for s in sorted({str(x["sid"]) for x in rows}):
    for suf in (".TW", ".TWO"):
        try:
            res = ((yh.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{s}{suf}", params={"range": "3mo", "interval": "1d"}).json()
                    .get("chart") or {}).get("result") or [])
            if not res or not res[0].get("timestamp"):
                continue
            q = res[0]["indicators"]["quote"][0]
            ts = [time.strftime("%Y%m%d", time.gmtime(t + 8 * 3600)) for t in res[0]["timestamp"]]
            daily[s] = {d: [q["open"][i], q["close"][i]] for i, d in enumerate(ts) if q["close"][i] is not None}
            break
        except Exception as e:     # noqa: BLE001
            print("yahoo", s, suf, e, flush=True)
    time.sleep(0.15)
print("daily", len(daily), flush=True)
json.dump(daily, open(os.path.join(OUT, "daily_pre.json"), "w"))
