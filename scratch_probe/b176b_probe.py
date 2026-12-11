"""暫時檢查（B176 部署後）：正式站大盤解析舊版／引擎"""
import httpx
s = httpx.get("https://qiangni-tactics.fly.dev/api/wave/snapshot", params={"sym": "TX", "force": 1}, timeout=300).json()
t = (((s.get("nest") or {}).get("60m") or {}).get("tiers") or {})
v = (t.get("card") or {}).get("views") or {}
out = [f"generated {s.get('generated')} price {s.get('price')}", f"舊版狀態：{t.get('status')}"]
for tf in ("15m", "60m", "1d", "1wk"):
    x = v.get(tf) or {}
    tl = x.get("tiles") or {}
    out.append(f"舊版 {tf}：{str(x.get('where'))[:170]} ｜上 {(tl.get('up') or {}).get('price')} 下 {(tl.get('down') or {}).get('price')} 改判 {(tl.get('stop') or {}).get('price')}")
pl = (((s.get("engine") or {}).get("plans") or {}).get("1d") or {})
out.append(f"引擎 1d：{str(((s.get('engine') or {}).get('texts') or {}).get('1d'))[-260:]}")
out.append(f"引擎 1d 劇本：{[x.get('title') for x in pl.get('scen') or []]}")
open("scratch_probe/b176b_out.txt", "w").write("\n".join(out))
print("\n".join(out))
