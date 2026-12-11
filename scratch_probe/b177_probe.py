"""暫時檢查（用戶 12/11：她說「36,600～36,500 是破千口結算的地板」→ 是不是台指選擇權未平倉 ≥1,000 口的履約價）"""
import csv
import io
import httpx
out = []
UA = {"User-Agent": "Mozilla/5.0"}
# 1. 期交所選擇權每日行情下載（含每個履約價的未沖銷契約數）
for d in ("2026/12/10", "2026/12/11"):
    try:
        r = httpx.post("https://www.taifex.com.tw/cht/3/optDataDown", data={"down_type": "1", "commodity_id": "TXO", "commodity_id2": "",
                       "queryStartDate": d, "queryEndDate": d}, headers=UA, timeout=60)
        txt = r.content.decode("big5", "ignore")
        rows = list(csv.reader(io.StringIO(txt)))
        out.append(f"== {d} optDataDown：{len(rows)} 列；表頭 {rows[0] if rows else None}")
        body = [x for x in rows[1:] if len(x) > 12]
        months = sorted({x[2].strip() for x in body})
        out.append(f"   到期別：{months}")
        for m in months[:4]:
            sub = [x for x in body if x[2].strip() == m and x[17].strip() in ("一般", "") ]
            puts = sorted([(int(float(x[3])), int(x[11] or 0)) for x in sub if "賣" in x[4] and x[11].strip().isdigit()], key=lambda z: z[0])
            calls = sorted([(int(float(x[3])), int(x[11] or 0)) for x in sub if "買" in x[4] and x[11].strip().isdigit()], key=lambda z: z[0])
            out.append(f"   [{m}] Put ≥1000 口：{[p for p in puts if p[1] >= 1000][:40]}")
            out.append(f"   [{m}] Call ≥1000 口：{[c for c in calls if c[1] >= 1000][:40]}")
            out.append(f"   [{m}] 36,000～37,000 的 Put：{[p for p in puts if 36000 <= p[0] <= 37000]}")
    except Exception as e:  # noqa: BLE001
        out.append(f"{d} 失敗：{e}")
# 2. 期交所 MIS 選擇權盤中報價有沒有未平倉
try:
    H = {**UA, "Content-Type": "application/json;charset=UTF-8", "Origin": "https://mis.taifex.com.tw",
         "Referer": "https://mis.taifex.com.tw/futures/RegularSession/EquityIndices/Options/"}
    j = httpx.post("https://mis.taifex.com.tw/futures/api/getQuoteList", json={"MarketType": "0", "SymbolType": "O", "KindID": "1", "CID": "TXO",
                   "ExpireMonth": "", "RowSize": "全部", "PageNo": "", "SortColumn": "", "AscDesc": "A"}, headers=H, timeout=30).json()
    ql = (j.get("RtData") or {}).get("QuoteList") or []
    out.append(f"== MIS 選擇權：{len(ql)} 筆；欄位 {sorted(ql[0].keys()) if ql else None}")
    out.append(f"   前 3 筆：{ql[:3]}")
except Exception as e:  # noqa: BLE001
    out.append(f"MIS 選擇權失敗：{e}")
open("scratch_probe/b177_out.txt", "w").write("\n".join(out))
print("\n".join(out))
