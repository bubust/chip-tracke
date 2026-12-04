"""暫時檢查：B149 上線後外盤／內盤判得出來的比例"""
import json
import time
import httpx
B = "https://qiangni-tactics.fly.dev"
time.sleep(300)
s = httpx.get(B + "/api/tape/status", timeout=60).json()
b = httpx.get(B + "/api/tape/bars", timeout=120).json().get("bars") or []
mins = sorted({x["m"] for x in b})
late = [x for x in b if x["m"] >= 616] if mins else []
out = {"status": {k: s.get(k) for k in ("checked", "sec", "n_watch", "cov", "error")},
       "near": [(r["sid"], r["name"], r.get("price"), r.get("ratio"), r.get("n_long"), r.get("n_short")) for r in (s.get("rows") or [])[:12]],
       "late": {"mins": [m for m in mins if m >= 616], "buy": sum(x["buy"] for x in late), "sell": sum(x["sell"] for x in late), "unk": sum(x["unk"] for x in late),
                "with_price": sum(1 for x in late if x["c"] is not None), "n": len(late)}}
json.dump(out, open("scratch_probe/tape.json", "w"), ensure_ascii=False)
