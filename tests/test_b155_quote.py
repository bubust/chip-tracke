"""B155：鉅亨即時報價卡住（12/4 09:45 起一直回同一個價）→ 改用 5 分 K；不再把舊時間換成伺服器時間"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from wave import futdata as FD  # noqa: E402

NOW = 1796352960          # 2026-12-04 10:56:00 台灣時間


def _get(quote_ts, quote_px=42201.0, bar_close=41570.0):
    def get(url, params):
        if "quote" in url:
            return {"data": [{"6": quote_px, "11": 179.0, "200007": quote_ts}]}
        return {"statusCode": 200, "data": {"t": [NOW - 60, NOW - 360], "o": [41600, 41650], "h": [41610, 41660],
                                             "l": [41560, 41590], "c": [bar_close, 41600], "v": [100, 120]}}
    return get


def test_fresh_quote_used_when_recent():
    q = FD.fresh_quote("TX", get=_get(NOW - 20), now=NOW)
    assert q["price"] == 42201.0 and q["src"] == "鉅亨報價" and not q["stale_quote"]


def test_stale_quote_falls_back_to_5min_bar():
    q = FD.fresh_quote("TX", get=_get(NOW - 4236), now=NOW)                    # 卡在 09:45:24
    assert q["price"] == 41570.0 and q["src"] == "鉅亨 5 分 K" and q["stale_quote"]
    assert q["ref"] == 42022.0                                                  # 漲跌基準（結算價）照用報價的
    assert q["ts"] == NOW                                                       # 最後一根還沒收完：時間＝現在


def test_stale_quote_kept_when_bars_older():
    def get(url, params):
        if "quote" in url:
            return {"data": [{"6": 42201.0, "11": 179.0, "200007": NOW - 600}]}
        return {"statusCode": 200, "data": {"t": [NOW - 3600], "o": [1], "h": [1], "l": [1], "c": [41000.0], "v": [1]}}
    q = FD.fresh_quote("TX", get=get, now=NOW)
    assert q["price"] == 42201.0 and q["stale_quote"]                           # 兩個都舊：留比較新的，標卡住
