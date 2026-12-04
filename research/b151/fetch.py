"""B151 回測資料（GitHub Actions 抓；雲端 session 連不到正式站、Yahoo）
1. 正式站產業分類 → data/sectors.csv（sector_id,stock_id,name）
2. 每檔 Yahoo 還原日 K（2018-06 起）→ data/px/<sid>.csv（date,close,adj）；先試 .TW 再試 .TWO，可中斷續抓
3. 合成 data/adj.csv.gz（日期 × 股票的還原收盤），workflow 只 commit 這個和 sectors.csv"""
import csv
import gzip
import os
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
PX = os.path.join(OUT, "px")
os.makedirs(PX, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
BASE = "https://qiangni-tactics.fly.dev/sector"
P1 = int(time.mktime((2018, 6, 1, 0, 0, 0, 0, 0, 0)))


def sectors():
    secs = httpx.get(BASE + "/api/sectors", timeout=60).json()
    secs = secs.get("sectors", secs) if isinstance(secs, dict) else secs
    rows = []
    for s in secs:
        sid = s["sector_id"]
        j = httpx.get(f"{BASE}/api/sector/{sid}/stocks", timeout=60).json()
        st = j.get("stocks", j) if isinstance(j, dict) else j
        rows += [[sid, str(x.get("stock_id")), x.get("name")] for x in st]
        time.sleep(0.3)
    with open(os.path.join(OUT, "sectors.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["sector_id", "stock_id", "name"])
        w.writerows(rows)
    print(len(secs), "產業", len(rows), "筆", flush=True)
    return rows


def one(sid):
    path = os.path.join(PX, sid + ".csv")
    if os.path.exists(path):
        return "skip"
    for suf in (".TW", ".TWO"):
        for k in range(3):
            host = ("query1", "query2")[k % 2]
            try:
                r = httpx.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{sid}{suf}",
                              params={"period1": P1, "period2": int(time.time()), "interval": "1d", "events": "div,split",
                                      "includeAdjustedClose": "true"}, headers=UA, timeout=30)
                if r.status_code == 404:
                    break
                res = (r.json().get("chart") or {}).get("result")
                if not res:
                    break
                res = res[0]
                off = int(res["meta"].get("gmtoffset") or 28800)
                ts = res.get("timestamp") or []
                c = res["indicators"]["quote"][0]["close"]
                a = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or c
                if len(ts) < 30:
                    break
                with open(path + ".tmp", "w") as fh:
                    fh.write("date,close,adj\n")
                    seen = set()
                    for t, cc, aa in zip(ts, c, a):
                        if cc is None or aa is None:
                            continue
                        d = time.strftime("%Y%m%d", time.gmtime(t + off))
                        if d in seen:
                            continue
                        seen.add(d)
                        fh.write(f"{d},{cc},{aa}\n")
                os.replace(path + ".tmp", path)
                return suf
            except Exception as e:     # noqa: BLE001
                print(sid, suf, host, type(e).__name__, str(e)[:60], flush=True)
                time.sleep(3 * (k + 1))
    return "none"


rows = sectors()
ids = sorted({r[1] for r in rows if r[1] and r[1].isdigit()})
with ThreadPoolExecutor(6) as ex:
    res = list(ex.map(one, ids))
print({k: res.count(k) for k in set(res)}, flush=True)
data, dates = {}, set()
for sid in ids:
    p = os.path.join(PX, sid + ".csv")
    if not os.path.exists(p):
        continue
    with open(p) as fh:
        rd = csv.DictReader(fh)
        data[sid] = {r["date"]: r["adj"] for r in rd}
    dates |= set(data[sid])
dates = sorted(dates)
cols = sorted(data)
with gzip.open(os.path.join(OUT, "adj.csv.gz"), "wt", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["date"] + cols)
    for d in dates:
        w.writerow([d] + [(f"{float(data[s][d]):.4f}" if d in data[s] else "") for s in cols])
print("adj", len(dates), "天", len(cols), "檔", flush=True)
