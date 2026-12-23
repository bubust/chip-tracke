"""暫時（B222 部署後）：舊版、各週期、她怎麼看；用完刪掉"""
import httpx
s = httpx.get("https://qiangni-tactics.fly.dev/api/wave/snapshot", params={"sym": "TX", "force": 1}, timeout=300).json()
t = s["nest"]["60m"]["tiers"]
out = [f"{s['generated']} {s['price']}", "STATUS " + str(t.get("status"))[:420], "做法 " + str((t.get("lines") or [""])[-1])]
for tf, v in ((t.get("card") or {}).get("views") or {}).items():
    p = (v.get("plays") or [{}])[0]
    out.append(f"{tf} [{p.get('tag')}] {p.get('t')}")
b = s.get("brief") or {}
out += ["HER " + str(b.get("her")), "BADGE " + str(b.get("badge"))]
open("scratch_probe/b222c.txt", "w").write("\n".join(out))
