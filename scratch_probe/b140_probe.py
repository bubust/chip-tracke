"""暫時檢查：B140 個股借券打開前後的訊號比較——抓原始資料（用完刪）"""
import json, sys, time
import httpx
sys.path.insert(0, ".")
from wave import data as D

B = "https://qiangni-tactics.fly.dev"
c = httpx.Client(timeout=120)
out = {"params": c.get(f"{B}/api/params").json(), "watchlist": c.get(f"{B}/api/watchlist").json(), "stocks": {}, "sbl": {}}
sids = [str(r.get("stock_id")) for r in out["watchlist"] if r.get("stock_id")]
for s in sids:
    try:
        r = c.get(f"{B}/api/stock/{s}", params={"days": 60})
        out["stocks"][s] = r.json().get("data") if r.status_code == 200 else {"status": r.status_code}
    except Exception as e:
        out["stocks"][s] = {"err": repr(e)[:200]}
    time.sleep(0.3)
dates = sorted({str(x.get("date")) for v in out["stocks"].values() if isinstance(v, list) for x in v})[-45:]
want = set(sids)
for d in dates:
    iso = f"{d[:4]}-{d[4:6]}-{d[6:]}"
    day = {}
    for m in ("twse", "tpex"):
        try:
            for r in D.parse_sbl(D._sbl_get(m, iso), m):
                if r["sid"] in want:
                    day[r["sid"]] = [r["prev"], r["bal"]]
        except Exception as e:
            day[f"_err_{m}"] = repr(e)[:200]
        time.sleep(2)
    out["sbl"][d] = day
json.dump(out, open("scratch_probe/b140_raw.json", "w", encoding="utf-8"), ensure_ascii=False)
print(len(sids), "檔", len(dates), "天")
