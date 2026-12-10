"""B171 K 線智慧看盤（smartchart.py）：用合成 K 棒重現缺口、箱型、W 底頸線、趨勢線、多空走勢、假突破"""
import numpy as np

import smartchart as SC


def _bars(closes, spread=0.01, opens=None):
    out = []
    for i, c in enumerate(closes):
        o = opens[i] if opens else c
        out.append({"o": o, "h": max(o, c) * (1 + spread), "l": min(o, c) * (1 - spread), "c": c, "v": 1000})
    return out


def _path(pts, n_each=6):
    """轉折點之間線性內插"""
    out = []
    for a, b in zip(pts[:-1], pts[1:]):
        out += list(np.linspace(a, b, n_each, endpoint=False))
    return out + [pts[-1]]


def test_gaps_up_down_and_fill():
    b = _bars([10] * 40)
    b[30] = {"o": 10.6, "h": 10.8, "l": 10.5, "c": 10.7, "v": 1}          # 向上跳空 10.1～10.5
    for k in range(31, 40):
        b[k] = {"o": 10.7, "h": 10.9, "l": 10.55, "c": 10.7, "v": 1}
    b[36] = {"o": 10.2, "h": 10.3, "l": 10.0, "c": 10.1, "v": 1}           # 回補
    o, h, l, c = (np.array([x[k] for x in b]) for k in "ohlc")
    g = SC.gaps(o, h, l, c)
    up = [x for x in g if x["dir"] == 1]
    assert up and up[0]["i"] == 30 and up[0]["lo"] == 10.1 and up[0]["hi"] == 10.5 and up[0]["fill"] == 36
    dn = [x for x in g if x["dir"] == -1 and x["i"] == 36]
    assert dn and dn[0]["hi"] == 10.55                                    # 36 那根高 10.3 ＜ 前一根低 10.55＝向下缺口


def test_box_then_fake_breakout():
    closes = _path([10, 11, 10, 11, 10, 11, 10.2, 10.8], 5)             # 10～11 來回（箱型）
    closes += [11.6, 10.7]                                                 # 突破箱頂又跌回箱內
    r = SC.analyze(_bars(closes, 0.004), "1d")
    bx = r["box"]
    assert bx and bx["state"] == "fake_up" and bx["fake"] == len(closes) - 1
    assert any(e["label"] == "假突破箱頂" for e in r["events"])
    assert "假突破箱頂" in r["summary"]


def test_w_bottom_neckline_breakout():
    closes = _path([16, 20, 14, 17.5, 14.2, 18.6], 9)                       # 跌下來、14 兩次打底、中間 17.5 → 頸線
    r = SC.analyze(_bars(closes, 0.003), "1d")
    nk = r["neck"]
    assert nk and nk["kind"] == "W" and nk["broken"] is not None
    assert abs(nk["pe"] - 17.5 * 1.003) < 0.2
    assert "W 底頸線" in r["summary"] and "已突破" in r["summary"]


def test_uptrend_line_and_bull_state():
    closes = _path([10, 12, 11, 13.5, 12.5, 15, 14, 16.5], 7)             # 高低點一路墊高
    r = SC.analyze(_bars(closes, 0.004), "1d")
    assert r["trend"]["state"] == "bull"
    up = [x for x in r["lines"] if x["kind"] == "up_tl"]
    assert up and up[0]["pb"] > up[0]["pa"] and up[0]["broken"] is None
    assert r["summary"].startswith("多頭走勢")


def test_downtrend_bear_state():
    closes = _path([20, 17, 18.5, 15.5, 17, 14, 15.2, 12.5], 7)
    r = SC.analyze(_bars(closes, 0.004), "1d")
    assert r["trend"]["state"] == "bear"
    assert any(x["kind"] == "down_tl" and x["pb"] < x["pa"] for x in r["lines"])


def test_swing_points_match_chart_rule():
    """前低＝相鄰兩個 3 根波段高點之間的最低點、最後一段到昨天（跟前端 _swingPoints 同一套）"""
    closes = _path([10, 12, 11, 13, 12.2, 12.8], 6)
    b = _bars(closes, 0.0)
    h = np.array([x["h"] for x in b]); l = np.array([x["l"] for x in b])
    sw = SC.swing_points(h, l)
    assert 6 in sw["highs"] and 18 in sw["highs"]
    assert 12 in sw["lows"]


def test_too_few_bars():
    assert SC.analyze(_bars([10] * 10))["ok"] is False


def test_w_needs_prior_drop_and_dies_below_lows():
    """B171 跑完才補：W 底前面要有一段跌下來；跌破兩個底＝型態失效"""
    flat = _path([14.5, 14, 17.5, 14.2, 16], 9)                           # 前面沒有跌下來，只是橫向
    r = SC.analyze(_bars(([14.5] * 10) + flat, 0.003), "1d")
    assert not (r["neck"] and r["neck"]["kind"] == "W")
    dead = _path([16, 20, 14, 17.5, 14.2, 15.5, 13], 9)                   # 跌破兩個底
    r2 = SC.analyze(_bars(dead, 0.003), "1d")
    assert not (r2["neck"] and r2["neck"]["kind"] == "W")


def test_stale_broken_trendline_hidden():
    """趨勢線穿過超過 10 根就不畫"""
    closes = _path([20, 17, 18.5, 15.5, 17, 14, 15.2, 12.5, 16, 19, 21, 22], 7)   # 下跌趨勢後大漲很久
    r = SC.analyze(_bars(closes, 0.004), "1d")
    assert all(x["broken"] is None or len(closes) - 1 - x["broken"] <= SC.STALE_LINE for x in r["lines"])
