"""暫時（B192 部署後）：正式站快照有沒有最上面五塊的資料；用完刪掉"""
import httpx
B = "https://qiangni-tactics.fly.dev"
out = []
for sym in ("TX", "TWII"):
    s = httpx.get(B + "/api/wave/snapshot", params={"sym": sym, "force": 1}, timeout=300).json()
    b = s.get("brief") or {}
    out.append(f"{sym} generated {s.get('generated')} price {s.get('price')} brief_ok {b.get('ok')}")
    if not b.get("ok"):
        continue
    st, es = b["st"], (s.get("engine") or {}).get("st") or {}
    if es:
        out.append("  same_as_engine " + str(all(abs(st[k] - es[k]) < 0.01 for k in ("T", "X", "rb"))))
    out.append("  pos " + b["pos"]["title"] + "｜" + "；".join(b["pos"]["lines"]))
    h = b.get("her") or {}
    out.append(f"  her {h.get('date')} dir {h.get('dir')} {h.get('t')}｜warn {h.get('warn')}")
    out.append(f"  sys {b['sys']['label']} dir {b['sys']['dir']} checks " + " ".join("✓" if c["ok"] else "✗" for c in b["sys"]["checks"]))
    out.append(f"  badge {(b.get('badge') or {}).get('t')}")
    for r in b["plan"]["rows"]:
        out.append(f"  {r['k']} {r.get('p')} {r['t']}")
    out.append(f"  risk {b['plan'].get('risk')}")
open("scratch_probe/b192_check.txt", "w").write("\n".join(out))
print("\n".join(out))
