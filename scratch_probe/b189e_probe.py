"""B189 收盤後追蹤：永豐流量、記憶體、盤中掛單、台指期換月"""
import json, time, httpx
B = "https://qiangni-tactics.fly.dev"
row = {"t": time.strftime("%H:%M:%S", time.gmtime(time.time() + 28800))}
for k, u in (("sj", "/api/sj/status"), ("tape", "/api/tape/status"), ("TX", "/api/wave/quote?sym=TX")):
    try:
        row[k] = httpx.get(B + u, timeout=60).json()
    except Exception as e:
        row[k] = {"err": str(e)}
t = row.get("tape") or {}
row["tape"] = {k: v for k, v in t.items() if k != "rows"}
row["tape"]["n_rows"] = len(t.get("rows") or [])
json.dump(row, open("scratch_probe/b189e.json", "w"), ensure_ascii=False, indent=1)
