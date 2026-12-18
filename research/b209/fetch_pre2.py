"""B210 加測資料（GitHub Actions 抓；第 2 次）：
- research/b204/data/tape_*.{csv.gz,json}、daily.json：正式站盤中掛單 1 分 K（research/b204/fetch_tape.py，09:30 價、外盤比例）
- research/b204/data/daily_ohlc.json：盤前盯過的每一檔 Yahoo 日 K 開高低收（抱 3、5 天、最多漲跌）"""
import json
import os
import runpy
import time

import httpx

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
D = os.path.join(ROOT, "research", "b204", "data")
if not os.path.exists(os.path.join(D, "pre_day.json")):
    runpy.run_path(os.path.join(ROOT, "research", "b204", "fetch_pre.py"), run_name="__main__")
runpy.run_path(os.path.join(ROOT, "research", "b204", "fetch_tape.py"), run_name="__main__")
rows = json.load(open(os.path.join(D, "pre_day.json")))
yh = httpx.Client(timeout=30, headers={"User-Agent": "Mozilla/5.0"})
out = {}
for s in sorted({str(x["sid"]) for x in rows}):
    for suf in (".TW", ".TWO"):
        try:
            res = ((yh.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{s}{suf}", params={"range": "3mo", "interval": "1d"}).json()
                    .get("chart") or {}).get("result") or [])
            if not res or not res[0].get("timestamp"):
                continue
            q = res[0]["indicators"]["quote"][0]
            ts = [time.strftime("%Y%m%d", time.gmtime(t + 8 * 3600)) for t in res[0]["timestamp"]]
            out[s] = {d: [q["open"][i], q["high"][i], q["low"][i], q["close"][i]] for i, d in enumerate(ts) if q["close"][i] is not None}
            break
        except Exception as e:     # noqa: BLE001
            print("yahoo", s, suf, e, flush=True)
    time.sleep(0.15)
print("ohlc", len(out), flush=True)
json.dump(out, open(os.path.join(D, "daily_ohlc.json"), "w"))
