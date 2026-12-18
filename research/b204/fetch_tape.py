"""B204 抓正式站「盤中掛單」每天錄的 1 分 K、訊號、收盤（/api/tape/bars，留 45 天）＋ Yahoo 日 K（隔天收盤）。
在 GitHub Actions 跑（雲端 session 連不到正式站、Yahoo）。輸出 research/b204/data/：tape_bars.csv.gz、tape_sigs.json、tape_close.json、daily.json"""
import gzip
import json
import os
import time

import httpx

B = "https://qiangni-tactics.fly.dev"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
os.makedirs(OUT, exist_ok=True)
COLS = ["day", "sid", "m", "o", "h", "l", "c", "v", "buy", "sell", "bbuy", "bsell", "unk", "bid5", "ask5"]

from datetime import datetime, timedelta, timezone

TW = timezone(timedelta(hours=8))
now = datetime.now(TW)                                                # 盤中正式站每 6 秒在錄，不要去搶：等到 13:50 收完盤再抓
wait = (now.replace(hour=13, minute=50, second=0, microsecond=0) - now).total_seconds()
if now.weekday() < 5 and wait > 0:
    print(f"等到 13:50 再抓（{wait / 60:.0f} 分鐘）", flush=True)
    time.sleep(wait)
cl = httpx.Client(timeout=600)


def get(day):
    for k in range(4):
        r = cl.get(B + "/api/tape/bars", params={"day": day})
        try:
            return r.json()
        except Exception:     # noqa: BLE001
            print("bad", day, r.status_code, r.text[:300], flush=True)
            time.sleep(30 * (k + 1))
    raise SystemExit(f"{day} 抓不到")


first = get("19000101")                                               # 沒有資料的日子：只拿「有哪些天」
days = first.get("days") or []
print("days", days, flush=True)
sigs, close = [], []
with gzip.open(os.path.join(OUT, "tape_bars.csv.gz"), "wt") as f:
    f.write(",".join(COLS) + "\n")
    for d in days:
        r = get(d)
        time.sleep(5)
        for b in r.get("bars") or []:
            f.write(",".join("" if b.get(k) is None else str(b.get(k)) for k in COLS) + "\n")
        sigs += r.get("sigs") or []
        close += r.get("close") or []
        print(d, len(r.get("bars") or []), "bars", len(r.get("sigs") or []), "sigs", flush=True)
json.dump(sigs, open(os.path.join(OUT, "tape_sigs.json"), "w"), ensure_ascii=False)
json.dump(close, open(os.path.join(OUT, "tape_close.json"), "w"), ensure_ascii=False)

# Yahoo 日 K（不還原）：所有出現過的股票，近 3 個月
sids = sorted({str(x["sid"]) for x in close} | {str(x["sid"]) for x in sigs})
yh = httpx.Client(timeout=30, headers={"User-Agent": "Mozilla/5.0"})
daily = {}
for s in sids:
    for suf in (".TW", ".TWO"):
        try:
            j = yh.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{s}{suf}", params={"range": "3mo", "interval": "1d"}).json()
            res = (j.get("chart") or {}).get("result") or []
            if not res or not res[0].get("timestamp"):
                continue
            q = res[0]["indicators"]["quote"][0]
            ts = [time.strftime("%Y%m%d", time.gmtime(t + 8 * 3600)) for t in res[0]["timestamp"]]
            daily[s] = {d: [q["open"][i], q["close"][i]] for i, d in enumerate(ts) if q["close"][i] is not None}
            break
        except Exception as e:     # noqa: BLE001
            print("yahoo", s, suf, e, flush=True)
    time.sleep(0.15)
print("daily", len(daily), "/", len(sids), flush=True)
json.dump(daily, open(os.path.join(OUT, "daily.json"), "w"))
