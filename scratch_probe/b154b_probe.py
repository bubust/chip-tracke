"""暫時檢查：盤中掛單 perf 計時＋今天 1 分 K（B154）"""
import json
import httpx
B = "https://qiangni-tactics.fly.dev"
out = {}
for k, u in (("status", "/api/tape/status"), ("bars", "/api/tape/bars"), ("pre", "/api/preopen/status")):
    try:
        out[k] = httpx.get(B + u, timeout=120).json()
    except Exception as e:
        out[k] = {"err": str(e)}
json.dump(out, open("scratch_probe/b154b.json", "w"), ensure_ascii=False)
print({k: (v.get("perf") if k == "status" else len(str(v))) for k, v in out.items()})
