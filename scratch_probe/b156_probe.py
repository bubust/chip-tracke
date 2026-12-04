"""B156 暫時檢查：期交所 MIS 台指期即時價抓不抓得到、跟鉅亨對不對得上"""
import json, time, httpx
UA = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json;charset=UTF-8",
      "Origin": "https://mis.taifex.com.tw", "Referer": "https://mis.taifex.com.tw/futures/RegularSession/EquityIndices/FuturesDomestic/"}
out = {"samples": []}
def taifex(mt):
    body = {"MarketType": mt, "SymbolType": "F", "KindID": "1", "CID": "TXF", "ExpireMonth": "", "RowSize": "全部",
            "PageNo": "", "SortColumn": "", "AscDesc": "A"}
    r = httpx.post("https://mis.taifex.com.tw/futures/api/getQuoteList", json=body, headers=UA, timeout=15)
    return r.status_code, r.text[:6000]
def cnyes():
    try:
        r = httpx.get("https://ws.api.cnyes.com/ws/api/v1/quote/quotes/TWF:TXF:FUTURES", headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        return r.text[:1500]
    except Exception as e:
        return str(e)
for i in range(6):
    s = {"t": time.strftime("%H:%M:%S", time.gmtime(time.time() + 8 * 3600))}
    for mt in ("0", "1"):
        try:
            s["taifex_" + mt] = taifex(mt)
        except Exception as e:
            s["taifex_" + mt] = str(e)
    s["cnyes"] = cnyes()
    out["samples"].append(s)
    if i < 5:
        time.sleep(20)
json.dump(out, open("scratch_probe/b156.json", "w"), ensure_ascii=False, indent=1)
