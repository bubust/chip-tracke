"""暫時檢查：盤中掛單線上資料＋MIS 原始快照（B150）"""
import json, time
import httpx
B = "https://qiangni-tactics.fly.dev"
out = {}
for k, u in (("status", "/api/tape/status"), ("bars", "/api/tape/bars")):
    try:
        out[k] = httpx.get(B + u, timeout=120).json()
    except Exception as e:
        out[k] = {"err": str(e)}
raw = []
c = httpx.Client(timeout=10, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://mis.twse.com.tw/stock/index.jsp"})
try:
    c.get("https://mis.twse.com.tw/stock/index.jsp")
except Exception as e:
    raw.append({"err": str(e)})
for i in range(20):
    try:
        r = c.get("https://mis.twse.com.tw/stock/api/getStockInfo.jsp",
                  params={"ex_ch": "tse_3711.tw|tse_2330.tw|tse_2881.tw", "json": "1", "delay": "0", "_": str(int(time.time() * 1000))})
        raw.append({"t": time.time(), "msg": [{k: m.get(k) for k in ("c", "z", "v", "tv", "b", "a", "g", "f", "t", "tlong", "%")} for m in r.json().get("msgArray", [])]})
    except Exception as e:
        raw.append({"t": time.time(), "err": str(e)})
    time.sleep(6)
out["raw"] = raw
json.dump(out, open("scratch_probe/b150.json", "w"), ensure_ascii=False)
print(len(raw))
