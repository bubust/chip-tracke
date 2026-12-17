"""暫時（B201 部署後）：舊版現在那句、她怎麼看；用完刪掉"""
import httpx
s = httpx.get("https://qiangni-tactics.fly.dev/api/wave/snapshot", params={"sym": "TX", "force": 1}, timeout=300).json()
t = (((s.get("nest") or {}).get("60m") or {}).get("tiers") or {})
out = [f"{s.get('generated')} {s.get('price')}", "STATUS " + str(t.get("status"))[:400]] + [x[:300] for x in (t.get("lines") or [])[2:3]]
out.append("HER " + str(((s.get("brief") or {}).get("her") or {}).get("date")))
open("scratch_probe/b201c.txt", "w").write("\n".join(out))
print("\n".join(out))
