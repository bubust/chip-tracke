"""暫時檢查（B174）：金融期／電子期在期交所 MIS 的分類；大盤解析的台指期價格從哪來"""
import httpx
U = "https://mis.taifex.com.tw/futures/api/getQuoteList"
H = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json;charset=UTF-8", "Origin": "https://mis.taifex.com.tw",
     "Referer": "https://mis.taifex.com.tw/futures/RegularSession/EquityIndices/FuturesDomestic/"}
out = []
for kind in ("1", "2", "4", "8"):
    try:
        j = httpx.post(U, json={"MarketType": "0", "SymbolType": "F", "KindID": kind, "CID": "", "ExpireMonth": "", "RowSize": "全部",
                                "PageNo": "", "SortColumn": "", "AscDesc": "A"}, headers=H, timeout=20).json()
        rows = (j.get("RtData") or {}).get("QuoteList") or []
        ids = sorted({str(x.get("SymbolID", ""))[:3] for x in rows})
        out.append(f"KindID {kind}: {len(rows)} 筆，商品 {ids[:40]}")
        for x in rows:
            sid = str(x.get("SymbolID", ""))
            if sid[:3] in ("TEF", "TFF", "TXF") and sid.endswith("-F"):
                out.append(f"   {sid} {x.get('DispCName')} 價 {x.get('CLastPrice')} 參考 {x.get('CRefPrice')} 量 {x.get('CTotalVolume')}")
    except Exception as e:  # noqa: BLE001
        out.append(f"KindID {kind}: 失敗 {e}")
s = httpx.get("https://qiangni-tactics.fly.dev/api/wave/snapshot", params={"sym": "TX"}, timeout=120).json()
out.append(f"大盤解析 TX：price {s.get('price')} prev_close {s.get('prev_close')} sess {s.get('sess')} asof {s.get('asof')}")
open("scratch_probe/b174b_out.txt", "w").write("\n".join(out))
print("\n".join(out))
