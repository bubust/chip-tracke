"""暫時（B193 第二次修正部署後）：正式站舊版有沒有照她 12/16 早、最上面她怎麼看；用完刪掉"""
import json
import httpx
B = "https://qiangni-tactics.fly.dev"
s = httpx.get(B + "/api/wave/snapshot", params={"sym": "TX", "force": 1}, timeout=300).json()
t = (((s.get("nest") or {}).get("60m") or {}).get("tiers") or {})
bb = t.get("bb") or {}
bd = (((bb.get("sub") or {}).get("five") or {}).get("bend")) or {}
out = [f"generated {s.get('generated')} price {s.get('price')}", f"status {t.get('status')}",
       f"bend {json.dumps({k: bd.get(k) for k in ('L', 'below', 'dz', 'ma60', 'T1', 'T2', 'T3')}, ensure_ascii=False)}"]
card = t.get("card") or {}
out.append("plays " + " / ".join(f"[{p.get('tag')}] {p.get('t')}" for p in card.get("plays") or []))
for tf in ("15m", "30m", "60m", "1wk"):
    v = (card.get("views") or {}).get(tf) or {}
    out.append(f"{tf} {((v.get('plays') or [{}])[0]).get('t')}")
b = s.get("brief") or {}
out.append(f"her {json.dumps(b.get('her'), ensure_ascii=False)}")
out.append(f"badge {json.dumps(b.get('badge'), ensure_ascii=False)} sys {(b.get('sys') or {}).get('label')}")
open("scratch_probe/b193c_check.txt", "w").write("\n".join(out))
print("\n".join(out))
