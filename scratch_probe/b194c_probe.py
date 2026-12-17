"""B194 上線後確認（第二次）：抓 60／30／15 分轉折＋舊版狀態"""
import json
import httpx
B = "https://qiangni-tactics.fly.dev"
s = httpx.get(B + "/api/wave/snapshot", params={"sym": "TX"}, timeout=300).json()
w = s.get("waves") or {}
out = {"generated": s.get("generated"), "price": s.get("price")}
for k in ("intra", "intra30", "intra15", "mid"):
    x = w.get(k) or {}
    out[k] = {"pivots": [(q.get("p"), q.get("t"), q.get("time")) for q in (x.get("pivots") or [])][-25:], "tentative": x.get("tentative")}
t = ((s.get("nest") or {}).get("60m") or {}).get("tiers") or s.get("tiers") or {}
out["tiers_keys"] = list(t.keys())
out["bb"] = t.get("bb")
out["status"] = t.get("status")
out["top_keys"] = list(s.keys())
bars = (s.get("chart") or {}).get("bars") or []
out["bars_tail"] = bars[-3:]
open("scratch_probe/b194c_out.txt", "w").write(json.dumps(out, ensure_ascii=False, default=str, indent=0))
