"""暫時檢查（B146 上線後）：正式站 🔥 盤中掛單 API"""
import json
import httpx
B = "https://qiangni-tactics.fly.dev"
out = {}
for k, u in (("status", "/api/tape/status"), ("bars", "/api/tape/bars")):
    try:
        r = httpx.get(B + u, timeout=60)
        out[k] = {"code": r.status_code, "body": r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text[:300]}
    except Exception as e:  # noqa: BLE001
        out[k] = {"err": str(e)}
json.dump(out, open("scratch_probe/tape.json", "w"), ensure_ascii=False)
print(json.dumps(out, ensure_ascii=False)[:500])
