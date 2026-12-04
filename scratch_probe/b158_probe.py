"""暫時檢查：正式站「問問題」"""
import json
import httpx
r = httpx.post("https://qiangni-tactics.fly.dev/api/wave/ask", json={"sym": "TX", "tf": "30m", "q": "現在這個週期，可以做多還是做空？進場、停損放哪？"}, timeout=200)
json.dump({"code": r.status_code, "body": r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text[:500]},
          open("scratch_probe/ask.json", "w"), ensure_ascii=False)
