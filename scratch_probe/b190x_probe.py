"""暫時檢查（B190 每個週期各管一件事）：正式站台指期每個週期的第一句做法、三格"""
import json
import httpx
B = "https://qiangni-tactics.fly.dev"
s = httpx.get(B + "/api/wave/snapshot", params={"sym": "TX", "force": 1}, timeout=300).json()
card = ((((s.get("nest") or {}).get("60m") or {}).get("tiers") or {}).get("card") or {})
v = card.get("views") or {}
out = [f"generated {s.get('generated')} price {s.get('price')}"]
for tf in ("15m", "30m", "60m", "1d", "1wk"):
    x = v.get(tf) or {}
    p = (x.get("plays") or [{}])
    t = x.get("tiles") or {}
    out.append(f"{tf}: [{p[0].get('tag')}] {p[0].get('t')}")
    out.append(f"   {t.get('lab')} 進 {(t.get('stop') or {}).get('price')} 停 {(t.get('down') or {}).get('price')} 出 {(t.get('up') or {}).get('price')}")
open("scratch_probe/b190x_out.txt", "w").write("\n".join(out))
print("\n".join(out))
