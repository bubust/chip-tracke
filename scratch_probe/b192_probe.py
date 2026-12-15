"""暫時（B192）：存正式站大盤解析快照（台指期、加權），本機重播新版面用；用完刪掉"""
import gzip
import json
import httpx
B = "https://qiangni-tactics.fly.dev"
for sym in ("TX", "TWII"):
    s = httpx.get(B + "/api/wave/snapshot", params={"sym": sym}, timeout=300).json()
    n = "TX" if sym == "TX" else "TWII"
    with gzip.open(f"scratch_probe/b192_snap_{n}.json.gz", "wt", encoding="utf-8") as fh:
        json.dump(s, fh, ensure_ascii=False)
    print(n, s.get("generated"), s.get("price"))
