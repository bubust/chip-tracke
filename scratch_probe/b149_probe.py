"""暫時檢查：MIS 原始欄位（成交價回「-」時還有什麼）"""
import json
import time
import httpx
M = "https://mis.twse.com.tw"
c = httpx.Client(timeout=10, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"})
out = {"idx": None, "snaps": []}
try:
    out["idx"] = c.get(f"{M}/stock/index.jsp").status_code
except Exception as e:  # noqa: BLE001
    out["idx"] = str(e)
for k in range(8):
    try:
        r = c.get(f"{M}/stock/api/getStockInfo.jsp", params={"ex_ch": "tse_2330.tw|tse_1303.tw|otc_6147.tw|tse_2449.tw", "json": "1", "delay": "0",
                                                              "_": str(int(time.time() * 1000))},
                  headers={"Referer": f"{M}/stock/index.jsp", "X-Requested-With": "XMLHttpRequest"})
        out["snaps"].append(r.json().get("msgArray"))
    except Exception as e:  # noqa: BLE001
        out["snaps"].append(str(e))
    time.sleep(5)
json.dump(out, open("scratch_probe/mis.json", "w"), ensure_ascii=False)
