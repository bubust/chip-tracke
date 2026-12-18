"""B213 設定頁每個策略「🔍 掃描」：用畫面上的參數只跑一個策略（只用價格快取）"""
import pandas as pd

import strat_test as T


def test_scan_one_strategy_with_given_params(monkeypatch):
    import price_cache
    import scanner
    import yahoo_price
    monkeypatch.setattr(yahoo_price, "get_stock_list", lambda: pd.DataFrame({"stock_id": ["1111", "2222", "3333"], "stock_name": ["甲", "乙", "丙"], "type": ["twse"] * 3}))
    df = pd.DataFrame({"date": [f"202612{d:02d}" for d in range(1, 41)], "open": 10.0, "high": 11.0, "low": 9.0, "close": 10.0, "volume": 1000.0})
    monkeypatch.setattr(price_cache, "get_stock_ohlcv", lambda sid, days=60: df if sid != "3333" else df.head(5))
    seen = []

    def fake(prices, names, params=None):
        seen.append(params)
        sid = next(iter(prices))
        return [{"stock_id": sid, "name": names[sid], "strategy": "S_FAKE"}] if params.get("min_price", 0) <= 10 and sid == "1111" else []
    monkeypatch.setitem(scanner.PRICE_STRATEGY_FNS, "S_FAKE", fake)
    T._st.update(running=True, key="S_FAKE")
    T._scan("S_FAKE", {"min_price": 5})
    st = T.status()
    assert [x["stock_id"] for x in st["results"]] == ["1111"]
    assert st["done"] == st["total"] == 3 and st["data_date"] == "20261240"
    assert all(p == {"min_price": 5} for p in seen) and len(seen) == 2       # 資料不到 30 天的不跑
    T._st.update(running=False)


def test_non_price_strategy_rejected():
    r = T.start("S_TRUST5", {})
    assert not r["ok"] and "全市場掃描" in r["error"]


def test_scan_diag_counts_errors_and_short(monkeypatch):
    import price_cache
    import scanner
    import yahoo_price
    monkeypatch.setattr(yahoo_price, "get_stock_list", lambda: pd.DataFrame({"stock_id": ["1", "2", "3", "4"], "stock_name": ["a", "b", "c", "d"], "type": ["twse"] * 4}))
    full = pd.DataFrame({"date": [f"2026{d:04d}" for d in range(1001, 1041)], "open": 10.0, "high": 11.0, "low": 9.0, "close": 10.0, "volume": 1000.0})
    old = full.iloc[:-1]
    data = {"1": full, "2": old, "3": full.head(5), "4": pd.DataFrame()}
    monkeypatch.setattr(price_cache, "get_stock_ohlcv", lambda sid, days=60: data[sid])

    def boom(prices, names, params=None):
        if "2" in prices:
            raise ValueError("壞掉")
        return []
    monkeypatch.setitem(scanner.PRICE_STRATEGY_FNS, "S_FAKE2", boom)
    T._scan("S_FAKE2", {})
    dg = T.status()["diag"]
    assert (dg["loaded"], dg["short"], dg["empty"], dg["err"], dg["stale"]) == (2, 1, 1, 1, 1)
    assert "壞掉" in dg["err_msg"]
