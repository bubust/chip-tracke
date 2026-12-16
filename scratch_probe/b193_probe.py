"""暫時（跟進 @fanny55520 12/16 早）：正式站 TX 快照的 15 分 K → tx_live15.csv、整份快照（本機重播用）、舊版／引擎現在顯示什麼；用完刪掉"""
import csv
import gzip
import json
import httpx
B = "https://qiangni-tactics.fly.dev"
s = httpx.get(B + "/api/wave/snapshot", params={"sym": "TX", "force": 1}, timeout=300).json()
with gzip.open("scratch_probe/b193_snap_TX.json.gz", "wt", encoding="utf-8") as fh:
    json.dump(s, fh, ensure_ascii=False)
with open("scratch_probe/tx_live15.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["ts", "o", "h", "l", "c", "v"])
    for b in (s.get("chart") or {}).get("i15") or []:
        if not b.get("partial"):
            w.writerow([int(b["time"]), b["open"], b["high"], b["low"], b["close"], b.get("volume") or 0])
t = (((s.get("nest") or {}).get("60m") or {}).get("tiers") or {})
out = [f"generated {s.get('generated')} price {s.get('price')}", f"status {t.get('status')}"] + [f"  {x}" for x in t.get("lines") or []]
out.append(f"brief {json.dumps(s.get('brief'), ensure_ascii=False)[:3000]}")
open("scratch_probe/b193_out.txt", "w").write("\n".join(out))
print("\n".join(out))
