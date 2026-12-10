"""B174 主網站指數列：金融近、電子近用期交所 MIS 的 FXF／EXF（跟台指 TXF 同一個解析）"""
from wave import futdata as FD


def _row(sym, p, ref, vol):
    return {"SymbolID": sym, "CLastPrice": str(p), "CRefPrice": str(ref), "CTotalVolume": str(vol), "CDate": "20261210", "CTime": "133000",
            "CDiff": str(p - ref), "CHighPrice": str(p), "CLowPrice": str(p), "COpenPrice": str(p), "DispCName": "近月"}


def test_parse_taifex_quote_other_products():
    j = {"RtData": {"QuoteList": [_row("TXFL6-F", 38983, 38624, 90000), _row("FXFL6-F", 2150.4, 2140, 3000), _row("EXFL6-F", 2550, 2520, 2000),
                                  _row("EXFA7-F", 2551, 2520, 10)]}}
    assert FD.parse_taifex_quote(j)["price"] == 38983
    assert FD.parse_taifex_quote(j, "FXF")["price"] == 2150.4
    te = FD.parse_taifex_quote(j, "EXF")
    assert te["price"] == 2550 and te["ref"] == 2520                            # 近月＝成交量最大那個


def test_b175_official_day_close():
    """收盤後到 16:30 以前：日盤收盤用期交所官方最後成交（12/10：38,930；鉅亨拼出來 38,983）"""
    FD._DAY_CLOSE.clear()
    j = {"RtData": {"QuoteList": [{**_row("TXFL6-F", 38930, 38624, 108259), "CTime": "134459"}]}}
    seen = {}

    def post(u, b):
        seen.update(b)
        return j
    assert FD.official_day_close("2026-12-10", post=post) == 38930
    assert seen["MarketType"] == "0"                                             # 晚上也要問日盤
    assert FD.official_day_close("2026-12-10", post=lambda u, b: 1 / 0) == 38930  # 抓到就記住
    FD._DAY_CLOSE.clear()
    early = {"RtData": {"QuoteList": [{**_row("TXFL6-F", 38800, 38624, 5000), "CTime": "110000"}]}}
    assert FD.official_day_close("2026-12-10", post=lambda u, b: early) is None   # 還沒收盤不算
    assert FD.official_day_close("2026-12-09", post=lambda u, b: j) is None        # 不是同一天不算


def test_b175_night_rows_are_dash_m():
    """夜盤期交所 MIS 的合約代號結尾是 -M（TXFL6-M），以前只認 -F → 夜盤官方報價從來沒用到"""
    j = {"RtData": {"QuoteList": [{"SymbolID": "TXF-P", "CLastPrice": "", "CRefPrice": "38880.12"},
                                  {**_row("TXFL6-M", 38188, 38968, 44880), "CDate": "20261210", "CTime": "002857"},
                                  {**_row("EXFL6-M", 2390, 2410, 800), "CDate": "20261211", "CTime": "002800"}]}}
    q = FD.parse_taifex_quote(j)
    assert q["price"] == 38188 and q["ref"] == 38968
    assert FD.tw_dt(q["ts"]).strftime("%m/%d %H:%M") == "12/11 00:28"            # 過午夜：期交所日期是 12/10，實際是 12/11
    assert FD.parse_taifex_quote(j, "EXF")["price"] == 2390
