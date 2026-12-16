"""B189 開盤後檢查：盤中掛單、永豐狀態、盤前試撮"""
import json, time, httpx
B = "https://qiangni-tactics.fly.dev"
out = []
for i in range(2):
    row = {"t": time.strftime("%H:%M:%S", time.gmtime(time.time() + 28800))}
    for k, u in (("sj", "/api/sj/status"), ("tape", "/api/tape/status"), ("pre", "/api/preopen/status")):
        try:
            row[k] = httpx.get(B + u, timeout=60).json()
        except Exception as e:
            row[k] = {"err": str(e)}
    out.append(row)
    if i == 0:
        time.sleep(70)
json.dump(out, open("scratch_probe/b189d.json", "w"), ensure_ascii=False, indent=1)
