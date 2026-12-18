"""S1 雙MACD多：破前低不選。B206 用波段低點、看 60 天；B212 用戶 12/18 改成「現價的前一個低點」、「十天內不破低點」
全部用收盤價：低點＝收盤比左右各 2 天都低。python -m pytest tests/test_b206_s1_low.py -q（不連網）"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import scanner  # noqa: E402


def _c(path):
    return np.array(path, dtype=float)


def _zig(pts, step=1.0):
    out = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        n = max(1, int(abs(b - a) / step))
        out += [a + (b - a) * (i + 1) / n for i in range(n)]
    return out


def test_local_lows_small_dips():
    l = np.array([10, 9, 8, 9, 10, 9.5, 9, 9.6, 10, 11, 12], float)
    assert scanner.local_lows(l) == [2, 6]                            # 8 跟 9：小回檔的低點也算


def test_lower_low_within_10_days_excluded():
    """前一個低點 100 → 10 天內又出現 97（比 100 低）→ 反彈：不選"""
    path = [110, 105, 100, 104, 108, 112] + [109, 104, 97, 101, 106, 108]
    c = _c(path)
    assert scanner.broke_prior_low(c, c[-1], 10)


def test_higher_low_kept():
    """低點 100 → 103（墊高）→ 反彈：照選"""
    path = [110, 105, 100, 104, 108, 112] + [109, 106, 103, 106, 110, 113]
    c = _c(path)
    assert not scanner.broke_prior_low(c, c[-1], 10)


def test_close_below_latest_low_and_zero_off():
    path = [110, 105, 100, 104, 108, 112] + [109, 106, 103, 106, 110, 113]
    c = _c(path)
    assert scanner.broke_prior_low(c, 102.0, 10)                  # 收盤跌破最近的低點 103
    assert not scanner.broke_prior_low(c, 102.0, 0)               # 0＝不檢查


def test_break_older_than_10_days_ignored():
    """很久以前破過底（190 破 200），最近 10 天都墊高：照選（B206 看 60 天會被刷掉）"""
    path = _zig([205, 217, 200, 211, 190, 230], 1) + [228, 224, 226, 229, 233, 231, 228, 230, 234, 237]
    c = _c(path)
    assert not scanner.broke_prior_low(c, c[-1], 10)
    assert scanner.broke_prior_low(c, c[-1], len(path))


def test_param_default_10():
    sch = {x["key"]: x for x in scanner.STRATEGY_PARAMS_SCHEMA["S1"]}
    assert sch["no_break_low_days"]["default"] == 10
