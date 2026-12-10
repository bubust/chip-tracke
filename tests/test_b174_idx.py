"""B174 主網站指數列：金融近、電子近用期交所 MIS 的 TFF／TEF（跟台指 TXF 同一個解析）"""
from wave import futdata as FD


def _row(sym, p, ref, vol):
    return {"SymbolID": sym, "CLastPrice": str(p), "CRefPrice": str(ref), "CTotalVolume": str(vol), "CDate": "20261210", "CTime": "133000",
            "CDiff": str(p - ref), "CHighPrice": str(p), "CLowPrice": str(p), "COpenPrice": str(p), "DispCName": "近月"}


def test_parse_taifex_quote_other_products():
    j = {"RtData": {"QuoteList": [_row("TXFL6-F", 38983, 38624, 90000), _row("TFFL6-F", 2150.4, 2140, 3000), _row("TEFL6-F", 2550, 2520, 2000),
                                  _row("TEFA7-F", 2551, 2520, 10)]}}
    assert FD.parse_taifex_quote(j)["price"] == 38983
    assert FD.parse_taifex_quote(j, "TFF")["price"] == 2150.4
    te = FD.parse_taifex_quote(j, "TEF")
    assert te["price"] == 2550 and te["ref"] == 2520                            # 近月＝成交量最大那個
