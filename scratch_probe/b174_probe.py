"""暫時檢查（B174 部署後）：正式站指數列、大盤解析每個週期的結論卡"""
import httpx
B = "https://qiangni-tactics.fly.dev"
out = []
i = httpx.get(B + "/api/indices", timeout=60).json()
for k in ("taiex", "otc", "tx", "tf", "te"):
    out.append(f"{k}: {i.get(k)}")
s = httpx.get(B + "/api/wave/snapshot", params={"sym": "TX", "force": 1}, timeout=300).json()
v = (((s.get("nest") or {}).get("60m") or {}).get("tiers") or {}).get("card", {}).get("views") or {}
for tf in ("15m", "30m", "60m", "1d", "1wk"):
    x = v.get(tf) or {}
    t = x.get("tiles") or {}
    out.append(f"{tf}: {str(x.get('where'))[:150]} ｜上 {(t.get('up') or {}).get('price')} 下 {(t.get('down') or {}).get('price')} 改判 {(t.get('stop') or {}).get('price')}")
open("scratch_probe/b174_out.txt", "w").write("\n".join(out))
print("\n".join(out))
