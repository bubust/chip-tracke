"""暫時檢查：存線上大盤解析快照（加權、台指期），本機截圖用（用完刪）"""
import json, httpx
for sym in ("TX", "TWII"):
    j = httpx.get("https://qiangni-tactics.fly.dev/api/wave/snapshot", params={"sym": sym}, timeout=240).json()
    json.dump(j, open(f"scratch_probe/snap_{sym}.json", "w", encoding="utf-8"), ensure_ascii=False)
    print(sym, j.get("generated"), j.get("price"))
