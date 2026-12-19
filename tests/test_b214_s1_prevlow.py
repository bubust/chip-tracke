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


#                      紅線＝index 4 的 10.5（收盤比前後一天低）
BASE = [10, 9, 10, 11, 10.5, 11, 11.2]


def test_hold_line_ok():
    assert scanner.held_prev_low(BASE + [11.0, 10.9])                   # 都沒破


def test_one_day_false_break_ok():
    assert scanner.held_prev_low(BASE + [10.3, 10.8, 11.0])             # 收在線下一天、隔天收回＝假跌破
    assert scanner.held_prev_low(BASE + [11.0, 10.3, 10.8])             # 昨天跌破、今天收回


def test_two_days_below_rejected():
    assert not scanner.held_prev_low(BASE + [10.4, 10.3, 10.9])         # 前天、昨天連兩天收在線下＝真的破了，今天收回也不算


def test_today_below_rejected():
    assert not scanner.held_prev_low(BASE + [11.0, 10.4])
