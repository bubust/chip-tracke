"""暫時（B223 部署後）：進場單；用完刪掉"""
import httpx
out = []
for sym in ("TX", "TWII"):
    s = httpx.get("https://qiangni-tactics.fly.dev/api/wave/snapshot", params={"sym": sym, "force": 1}, timeout=300).json()
    b = s.get("brief") or {}
    out += [f"== {sym} {s['generated']} {s['price']}", str(b.get("sys", {}).get("label"))] + [str(t) for t in b.get("plan", {}).get("tickets", [])]
    if sym == "TX":
        for tf, v in (((s["nest"]["60m"]["tiers"].get("card") or {}).get("views")) or {}).items():
            out.append(f"{tf} {(v.get('plays') or [{}])[0].get('t')}")
h = httpx.get("https://qiangni-tactics.fly.dev/regime/static/index.html", timeout=60)
out.append(f"html {h.status_code} v223={'20261223b223' in h.text}")
open("scratch_probe/b223c.txt", "w").write("\n".join(out))
