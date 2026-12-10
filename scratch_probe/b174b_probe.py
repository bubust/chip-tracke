"""暫時檢查（B174）：期交所 MIS 各商品回什麼合約（台指近月是哪個月、金融期的代號）"""
import httpx
U = "https://mis.taifex.com.tw/futures/api/getQuoteList"
H = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json;charset=UTF-8", "Origin": "https://mis.taifex.com.tw",
     "Referer": "https://mis.taifex.com.tw/futures/RegularSession/EquityIndices/FuturesDomestic/"}
out = []
for cid in ("TXF", "TFF", "TEF", "FTF", "TF"):
    try:
        j = httpx.post(U, json={"MarketType": "0", "SymbolType": "F", "KindID": "1", "CID": cid, "ExpireMonth": "", "RowSize": "全部",
                                "PageNo": "", "SortColumn": "", "AscDesc": "A"}, headers=H, timeout=20).json()
        rows = (j.get("RtData") or {}).get("QuoteList") or []
        out.append(f"{cid}: {len(rows)} 筆")
        for x in rows[:6]:
            out.append(f"   {x.get('SymbolID')} {x.get('DispCName')} 價 {x.get('CLastPrice')} 參考 {x.get('CRefPrice')} 量 {x.get('CTotalVolume')} {x.get('CTime')}")
    except Exception as e:  # noqa: BLE001
        out.append(f"{cid}: 失敗 {e}")
open("scratch_probe/b174b_out.txt", "w").write("\n".join(out))
print("\n".join(out))
