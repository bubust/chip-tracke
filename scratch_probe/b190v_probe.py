"""暫時檢查（跟進 @fanny55520 核對她 12/15 晚）：正式站 TX 快照的 15 分 K → tx_live15.csv；舊版／引擎現在顯示什麼"""
import csv
import json
import httpx
B = "https://qiangni-tactics.fly.dev"
s = httpx.get(B + "/api/wave/snapshot", params={"sym": "TX", "force": 1}, timeout=300).json()
bars = ((s.get("chart") or {}).get("i15") or [])
with open("scratch_probe/tx_live15.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["ts", "o", "h", "l", "c", "v"])
    for b in bars:
        if b.get("partial"):
            continue
        w.writerow([int(b["time"]), b["open"], b["high"], b["low"], b["close"], b.get("volume") or 0])
t = (((s.get("nest") or {}).get("60m") or {}).get("tiers") or {})
card = t.get("card") or {}
v = card.get("views") or {}
out = [f"generated {s.get('generated')} price {s.get('price')} sess {json.dumps(s.get('sess'), ensure_ascii=False)}",
       f"struct {json.dumps({k: t.get(k) for k in ('dir', 'case', 'big', 'full', 'rebound')}, ensure_ascii=False)}",
       f"status {t.get('status')}", "lines:"] + [f"  {x}" for x in t.get("lines") or []]
out.append(f"bb.sub {json.dumps((t.get('bb') or {}).get('sub'), ensure_ascii=False)}")
for tf in ("15m", "30m", "60m", "1d", "1wk"):
    x = v.get(tf) or {}
    out.append(f"{tf} where: {x.get('where')}")
    out.append(f"{tf} plays: {json.dumps(x.get('plays'), ensure_ascii=False)}")
    out.append(f"{tf} tiles: {json.dumps(x.get('tiles'), ensure_ascii=False)}")
out.append(f"card pos: {json.dumps(card.get('pos'), ensure_ascii=False)}")
out.append(f"card flip: {card.get('flip')}")
eng = s.get("engine") or {}
for tf in ("1d", "60m", "15m"):
    out.append(f"引擎 {tf}: {(eng.get('texts') or {}).get(tf)}")
wv = s.get("waves") or {}
for k in ("big", "mid", "small", "intra", "intra30", "intra15"):
    w_ = wv.get(k) or {}
    ps = [(q.get("p"), q.get("t"), q.get("time") or q.get("ts") or q.get("d")) for q in (w_.get("pivots") or [])[-10:]]
    out.append(f"pivots {k}: {ps} tent {w_.get('tentative')}")
open("scratch_probe/b190v_out.txt", "w").write("\n".join(out))
print("\n".join(out))
