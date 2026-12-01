"""暫時檢查：過熱／恐慌歷史、11/30 原始資料（用完刪）"""
import json, time, httpx
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Referer": "https://www.twse.com.tw/"}
B = "https://qiangni-tactics.fly.dev/regime"
out = {}
for s in ("OVERHEATING_INDEX", "PANIC_INDEX"):
    out[s] = httpx.get(f"{B}/api/regime/series/{s}", params={"days": 40}, timeout=60).json()
out["today_api"] = httpx.get(f"{B}/api/regime/overheating", timeout=60).json()
for d in ("20261130", "20261126", "20261125"):
    j = httpx.get("https://www.twse.com.tw/exchangeReport/MI_5MINS", params={"response": "json", "date": d}, headers=UA, timeout=30).json()
    rows = j.get("data") or []
    if rows:
        L = [int(str(x).replace(",", "")) for x in rows[-1][1:]]
        out[d] = {"oh": round(L[5] / L[1], 4), "pa": round(L[5] / L[3], 4)}
    else:
        out[d] = j.get("stat")
    time.sleep(3)
json.dump(out, open("scratch_probe/b140oh.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
