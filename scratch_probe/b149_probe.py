"""暫時檢查：盤中掛單第一天有沒有在錄"""
import json
import httpx
B = "https://qiangni-tactics.fly.dev"
out = {}
try:
    out["status"] = httpx.get(B + "/api/tape/status", timeout=60).json()
except Exception as e:  # noqa: BLE001
    out["status"] = {"err": str(e)}
try:
    b = httpx.get(B + "/api/tape/bars", timeout=120).json()
    bars = b.get("bars") or []
    out["bars"] = {"days": b.get("days"), "n": len(bars), "n_sid": len({x["sid"] for x in bars}), "sample": bars[:3],
                   "buy": sum(x["buy"] for x in bars), "sell": sum(x["sell"] for x in bars), "unk": sum(x["unk"] for x in bars),
                   "bbuy": sum(x["bbuy"] for x in bars), "bsell": sum(x["bsell"] for x in bars)}
except Exception as e:  # noqa: BLE001
    out["bars"] = {"err": str(e)}
json.dump(out, open("scratch_probe/tape.json", "w"), ensure_ascii=False)
