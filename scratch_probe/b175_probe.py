"""暫時檢查（B175）：12/10 台指期日盤收盤到底是多少——正式站大盤解析、期交所 MIS 日盤、鉅亨日 K／5 分 K、期交所日行情"""
import time
from datetime import datetime, timezone, timedelta
import httpx
TW = timezone(timedelta(hours=8))
out = []
s = httpx.get("https://qiangni-tactics.fly.dev/api/wave/snapshot", params={"sym": "TX"}, timeout=180).json()
out.append(f"正式站大盤解析：price {s.get('price')}｜sess {s.get('sess')}")
bars = (s.get("chart") or {}).get("bars") or []
out.append(f"正式站日 K 最後 3 根：{bars[-3:]}")
H = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json;charset=UTF-8", "Origin": "https://mis.taifex.com.tw",
     "Referer": "https://mis.taifex.com.tw/futures/RegularSession/EquityIndices/FuturesDomestic/"}
for mt in ("0", "1"):
    j = httpx.post("https://mis.taifex.com.tw/futures/api/getQuoteList", json={"MarketType": mt, "SymbolType": "F", "KindID": "1", "CID": "TXF",
                   "ExpireMonth": "", "RowSize": "全部", "PageNo": "", "SortColumn": "", "AscDesc": "A"}, headers=H, timeout=20).json()
    for x in ((j.get("RtData") or {}).get("QuoteList") or [])[:3]:
        out.append(f"期交所 MIS MarketType {mt}：{x.get('SymbolID')} 價 {x.get('CLastPrice')} 參考 {x.get('CRefPrice')} 時間 {x.get('CDate')} {x.get('CTime')} 量 {x.get('CTotalVolume')}")
U = "https://ws.api.cnyes.com/ws/api/v1/charting/history"
now = int(time.time())
for res, days in (("D", 5), ("5", 2)):
    j = httpx.get(U, params={"resolution": res, "symbol": "TWF:TXF:FUTURES", "from": now, "to": now - days * 86400}, headers={"User-Agent": "Mozilla/5.0"}, timeout=20).json()
    d = j.get("data") or {}
    t, c = d.get("t") or [], d.get("c") or []
    rows = [(datetime.fromtimestamp(a, TW).strftime("%m/%d %H:%M"), b) for a, b in zip(t, c)]
    rows.sort()
    if res == "D":
        out.append(f"鉅亨日 K：{rows[-4:]}")
    else:
        day = [r for r in rows if r[0].startswith("12/10") and "13:" in r[0]]
        out.append(f"鉅亨 5 分 K 12/10 13 點以後：{day}")
try:
    r = httpx.post("https://www.taifex.com.tw/cht/3/futDailyMarketReport", data={"queryType": "2", "marketCode": "0", "commodity_id": "TX",
                   "queryDate": "2026/12/10", "MarketCode": "0", "commodity_idt": "TX"}, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    txt = r.text
    i = txt.find("TX")
    import re
    cells = re.findall(r"<td[^>]*>\s*([^<]*?)\s*</td>", txt)
    out.append(f"期交所日行情（前 60 格）：{[x for x in cells if x][:60]}")
except Exception as e:  # noqa: BLE001
    out.append(f"期交所日行情失敗：{e}")
open("scratch_probe/b175_out.txt", "w").write("\n".join(out))
print("\n".join(out))
