"""B206 用戶 12/18「S1 雙MACD 選股，有破前低的就不要加進來了」：前低跟 K 線圖上標的同一套（相鄰波段高點之間的最低點）
python -m pytest tests/test_b206_s1_low.py -q（不連網）"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import scanner  # noqa: E402


def _bars(path):
    """收盤路徑 → 高低（±1）"""
    c = np.array(path, dtype=float)
    return c + 1, c - 1, c


def _zig(pts, step=1.0):
    out = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        n = max(1, int(abs(b - a) / step))
        out += [a + (b - a) * (i + 1) / n for i in range(n)]
    return out


def test_lower_low_is_excluded():
    """圖上的樣子：前高 217 → 前低 200 → 前高 211 → 前低 190（跌破 200）→ 反彈：不選"""
    h, l, c = _bars(_zig([205, 217, 200, 211, 190, 198], 2))
    lows = [round(float(l[j])) for j in scanner.swing_lows(h, l)]
    assert lows[-2:] == [199, 189]
    assert scanner.broke_prior_low(h, l, c[-1], 60)


def test_higher_low_kept():
    """前低 200 → 前低 205（墊高）→ 反彈：照選"""
    h, l, c = _bars(_zig([205, 217, 200, 211, 205, 214], 2))
    assert not scanner.broke_prior_low(h, l, c[-1], 60)


def test_close_below_latest_low_excluded_and_days_zero_off():
    h, l, c = _bars(_zig([205, 217, 200, 211, 205, 214], 2))
    assert scanner.broke_prior_low(h, l, 203.0, 60)                  # 收盤跌破最近的前低 204
    assert not scanner.broke_prior_low(h, l, 203.0, 0)               # 0＝不檢查


def test_old_break_outside_window_ignored():
    """很久以前破過、最近 60 天都是墊高：照選"""
    path = _zig([205, 217, 200, 211, 190, 230], 1) + _zig([230, 240, 225, 245, 232, 250], 1)
    h, l, c = _bars(path)
    assert scanner.broke_prior_low(h, l, c[-1], len(path))
    assert not scanner.broke_prior_low(h, l, c[-1], 60)


def test_param_in_schema():
    keys = [x["key"] for x in scanner.STRATEGY_PARAMS_SCHEMA["S1"]]
    assert "no_break_low_days" in keys
