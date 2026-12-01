"""暫時檢查：過熱／恐慌（MI_5MINS）欄位、日期對不對（用完刪）"""
import json, time, httpx
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Referer": "https://www.twse.com.tw/"}
out = {}
B = "https://qiangni-tactics.fly.dev"
for s in ("OVERHEATING_INDEX", "PANIC_INDEX"):
    out[s] = httpx.get(f"{B}/api/regime/series/{s}", params={"days": 40}, timeout=60).json()
out["today_api"] = httpx.get(f"{B}/api/regime/overheating", timeout=60).json()
for name, p in (("nodate", {"response": "json"}), ("d1201", {"response": "json", "date": "20261201"}),
                ("d1128", {"response": "json", "date": "20261128"}), ("d1127", {"response": "json", "date": "20261127"})):
    for u in ("https://www.twse.com.tw/exchangeReport/MI_5MINS", "https://www.twse.com.tw/rwd/zh/afterTrading/MI_5MINS"):
        try:
            j = httpx.get(u, params=p, headers=UA, timeout=30, follow_redirects=True).json()
            rows = j.get("data") or []
            out[f"{name}|{u.split('.tw')[1]}"] = {k: j.get(k) for k in ("stat", "date", "title", "fields", "notes")} | {"n": len(rows), "first": rows[:1], "last": rows[-2:]}
        except Exception as e:
            out[f"{name}|{u.split('.tw')[1]}"] = {"err": repr(e)[:200]}
        time.sleep(3)
json.dump(out, open("scratch_probe/b140oh.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
