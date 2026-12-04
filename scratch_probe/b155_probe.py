"""暫時檢查 2：鉅亨快取、K 線、期交所 MIS、證交所 MIS 指數（B155）"""
import json
import time
import httpx
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
CQ = "https://ws.api.cnyes.com/ws/api/v1/quote/quotes/TWF:TXF:FUTURES"
CH = "https://ws.api.cnyes.com/ws/api/v1/charting/history"
out = {}
def g(k, f):
    try:
        out[k] = f()
    except Exception as e:
        out[k] = {"err": f"{type(e).__name__}: {str(e)[:200]}"}
pick = lambda d: {k: d.get(k) for k in ("6", "200007")}
for i in range(3):
    g(f"cq_plain_{i}", lambda: pick(httpx.get(CQ, params={"column": "G"}, headers=UA, timeout=15).json()["data"][0]))
    g(f"cq_bust_{i}", lambda: pick(httpx.get(CQ, params={"column": "G", "_": str(int(time.time() * 1000))}, headers={**UA, "Cache-Control": "no-cache", "Pragma": "no-cache"}, timeout=15).json()["data"][0]))
    time.sleep(5)
now = int(time.time())
def hist():
    j = httpx.get(CH, params={"symbol": "TWF:TXF:FUTURES", "resolution": "5", "quote": 1, "from": now, "to": now - 3 * 3600}, headers=UA, timeout=15).json()
    d = j.get("data") or {}
    t = d.get("t") or []
    return {"n": len(t), "first": t[:2], "last": t[-3:] if t else None, "c": (d.get("c") or [])[:3], "keys": list(d)[:10]}
g("hist", hist)
def tfx(method, body):
    h = {**UA, "Referer": "https://mis.taifex.com.tw/futures/", "Content-Type": "application/json"}
    if method == "GET":
        r = httpx.get("https://mis.taifex.com.tw/futures/api/getQuoteList", params=body, headers=h, timeout=15)
    else:
        r = httpx.post("https://mis.taifex.com.tw/futures/api/getQuoteList", json=body, headers=h, timeout=15)
    j = r.json()
    ql = (j.get("RtData") or {}).get("QuoteList") or []
    tx = [q for q in ql if str(q.get("CID", "")).startswith("TX")][:4]
    return {"status": r.status_code, "n": len(ql), "tx": tx, "keys": list(j)[:6]}
g("tfx_get", lambda: tfx("GET", {"MarketType": "0"}))
g("tfx_post", lambda: tfx("POST", {"MarketType": "0", "SymbolType": "F", "KindID": "1", "CID": "TXF", "ExpireMonth": "", "RowSize": "全部", "PageNo": "", "SortColumn": "", "AscDesc": "A"}))
def twse():
    c = httpx.Client(headers=UA, timeout=15, follow_redirects=True)
    try:
        c.get("https://mis.twse.com.tw/stock/index.jsp")
    except Exception:
        pass
    r = c.get("https://mis.twse.com.tw/stock/api/getStockInfo.jsp", params={"ex_ch": "tse_t00.tw", "json": "1", "delay": "0", "_": str(int(time.time() * 1000))})
    return [{k: m.get(k) for k in ("c", "n", "z", "y", "t", "tlong")} for m in r.json().get("msgArray", [])]
g("twse_t00", twse)
json.dump(out, open("scratch_probe/b155.json", "w"), ensure_ascii=False, default=str)
print(json.dumps(out, ensure_ascii=False, default=str)[:3000])
