"""B279 K 線圖右上的股票清單：一次拿好幾檔現價（代號過濾、上限、20 秒內不重抓、抓不到的不亂給）"""
import asyncio

import server


def _run(monkeypatch, ids, have, asked):
    async def fake(sids, mkt):
        asked.append(list(sids))
        return {s: {"close": 10.5, "change_pct": 1.2, "date": "20261230", "open": 1} for s in sids if s in have}
    monkeypatch.setattr(server, "_fetch_rt_quotes", fake)
    return asyncio.run(server.api_quotes(ids))


def test_quotes_filter_cache_and_missing(monkeypatch):
    monkeypatch.setattr(server, "_QUOTES", {})
    asked = []
    r = _run(monkeypatch, "2330, 2412,2330,abc,1;drop,00631l,9999", {"2330", "2412", "00631L"}, asked)
    assert asked == [["2330", "2412", "00631L", "9999"]]                      # 重複、亂打的不送出去
    assert set(r) == {"2330", "2412", "00631L"} and r["2412"]["name"] == "中華電" and set(r["2330"]) == {"close", "change_pct", "name"}
    r = _run(monkeypatch, "2330,9999", {"9999"}, asked)
    assert asked[-1] == ["9999"] and set(r) == {"2330", "9999"}               # 剛抓過的不重抓、上次沒抓到的再試
    n = len(asked)
    assert _run(monkeypatch, "", set(), asked) == {} and len(asked) == n


def test_quotes_cap_covers_biggest_sector(monkeypatch):
    monkeypatch.setattr(server, "_QUOTES", {})
    asked = []
    _run(monkeypatch, ",".join(str(i) for i in range(1000, 1400)), set(), asked)
    assert len(asked[0]) == 240                                               # 最大的產業（半導體）224 檔
