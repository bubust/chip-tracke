"""暫時（跟進 @fanny55520 12/18 早）：正式站 TX 快照 → 15 分 K（tx_live15.csv）、日 K、整份快照；用完刪掉"""
import csv
import gzip
import json
import httpx
B = "https://qiangni-tactics.fly.dev"
s = httpx.get(B + "/api/wave/snapshot", params={"sym": "TX", "force": 1}, timeout=300).json()
with gzip.open("scratch_probe/b203_snap_TX.json.gz", "wt", encoding="utf-8") as fh:
    json.dump(s, fh, ensure_ascii=False)
with open("scratch_probe/tx_live15.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["ts", "o", "h", "l", "c", "v"])
    for b in (s.get("chart") or {}).get("i15") or []:
        if not b.get("partial"):
            w.writerow([int(b["time"]), b["open"], b["high"], b["low"], b["close"], b.get("volume") or 0])
print(s.get("generated"), s.get("price"))
