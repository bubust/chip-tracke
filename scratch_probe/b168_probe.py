"""暫時檢查（用戶 12/9 問天品 6199 盤中掛單跟元大不一樣）：正式站盤中掛單狀態＋6199 今天的 1 分 K"""
import json
import httpx
B = "https://qiangni-tactics.fly.dev"
out = {}
st = httpx.get(B + "/api/tape/status", timeout=120).json()
out["status_meta"] = {k: v for k, v in st.items() if k not in ("rows", "sigs")}
out["row"] = [r for r in st.get("rows") or [] if str(r.get("sid")) == "6199"]
bars = httpx.get(B + "/api/tape/bars", timeout=300).json()
out["bars_keys"] = list(bars.keys()) if isinstance(bars, dict) else str(type(bars))
b = bars.get("bars") if isinstance(bars, dict) else None
if isinstance(b, dict):
    out["bars"] = b.get("6199")
elif isinstance(b, list):
    out["bars"] = [x for x in b if str(x.get("sid")) == "6199"]
json.dump(out, open("scratch_probe/tape_6199.json", "w"), ensure_ascii=False, indent=1)
print(len(out.get("bars") or []), out["row"])
