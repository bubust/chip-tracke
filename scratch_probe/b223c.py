"""暫時（B223 部署後）：網站反應時間＋進場單；用完刪掉"""
import time
import httpx
U = "https://qiangni-tactics.fly.dev"
out = []


def get(p, t=100, **kw):
    a = time.time()
    try:
        r = httpx.get(U + p, timeout=t, params=kw or None)
        out.append(f"{p} {kw} {r.status_code} {time.time() - a:.1f}s")
        return r
    except Exception as e:
        out.append(f"{p} {kw} {type(e).__name__} {time.time() - a:.1f}s")


r = get("/regime/static/index.html", 60)
out.append(f"v223={bool(r) and '20261223b223' in r.text}")
for p in ("/api/s5-live/status", "/api/sj/status"):
    r = get(p, 60)
    out.append(r.text[:900] if r else "-")
r = get("/api/tape/status", 60)
if r:
    d = r.json()
    out.append(str({k: v for k, v in d.items() if k not in ("rows", "sigs", "hist", "wide")})[:900])
for sym in ("TX", "TWII"):
    r = get("/api/wave/snapshot", 150, sym=sym)
    if not r:
        continue
    s = r.json()
    b = s.get("brief") or {}
    out += [f"== {sym} {s.get('generated')} {s.get('price')}", str(b.get("sys", {}).get("label"))] + [str(t) for t in b.get("plan", {}).get("tickets", [])]
    if sym == "TX":
        for tf, v in (((s["nest"]["60m"]["tiers"].get("card") or {}).get("views")) or {}).items():
            out.append(f"{tf} {(v.get('plays') or [{}])[0].get('t')}")
open("scratch_probe/b223c.txt", "w").write("\n".join(out))
