"""暫時檢查（B177 部署後）：正式站大盤解析有沒有選擇權未平倉"""
import json
import time
import httpx
B = "https://qiangni-tactics.fly.dev"
out = []
time.sleep(30)                         # 開機背景抓期交所
for sym in ("TX", ""):
    s = None
    for force in (1, 0):
        try:
            s = httpx.get(B + "/api/wave/snapshot", params={"sym": sym, "force": force} if sym else {"force": force}, timeout=300).json()
            break
        except Exception as e:  # noqa: BLE001
            out.append(f"err {e}")
    s = s or {}
    json.dump(s, open(f"scratch_probe/snap_{sym or 'TWII'}.json", "w"), ensure_ascii=False)
    ow = s.get("optoi")
    out.append(f"[{sym or '加權'}] generated {s.get('generated')} price {s.get('price')} optoi日期 {(ow or {}).get('date')}")
    for c in (ow or {}).get("contracts", []):
        out.append(f"   {c['label']} 地板 {c['floor']} 天花板 {c['ceiling']}")
open("scratch_probe/b177v_out.txt", "w").write("\n".join(out))
print("\n".join(out))
