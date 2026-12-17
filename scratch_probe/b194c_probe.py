"""B194 上線後確認：舊版、她怎麼看、各週期"""
import json
import httpx
B = "https://qiangni-tactics.fly.dev"
s = httpx.get(B + "/api/wave/snapshot", params={"sym": "TX", "force": 1}, timeout=300).json()
t = (((s.get("nest") or {}).get("60m") or {}).get("tiers") or {})
card = t.get("card") or {}
v = card.get("views") or {}
on = (((t.get("bb") or {}).get("sub") or {}).get("five") or {}).get("bend") or {}
out = [f"generated {s.get('generated')} price {s.get('price')}", f"status {t.get('status')}",
       f"bend.on {json.dumps(on.get('on'), ensure_ascii=False)}", f"L {on.get('L')} below {on.get('below')}",
       f"card plays {json.dumps(card.get('plays'), ensure_ascii=False)}", f"card flip {card.get('flip')}"]
for tf in ("15m", "30m", "60m", "1d", "1wk"):
    x = v.get(tf) or {}
    out.append(f"{tf}: {(x.get('plays') or [{}])[0].get('t')}")
b = s.get("brief") or {}
out.append(f"brief her {json.dumps(b.get('her'), ensure_ascii=False)[:600]}")
open("scratch_probe/b194c_out.txt", "w").write("\n".join(out))
