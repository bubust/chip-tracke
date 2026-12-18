"""12/19 S1 條件⑦改成「收盤 ≥ 前一個低點的收盤」（用戶在示意圖畫的紅線）"""
import pickle

import scanner


def test_prev_close_low_skips_yesterday():
    c = [10, 9, 10, 11, 10.5, 11, 10, 10.8]          # 昨天 10 不算（要後一天確認）；前一個低點＝10.5（index 4）
    assert scanner.prev_close_low(c) == 4


def test_prev_close_low_none():
    assert scanner.prev_close_low([1, 2, 3, 4, 5]) is None


def test_schema_drops_close_lookback():
    keys = [f["key"] for f in scanner.STRATEGY_PARAMS_SCHEMA["S1"]]
    assert "close_lookback" not in keys and "no_break_low_days" in keys
