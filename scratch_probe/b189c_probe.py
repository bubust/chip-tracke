"""B189 上線後檢查：正式站 /api/sj/status、即時價來源"""
import json, time, httpx
B = "https://qiangni-tactics.fly.dev"
out = []
for i in range(8):
    row = {"t": time.strftime("%H:%M:%S", time.gmtime(time.time() + 28800))}
    for k, u in (("sj", "/api/sj/status"), ("TX", "/api/wave/quote?sym=TX"), ("TWII", "/api/wave/quote?sym=TWII")):
        try:
            row[k] = httpx.get(B + u, timeout=30).json()
        except Exception as e:
            row[k] = {"err": str(e)}
    out.append(row)
    if (row["sj"] or {}).get("state") in ("ok", "fail", "off") and i >= 2:
        break
    time.sleep(20)
json.dump(out, open("scratch_probe/b189c.json", "w"), ensure_ascii=False, indent=1)
