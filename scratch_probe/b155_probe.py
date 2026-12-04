"""暫時檢查：大盤解析即時價卡住（B155）——正式站 /api/wave/quote 跟鉅亨原始報價每 15 秒比 3 分鐘"""
import json
import time
import httpx
B = "https://qiangni-tactics.fly.dev"
CQ = "https://ws.api.cnyes.com/ws/api/v1/quote/quotes/"
SYM = {"TX": "TWF:TXF:FUTURES", "TWII": "TWS:TSE01:INDEX"}
UA = {"User-Agent": "Mozilla/5.0"}
out = []
for i in range(13):
    row = {"t": time.time()}
    for s in ("TX", "TWII"):
        try:
            row["site_" + s] = httpx.get(B + "/api/wave/quote", params={"sym": s}, timeout=30).json()
        except Exception as e:
            row["site_" + s] = {"err": str(e)}
        try:
            j = httpx.get(CQ + SYM[s], params={"column": "G"}, headers=UA, timeout=15).json()
            d = (j.get("data") or [{}])[0]
            row["cnyes_" + s] = {k: d.get(k) for k in ("6", "11", "12", "13", "19", "21", "200007", "200009", "0", "200010")}
        except Exception as e:
            row["cnyes_" + s] = {"err": str(e)}
    out.append(row)
    print(json.dumps(row, ensure_ascii=False)[:400], flush=True)
    time.sleep(15)
try:
    snap = httpx.get(B + "/api/wave/snapshot", params={"sym": "TX"}, timeout=120).json()
    out.append({"snap": {k: snap.get(k) for k in ("generated", "price", "asof", "sym")}})
except Exception as e:
    out.append({"snap_err": str(e)})
json.dump(out, open("scratch_probe/b155.json", "w"), ensure_ascii=False)
