"""暫時檢查：上線後正式站台指期即時價來源（B156）"""
import json, time, httpx
B = "https://qiangni-tactics.fly.dev"
out = []
for i in range(4):
    row = {"t": time.strftime("%H:%M:%S", time.gmtime(time.time() + 8 * 3600))}
    for s in ("TX", "TWII"):
        try:
            row[s] = httpx.get(B + "/api/wave/quote", params={"sym": s}, timeout=30).json()
        except Exception as e:
            row[s] = {"err": str(e)}
    out.append(row)
    time.sleep(15)
json.dump(out, open("scratch_probe/b156v.json", "w"), ensure_ascii=False, indent=1)
